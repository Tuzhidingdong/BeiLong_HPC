#!/usr/bin/env python3
"""Versioned machine interface for the BeiLong_HPC BSCC-A workflow.

The interface is intentionally local-first and Windows OpenSSH compatible. It
uses the Skill's existing job-record module and never shells through a general
purpose coding agent.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import importlib.util
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
import uuid
from urllib.parse import quote
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any

CONTRACT_ID = "pipeline-hpc-call"
CONTRACT_VERSION = "1.0.0"
BACKEND_ID = "beilong"
AUTHORIZATION_SOURCE_VALUES = frozenset({"USER_SUPPLIED", "backend_existing_user_authorization"})
CP2K_CALCULATION_RUN_TYPES = {
    "cp2k.energy": "ENERGY",
    "cp2k.geo_opt": "GEO_OPT",
    "cp2k.vibrational_analysis": "VIBRATIONAL_ANALYSIS",
}
CALCULATION_RUN_TYPES = {
    **CP2K_CALCULATION_RUN_TYPES,
    "orca.sp": "SP",
    "orca.opt": "OPT",
    "orca.freq": "FREQ",
    "lammps.minimize": "MINIMIZE",
    "lammps.nvt": "NVT",
    "lammps.npt": "NPT",
}
SUPPORTED_ENGINE_NAMES = frozenset({"cp2k", "orca", "lammps"})
ENGINE_OPERATIONS = {
    "cp2k": frozenset(CP2K_CALCULATION_RUN_TYPES),
    "orca": frozenset({"orca.sp", "orca.opt", "orca.freq"}),
    "lammps": frozenset({"lammps.minimize", "lammps.nvt", "lammps.npt"}),
}
REQUIRED_OUTPUTS_BY_OPERATION = {
    "cp2k.vibrational_analysis": ("vibrational_analysis",),
}
INTERFACE_VERSION = "1.0.0"
WORKFLOW_REVISION = "bscc-a-hpc-workflow@callable-1.0.0"
DEFAULT_ALIAS = "bscc-a"
# Offline render/tests use a synthetic identity. Every real operation resolves
# the effective SSH User from the dedicated local alias before building paths.
REMOTE_USER = "hpc-user"
REMOTE_ROOT = f"/public1/home/{REMOTE_USER}/wcl"
REMOTE_JOBS = f"{REMOTE_ROOT}/hpc/jobs"
REMOTE_LOGS = f"{REMOTE_ROOT}/hpc/logs"
SSH_REMOTE_USER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
DEFAULT_SSH_TIMEOUT = 35
JOB_ID_RE = re.compile(r"^[0-9]+(?:_[0-9]+)?$")
SHA_RE = re.compile(r"^[0-9a-f]{64}$")
SLURM_JOB_RE = re.compile(r"^([0-9]+)(?:;[A-Za-z0-9_.-]+)?$")
SAFE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:/-]{0,199}$")
# Pipeline-standard scheduler-log roles.  The local profile does not need to
# repeat these backend-owned log paths; collect resolves them from the private
# BeiLong log directory and verifies their bytes with the normal SHA-256 path.
STANDARD_LOG_OUTPUTS = {
    "slurm_stdout": ("text", "log", "slurm-%j.out", "out"),
    "slurm_stderr": ("text", "log", "slurm-%j.err", "err"),
}

EXIT_OK = 0
EXIT_INVALID = 2
EXIT_BLOCKED = 3
EXIT_REMOTE = 4
EXIT_UNKNOWN = 5
EXIT_FAILED = 6


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def canonical_json(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def stderr(message: str) -> None:
    print(message, file=sys.stderr)


class InterfaceError(Exception):
    def __init__(self, code: str, message: str, exit_code: int = EXIT_BLOCKED, details: Any = None):
        super().__init__(message)
        self.code = code
        self.exit_code = exit_code
        self.details = details


def resolve_authorization_source(
    request: dict[str, Any], authorization: dict[str, Any] | None
) -> tuple[bool, str | None]:
    """Validate top-level and nested source aliases without weakening receipt checks."""
    top_present = "authorization_source" in request
    nested_present = isinstance(authorization, dict) and "authorization_source" in authorization
    top_value = request.get("authorization_source")
    nested_value = authorization.get("authorization_source") if nested_present else None

    if top_present and (
        not isinstance(top_value, str) or top_value not in AUTHORIZATION_SOURCE_VALUES
    ):
        raise InterfaceError(
            "AUTHORIZATION_SOURCE_INVALID",
            "authorization_source must be USER_SUPPLIED or backend_existing_user_authorization",
            EXIT_BLOCKED,
        )
    if nested_present and (
        not isinstance(nested_value, str) or nested_value not in AUTHORIZATION_SOURCE_VALUES
    ):
        raise InterfaceError(
            "AUTHORIZATION_SOURCE_INVALID",
            "authorization.authorization_source must be USER_SUPPLIED or backend_existing_user_authorization",
            EXIT_BLOCKED,
        )
    if top_present and nested_present and top_value != nested_value:
        raise InterfaceError(
            "AUTHORIZATION_SOURCE_INVALID",
            "Top-level authorization_source conflicts with authorization.authorization_source",
            EXIT_BLOCKED,
        )

    if nested_present:
        return True, nested_value
    if top_present:
        return True, top_value
    return False, None


def opaque_reference(prefix: str, seed: str) -> str:
    return f"{prefix}:{sha256_bytes(seed.encode('utf-8'))[:24]}"


def _redact_value(value: Any) -> Any:
    if isinstance(value, str):
        return redact_message(value)
    if isinstance(value, list):
        return [_redact_value(item) for item in value]
    if isinstance(value, dict):
        safe = {}
        forbidden = {"username", "account", "qos"}
        for key, item in value.items():
            lowered = key.lower()
            if lowered in forbidden or any(token in lowered for token in ("path", "directory", "ssh", "host", "private", "local_root")):
                continue
            safe[key] = _redact_value(item)
        return safe
    return value


def normalize_diagnostics(raw: Any) -> list[dict[str, Any]]:
    """Return schema-valid, path-scrubbed diagnostic objects."""
    if raw is None:
        return []
    items = raw if isinstance(raw, list) else [raw]
    normalized: list[dict[str, Any]] = []
    for item in items:
        if isinstance(item, dict):
            safe = _redact_value(item)
            if not isinstance(safe, dict):
                safe = {}
            diag_code = str(safe.get("code") or "BACKEND_DETAIL")
            diag_message = safe.get("message")
            if not isinstance(diag_message, str) or not diag_message:
                detail = {k: v for k, v in safe.items() if k not in {"code", "message"}}
                diag_message = (
                    redact_message(json.dumps(detail, ensure_ascii=False, sort_keys=True))
                    if detail else "Additional backend diagnostic details."
                )
            normalized.append({"code": diag_code, "message": redact_message(diag_message), **{
                k: v for k, v in safe.items() if k not in {"code", "message"}
            }})
        elif isinstance(item, str) and item.strip():
            normalized.append({"code": "BACKEND_DETAIL", "message": redact_message(item)})
        elif item is not None:
            normalized.append({"code": "BACKEND_DETAIL", "message": redact_message(str(item))})
    return normalized


def response(state: str, *, code: str = "OK", message: str = "", **fields: Any) -> dict[str, Any]:
    diagnostics = normalize_diagnostics(fields.pop("diagnostics", []))
    if code != "OK":
        diagnostics.append({"code": code, "message": redact_message(message)})
    safe_outputs = []
    for item in fields.pop("outputs", []) or []:
        if not isinstance(item, dict):
            safe_outputs.append(_redact_value(item))
            continue
        safe_item = _redact_value(item)
        local_raw = item.get("local_path")
        if local_raw is not None:
            if not isinstance(local_raw, str) or not local_raw.strip():
                raise InterfaceError("OUTPUT_LOCAL_PATH_INVALID", "Collected output local_path must be a non-empty path", EXIT_BLOCKED)
            local_candidate = Path(local_raw).expanduser()
            if local_candidate.is_symlink():
                raise InterfaceError("OUTPUT_LOCAL_PATH_INVALID", "Collected output must be a regular non-symlink local file", EXIT_BLOCKED)
            try:
                local_file = local_candidate.resolve(strict=True)
            except OSError as exc:
                raise InterfaceError("OUTPUT_LOCAL_PATH_INVALID", "Collected output local file is unavailable", EXIT_BLOCKED) from exc
            if not local_file.is_file() or local_file.is_symlink():
                raise InterfaceError("OUTPUT_LOCAL_PATH_INVALID", "Collected output must be a regular non-symlink local file", EXIT_BLOCKED)
            expected_sha = item.get("sha256")
            if not isinstance(expected_sha, str) or not SHA_RE.fullmatch(expected_sha):
                raise InterfaceError("OUTPUT_LOCAL_DIGEST_INVALID", "Collected output requires a lowercase SHA-256", EXIT_BLOCKED)
            actual_sha = sha256_file(local_file)
            if actual_sha != expected_sha:
                raise InterfaceError("OUTPUT_LOCAL_DIGEST_MISMATCH", "Collected output local bytes do not match the returned SHA-256", EXIT_BLOCKED)
            if item.get("size_bytes") is not None and int(item["size_bytes"]) != local_file.stat().st_size:
                raise InterfaceError("OUTPUT_LOCAL_SIZE_MISMATCH", "Collected output local byte size differs from its receipt", EXIT_BLOCKED)
            safe_item["local_path"] = str(local_file)
        safe_outputs.append(safe_item)
    out = {
        "contract_id": CONTRACT_ID,
        "contract_version": CONTRACT_VERSION,
        "backend_id": BACKEND_ID,
        "operation": fields.pop("operation", None),
        "invocation_id": fields.pop("invocation_id", None),
        "state": state,
        "backend_interface_version": INTERFACE_VERSION,
        "backend_workflow_revision": WORKFLOW_REVISION,
        "package_sha256": fields.pop("package_sha256", None),
        "input_digests": _redact_value(fields.pop("input_digests", []) or []),
        "prepared_reference": fields.pop("prepared_reference", None),
        "job_reference": fields.pop("job_reference", None),
        "job_record_reference": fields.pop("job_record_reference", None),
        "outputs": safe_outputs,
        "validation": fields.pop("validation", None),
        "capabilities": fields.pop("capabilities", None),
        "diagnostics": diagnostics,
    }
    # Drop all backend-private/internal data, even if a caller accidentally passes it.
    return out


def redact_message(value: str) -> str:
    text = str(value)
    text = re.sub(r"(?i)/public[134]/home/[^\s:'\"]+", "[backend-private-path]", text)
    text = re.sub(r"(?i)\b[A-Z]:[\\/][^\s:'\"]+", "[local-private-path]", text)
    text = text.replace(REMOTE_USER, "[backend-user]")
    text = re.sub(r"(?i)(?:config_bscc_a|known_hosts_paracloud_hk)", "[ssh-config]", text)
    return text[:1200]


def emit(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")))


def load_job_record_module():
    here = Path(__file__).resolve()
    candidates = [
        here.parent / "bscc_a_job_record.py",
        here.parent / "bscc_a_job_record.py".replace("bscc_a_interface.py", "bscc_a_job_record.py"),
    ]
    # The canonical repository layout keeps both helpers in the same scripts folder.
    target = next((p for p in candidates if p.is_file()), None)
    if target is None:
        raise RuntimeError(f"Existing job-record helper not found beside interface: {here.parent}")
    spec = importlib.util.spec_from_file_location("beilong_existing_job_record", target)
    if spec is None or spec.loader is None:
        raise RuntimeError("Unable to load existing BeiLong job-record helper")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


RECORD = load_job_record_module()


def expand_windows_vars(raw: str) -> str:
    value = os.path.expandvars(raw)
    # os.path.expandvars on non-Windows does not expand %NAME% syntax, which is
    # useful for portable contract tests and harmless on Windows.
    for key, val in os.environ.items():
        value = value.replace(f"%{key}%", val)
    return value


def resolve_ssh_user(config: str, ssh_exe: str) -> str:
    """Resolve the dedicated alias's effective User without exposing it in source."""
    if not Path(config).is_file():
        raise InterfaceError(
            "SSH_CONFIG_MISSING",
            "The dedicated BeiLong SSH configuration is unavailable; configure the local bscc-a alias first",
            EXIT_BLOCKED,
        )
    try:
        result = subprocess.run(
            [ssh_exe, "-G", "-F", config, DEFAULT_ALIAS],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise InterfaceError("SSH_CONFIG_RESOLUTION_TIMEOUT", "Timed out resolving the local SSH alias identity", EXIT_REMOTE) from exc
    except OSError as exc:
        raise InterfaceError("SSH_CONFIG_RESOLUTION_FAILED", "Unable to start OpenSSH to resolve the local alias identity", EXIT_REMOTE) from exc
    if result.returncode != 0:
        raise InterfaceError("SSH_CONFIG_RESOLUTION_FAILED", "OpenSSH could not resolve the dedicated bscc-a alias", EXIT_BLOCKED)
    users = []
    for line in result.stdout.splitlines():
        fields = line.split(None, 1)
        if len(fields) == 2 and fields[0].lower() == "user":
            users.append(fields[1].strip())
    if len(users) != 1 or not SSH_REMOTE_USER_RE.fullmatch(users[0]):
        raise InterfaceError(
            "SSH_REMOTE_USER_INVALID",
            "The effective bscc-a SSH User is missing or is not a safe account identifier",
            EXIT_BLOCKED,
        )
    return users[0]


def configure_remote_identity(remote_user: str) -> None:
    """Bind private remote paths to the identity resolved from the local SSH alias."""
    if not SSH_REMOTE_USER_RE.fullmatch(remote_user):
        raise InterfaceError("SSH_REMOTE_USER_INVALID", "The effective SSH User is not a safe account identifier", EXIT_BLOCKED)
    global REMOTE_USER, REMOTE_ROOT, REMOTE_JOBS, REMOTE_LOGS
    REMOTE_USER = remote_user
    REMOTE_ROOT = f"/public1/home/{remote_user}/wcl"
    REMOTE_JOBS = f"{REMOTE_ROOT}/hpc/jobs"
    REMOTE_LOGS = f"{REMOTE_ROOT}/hpc/logs"


def ssh_defaults(request: dict[str, Any]) -> tuple[str, str, str]:
    connection = request.get("connection") or {}
    if not isinstance(connection, dict) or connection.get("alias", DEFAULT_ALIAS) != DEFAULT_ALIAS:
        raise InterfaceError("CONNECTION_ALIAS_NOT_ALLOWED", f"Only the dedicated {DEFAULT_ALIAS!r} alias is supported")
    if any(key in connection for key in ("ssh_config", "ssh_executable", "scp_executable", "host", "username")):
        raise InterfaceError("CONNECTION_OVERRIDE_DENIED", "SSH executable/configuration is resolved from the local BeiLong installation, not supplied in the Pipeline request")
    home = Path.home()
    config = home / ".ssh" / "config_bscc_a"
    ssh_exe = Path(os.environ.get("WINDIR", "C:/Windows")) / "System32" / "OpenSSH" / "ssh.exe"
    scp_exe = ssh_exe.with_name("scp.exe")
    remote_user = resolve_ssh_user(str(config), str(ssh_exe))
    configure_remote_identity(remote_user)
    return str(config), str(ssh_exe), str(scp_exe)


def validate_relpath(raw: str, field: str) -> str:
    if not isinstance(raw, str) or not raw or any(c in raw for c in "\x00\n\r\t\\"):
        raise InterfaceError("INVALID_REMOTE_PATH", f"{field} must be a relative POSIX path")
    if raw.startswith("/") or any(part in {"", ".", ".."} for part in raw.split("/")):
        raise InterfaceError("INVALID_REMOTE_PATH", f"{field} must not be absolute or contain empty, . or .. components")
    if ":" in raw:
        raise InterfaceError("INVALID_REMOTE_PATH", f"{field} must not contain ':'")
    return PurePosixPath(raw).as_posix()


def safe_remote_join(base: str, rel: str) -> str:
    checked = validate_relpath(rel, "remote_path")
    return base.rstrip("/") + "/" + checked


def load_request(path: str) -> dict[str, Any]:
    try:
        if path == "-":
            raw = sys.stdin.read()
        else:
            raw = Path(path).expanduser().read_text(encoding="utf-8")
        request = json.loads(raw)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise InterfaceError("REQUEST_READ_ERROR", f"Unable to read JSON request: {exc}", EXIT_INVALID) from exc
    if not isinstance(request, dict):
        raise InterfaceError("INVALID_REQUEST", "Request root must be a JSON object", EXIT_INVALID)
    if request.get("contract_id") != CONTRACT_ID:
        raise InterfaceError("UNSUPPORTED_CONTRACT", f"Expected contract_id {CONTRACT_ID}", EXIT_INVALID)
    if request.get("contract_version") != CONTRACT_VERSION:
        raise InterfaceError("UNSUPPORTED_CONTRACT_VERSION", f"Expected contract_version {CONTRACT_VERSION}", EXIT_INVALID)
    if request.get("backend_id") != BACKEND_ID:
        raise InterfaceError("BACKEND_MISMATCH", f"This executable only serves backend_id={BACKEND_ID}", EXIT_INVALID)
    operation = request.get("operation")
    if operation not in {"capabilities", "preflight", "prepare", "validate_input", "submit", "status", "reconcile", "collect"}:
        raise InterfaceError("UNSUPPORTED_OPERATION", "Unsupported operation", EXIT_INVALID)
    return request



def callable_config_path(project_root: str | Path) -> Path:
    return Path(project_root).expanduser().resolve() / ".agents" / "skills" / "bscc-a-hpc-workflow" / ".hpc" / "callable-config.json"


def load_callable_config(project_root: str | Path) -> dict[str, Any]:
    path = callable_config_path(project_root)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise InterfaceError("BACKEND_CONFIG_MISSING", "Local callable-config.json is not configured; copy the sanitized example and define backend-owned resource profiles", EXIT_BLOCKED) from exc
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise InterfaceError("BACKEND_CONFIG_INVALID", "Local BeiLong callable configuration could not be read as UTF-8 JSON", EXIT_BLOCKED) from exc
    if not isinstance(data, dict) or data.get("schema_version") != 1:
        raise InterfaceError("BACKEND_CONFIG_VERSION", "Local callable configuration must have schema_version=1", EXIT_BLOCKED)
    profiles = data.get("resource_profiles")
    if not isinstance(profiles, dict):
        raise InterfaceError("BACKEND_CONFIG_INVALID", "resource_profiles must be an object in the local callable configuration", EXIT_BLOCKED)
    output_profiles = data.get("output_profiles", {})
    if not isinstance(output_profiles, dict):
        raise InterfaceError("BACKEND_CONFIG_INVALID", "output_profiles must be an object in the local callable configuration", EXIT_BLOCKED)
    return data

def installed_project_root() -> Path:
    """Resolve the active workspace from the installed Skill directory."""
    here = Path(__file__).resolve()
    parents = here.parents
    if len(parents) < 5 or parents[1].name != "bscc-a-hpc-workflow" or parents[2].name != "skills" or parents[3].name != ".agents":
        raise InterfaceError("SKILL_INSTALL_LAYOUT_INVALID", "Callable CLI must run from the installed .agents/skills/bscc-a-hpc-workflow/scripts directory", EXIT_BLOCKED)
    return parents[4]


def safe_local_basename(raw: str) -> str:
    name = re.split(r"[/\\\\]", str(raw or ""))[-1]
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._-")
    return name[:100] or "input.dat"


def resolve_engine_name(
    top_level: Any, package_level: Any, calculation_operation: Any
) -> str:
    """Bind optional engine declarations to the operation prefix, preserving legacy CP2K requests."""
    declarations = [value for value in (top_level, package_level) if value is not None]
    for value in declarations:
        if not isinstance(value, str) or value not in SUPPORTED_ENGINE_NAMES:
            raise InterfaceError(
                "ENGINE_NAME_UNSUPPORTED",
                "engine_name must be one of: cp2k, orca, lammps",
                EXIT_BLOCKED,
            )
    if top_level is not None and package_level is not None and top_level != package_level:
        raise InterfaceError(
            "ENGINE_NAME_CONFLICT",
            "Top-level engine_name conflicts with package.engine_name",
            EXIT_BLOCKED,
        )
    if not isinstance(calculation_operation, str) or "." not in calculation_operation:
        raise InterfaceError(
            "CALCULATION_OPERATION_REQUIRED",
            "calculation_operation must use an engine.operation prefix",
            EXIT_INVALID,
        )
    operation_engine = calculation_operation.split(".", 1)[0]
    if operation_engine not in SUPPORTED_ENGINE_NAMES:
        raise InterfaceError(
            "ENGINE_OPERATION_UNSUPPORTED",
            "calculation_operation must start with cp2k., orca. or lammps.",
            EXIT_BLOCKED,
        )
    for declared in declarations:
        if declared != operation_engine:
            raise InterfaceError(
                "ENGINE_OPERATION_MISMATCH",
                "engine_name does not match the calculation_operation prefix",
                EXIT_BLOCKED,
                {"engine_name": declared, "operation_engine": operation_engine},
            )
    return operation_engine


def validate_lammps_sidecars(primary: dict[str, Any], manifest: list[dict[str, Any]]) -> None:
    """Require every file-backed LAMMPS reference in the deck and nested scripts as a hashed dependency."""
    potential_suffixes = (
        ".eam", ".meam", ".tersoff", ".sw", ".reax", ".reaxff",
        ".snap", ".pace", ".table", ".potential", ".pot", ".alloy",
        ".eam.fs", ".eam.cd",
    )
    base = PurePosixPath(primary["remote_path"]).parent
    by_remote = {item["remote_path"]: item for item in manifest}
    pending_scripts = [primary]
    scanned_scripts: set[str] = set()

    while pending_scripts:
        script = pending_scripts.pop()
        script_remote = script["remote_path"]
        if script_remote in scanned_scripts:
            continue
        scanned_scripts.add(script_remote)
        try:
            source = Path(script["local_path"]).read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError) as exc:
            raise InterfaceError(
                "LAMMPS_INPUT_UNREADABLE",
                "LAMMPS primary/include/jump input files must be readable UTF-8 text for sidecar preflight",
                EXIT_BLOCKED,
            ) from exc

        # LAMMPS treats an ampersand at the physical end of a line as a
        # continuation marker. Join those lines before scanning command
        # arguments, otherwise a pair_coeff potential filename on the next
        # line can escape the dependency-closure check.
        logical_lines: list[str] = []
        pending = ""
        for raw_line in source.splitlines():
            line = raw_line.split("#", 1)[0].strip()
            if not line:
                continue
            continued = "#" not in raw_line and raw_line.rstrip().endswith("&")
            if continued:
                line = line[:-1].rstrip()
            combined = f"{pending} {line}".strip() if pending else line
            if continued:
                pending = combined
                continue
            if combined:
                logical_lines.append(combined)
            pending = ""
        if pending:
            raise InterfaceError(
                "LAMMPS_INPUT_SYNTAX_INVALID",
                "LAMMPS input ends with an incomplete ampersand continuation",
                EXIT_BLOCKED,
            )

        for line in logical_lines:
            try:
                tokens = shlex.split(line, comments=False, posix=True)
            except ValueError as exc:
                raise InterfaceError("LAMMPS_INPUT_SYNTAX_INVALID", "Unable to parse a LAMMPS command while checking sidecar paths", EXIT_BLOCKED) from exc
            if not tokens:
                continue

            # LAMMPS if branches execute command strings. Inspect every
            # branch conservatively because this preflight cannot evaluate
            # simulation-time conditions.
            command_queue = [tokens]
            while command_queue:
                command_tokens = command_queue.pop(0)
                command = command_tokens[0].lower()
                if command == "if":
                    for branch_text in command_tokens[1:]:
                        try:
                            branch_tokens = shlex.split(branch_text, comments=False, posix=True)
                        except ValueError as exc:
                            raise InterfaceError(
                                "LAMMPS_INPUT_SYNTAX_INVALID",
                                "Unable to parse an if-branch command while checking sidecar paths",
                                EXIT_BLOCKED,
                            ) from exc
                        if branch_tokens and branch_tokens[0].lower() in {
                            "if", "read_data", "read_restart", "read_dump", "rerun",
                            "include", "jump", "molecule", "variable", "plugin",
                            "pair_coeff", "shell", "python",
                        }:
                            command_queue.append(branch_tokens)
                    continue

                if command in {"shell", "python"}:
                    raise InterfaceError(
                        "LAMMPS_DYNAMIC_IO_UNSUPPORTED",
                        f"LAMMPS {command} commands are unsupported because their file/system access cannot be statically bounded by the package dependency manifest",
                        EXIT_BLOCKED,
                    )

                references: list[tuple[str, str]] = []
                if command in {"read_data", "read_restart", "read_dump", "include"} and len(command_tokens) > 1:
                    references.append((command, command_tokens[1]))
                elif command == "rerun":
                    rerun_keywords = {"first", "last", "every", "skip", "start", "stop", "post", "dump"}
                    for token in command_tokens[1:]:
                        if token.lower() in rerun_keywords:
                            break
                        references.append(("rerun", token))
                elif command == "jump" and len(command_tokens) > 1:
                    references.append(("jump", command_tokens[1]))
                elif command == "molecule" and len(command_tokens) > 2:
                    molecule_keyword_arity = {
                        "offset": 5, "toff": 1, "boff": 1, "aoff": 1,
                        "doff": 1, "ioff": 1, "scale": 1,
                        "check_labels": 1, "auto": 1,
                    }
                    index = 2
                    while index < len(command_tokens):
                        token = command_tokens[index]
                        keyword = token.lower()
                        if keyword in molecule_keyword_arity:
                            index += 1 + molecule_keyword_arity[keyword]
                        else:
                            references.append(("molecule", token))
                            index += 1
                elif command == "variable" and len(command_tokens) > 2:
                    variable_style = command_tokens[2].lower()
                    if variable_style == "python":
                        raise InterfaceError(
                            "LAMMPS_DYNAMIC_IO_UNSUPPORTED",
                            "LAMMPS python-style variables are unsupported because their file/system access cannot be statically bounded by the package dependency manifest",
                            EXIT_BLOCKED,
                        )
                    if variable_style in {"file", "atomfile"} and len(command_tokens) > 3:
                        references.append(("variable", command_tokens[3]))
                elif command == "plugin" and len(command_tokens) > 2 and command_tokens[1].lower() == "load":
                    references.append(("plugin", command_tokens[2]))
                elif command == "pair_coeff":
                    for token in command_tokens[1:]:
                        lowered_token = token.lower()
                        if lowered_token.endswith(potential_suffixes) or ".reax." in lowered_token:
                            references.append(("potential", token))

                for reference_type, raw_reference in references:
                    if reference_type == "jump" and raw_reference.upper() == "SELF":
                        # SELF re-opens the current script; the scanned set prevents loops.
                        pending_scripts.append(script)
                        continue
                    if any(marker in raw_reference for marker in ("$", chr(96), "*", "?", "[", "]", "%")):
                        raise InterfaceError(
                            "LAMMPS_SIDECAR_PATH_INVALID",
                            f"LAMMPS {reference_type} sidecar paths must be literal relative paths",
                            EXIT_BLOCKED,
                        )
                    safe_reference = validate_relpath(raw_reference, f"LAMMPS {reference_type} sidecar")
                    remote_reference = (
                        safe_reference if str(base) == "."
                        else validate_relpath(f"{base.as_posix()}/{safe_reference}", f"LAMMPS {reference_type} sidecar")
                    )
                    descriptor = by_remote.get(remote_reference)
                    if descriptor is None or descriptor.get("package_group") != "dependency":
                        raise InterfaceError(
                            "LAMMPS_SIDECAR_NOT_DECLARED",
                            f"LAMMPS {reference_type} sidecar must be included in package.dependencies with its SHA-256: {remote_reference}",
                            EXIT_BLOCKED,
                        )
                    if reference_type in {"include", "jump"}:
                        pending_scripts.append(descriptor)


def normalize_shared_request(shared: dict[str, Any]) -> dict[str, Any]:
    """Translate the Pipeline callable request into BeiLong-local fields.

    Pipeline supplies immutable package identity and local selected-file paths.
    BeiLong alone resolves resource settings, remote paths, and the Slurm script.
    """
    operation = shared.get("operation")
    invocation_id = shared.get("invocation_id")
    idempotency_key = shared.get("idempotency_key")
    pipeline_ref = shared.get("pipeline_reference") or {}
    if not isinstance(pipeline_ref, dict):
        raise InterfaceError("PIPELINE_REFERENCE_REQUIRED", "pipeline_reference must be an object", EXIT_INVALID)
    invocation = {
        "invocation_id": invocation_id,
        "idempotency_ref": idempotency_key,
        "project_run_ref": pipeline_ref.get("project_run_id") or "not-provided",
        "pipeline_run_ref": pipeline_ref.get("workflow_run_id") or pipeline_ref.get("project_run_id") or "not-provided",
        "pipeline_task_ref": pipeline_ref.get("task_id") or "not-provided",
        "stage_ref": pipeline_ref.get("stage_id") or "not-provided",
    }
    project_root = installed_project_root()
    internal: dict[str, Any] = {
        "operation": operation,
        "invocation": invocation,
        "project_root": str(project_root),
        "connection": {"alias": DEFAULT_ALIAS},
        "backend_job_reference": shared.get("backend_job_reference"),
        "prepared_reference": shared.get("prepared_reference"),
    }
    package = shared.get("package")
    engine_name = None
    if isinstance(package, dict):
        engine_name = resolve_engine_name(
            shared.get("engine_name"), package.get("engine_name"), package.get("calculation_operation")
        )
        internal["engine_name"] = engine_name
    if operation == "capabilities" or (operation == "preflight" and not isinstance(package, dict)):
        return internal
    if operation in {"prepare", "submit", "validate_input", "status", "reconcile", "collect", "preflight"} and isinstance(package, dict):
        pass
    elif operation in {"prepare", "submit", "validate_input"}:
        raise InterfaceError("PACKAGE_REQUIRED", "This operation requires the immutable package object", EXIT_INVALID)

    if isinstance(package, dict):
        profile_id = package.get("resource_profile")
        if not isinstance(profile_id, str) or not profile_id.strip():
            raise InterfaceError("RESOURCE_PROFILE_ID_REQUIRED", "package.resource_profile must be a backend-owned profile identifier", EXIT_INVALID)
        local_config = load_callable_config(project_root)
        profiles = local_config["resource_profiles"]
        if profile_id not in profiles:
            raise InterfaceError("RESOURCE_PROFILE_NOT_CONFIGURED", f"Resource profile {profile_id!r} is not configured locally for BeiLong", EXIT_BLOCKED)
        profile = profiles[profile_id]
        if not isinstance(profile, dict):
            raise InterfaceError("BACKEND_CONFIG_INVALID", f"Resource profile {profile_id!r} must be an object", EXIT_BLOCKED)
        package_has_overrides = "resource_overrides" in package
        request_has_overrides = "resource_overrides" in shared
        package_overrides = package.get("resource_overrides")
        request_overrides = shared.get("resource_overrides")
        if package_has_overrides and request_has_overrides and package_overrides != request_overrides:
            raise InterfaceError(
                "RESOURCE_OVERRIDES_CONFLICT",
                "Request-level resource_overrides must exactly match package.resource_overrides when both are supplied",
                EXIT_INVALID,
            )
        if operation == "validate_input" and (package_has_overrides or request_has_overrides):
            raise InterfaceError(
                "RESOURCE_OVERRIDES_NOT_APPLICABLE",
                "resource_overrides apply only to prepare/submit calculation packages, not validate_input",
                EXIT_INVALID,
            )
        if request_has_overrides or package_has_overrides:
            resource_overrides = request_overrides if request_has_overrides else package_overrides
            if resource_overrides is None:
                raise InterfaceError(
                    "RESOURCE_OVERRIDES_INVALID",
                    "resource_overrides must be an object when supplied",
                    EXIT_INVALID,
                )
            profile = apply_resource_overrides(profile, resource_overrides)

        files = []
        input_groups = [("input", package.get("inputs", [])), ("dependency", package.get("dependencies", []))]
        resolved_groups = []
        all_paths = []
        for group_name, rows in input_groups:
            if not isinstance(rows, list):
                raise InterfaceError("PACKAGE_FILE_LIST_INVALID", f"package.{group_name}s must be an array", EXIT_INVALID)
            resolved_rows = []
            for index, item in enumerate(rows):
                if not isinstance(item, dict):
                    raise InterfaceError("PACKAGE_FILE_ENTRY_INVALID", f"package.{group_name}s[{index}] must be an object", EXIT_INVALID)
                local_path = item.get("local_path")
                if not isinstance(local_path, str) or not local_path:
                    raise InterfaceError("LOCAL_INPUT_PATH_REQUIRED", f"package.{group_name}s[{index}] has no local_path", EXIT_INVALID)
                try:
                    resolved = Path(local_path).expanduser().resolve(strict=True)
                except OSError as exc:
                    raise InterfaceError("LOCAL_INPUT_MISSING", f"Local input for {group_name} entry {index} is unavailable", EXIT_INVALID) from exc
                if Path(local_path).expanduser().is_symlink() or not resolved.is_file():
                    raise InterfaceError("LOCAL_INPUT_NOT_FILE", f"Local input for {group_name} entry {index} must be a regular non-symlink file", EXIT_BLOCKED)
                resolved_rows.append((index, item, resolved))
                all_paths.append(resolved)
            resolved_groups.append((group_name, resolved_rows))
        if not all_paths:
            raise InterfaceError("INPUT_FILES_REQUIRED", "package.inputs must include the primary input file", EXIT_INVALID)
        try:
            common_root = Path(os.path.commonpath([str(item) for item in all_paths]))
        except ValueError as exc:
            raise InterfaceError("INPUT_PATHS_HAVE_NO_COMMON_ROOT", "Selected input files must share a local package root", EXIT_INVALID) from exc
        if common_root.is_file():
            common_root = common_root.parent
        seen_remote = set()
        for group_name, resolved_rows in resolved_groups:
            for index, item, resolved in resolved_rows:
                digest = item.get("sha256")
                if not isinstance(digest, str) or not SHA_RE.fullmatch(digest.lower()):
                    raise InterfaceError("INVALID_FILE_DIGEST", f"package.{group_name}s[{index}].sha256 must be a lowercase SHA-256", EXIT_INVALID)
                role = item.get("role") or ("primary_input" if group_name == "input" and index == 0 else "dependency")
                artifact_id = item.get("artifact_id") or item.get("reference") or ("sha256:" + digest)
                format_id = item.get("format_id") or "unknown"
                relative = resolved.relative_to(common_root).as_posix()
                remote_path = validate_relpath("files/" + relative, f"package.{group_name}s[{index}].remote_path")
                if remote_path in seen_remote:
                    raise InterfaceError("DUPLICATE_REMOTE_PATH", f"Duplicate generated remote input path: {remote_path}", EXIT_INVALID)
                seen_remote.add(remote_path)
                files.append({
                    "artifact_id": str(artifact_id), "format_id": str(format_id), "role": str(role),
                    "local_path": str(resolved), "remote_path": remote_path, "sha256": digest.lower(),
                    "size_bytes": item.get("size_bytes"), "package_group": group_name,
                    "package_relative_path": relative,
                })

        requested = package.get("requested_outputs", [])
        if not isinstance(requested, list) or any(not isinstance(x, str) or not x.strip() for x in requested):
            raise InterfaceError("INVALID_REQUESTED_OUTPUTS", "package.requested_outputs must be an array of output identifiers", EXIT_INVALID)
        required_output_ids = REQUIRED_OUTPUTS_BY_OPERATION.get(
            str(package.get("calculation_operation")), ()
        )
        missing_required_outputs = [item for item in required_output_ids if item not in requested]
        if missing_required_outputs:
            raise InterfaceError(
                "REQUIRED_OUTPUT_NOT_REQUESTED",
                "Calculation operation requires declared output(s): " + ", ".join(missing_required_outputs),
                EXIT_BLOCKED,
            )
        shared_output_profiles = local_config.get("output_profiles", {})
        profile_output_profiles = profile.get("outputs")
        if profile_output_profiles is None:
            profile_output_profiles = {}
        if not isinstance(profile_output_profiles, dict):
            raise InterfaceError("BACKEND_CONFIG_INVALID", "Resource profile outputs must be an object", EXIT_BLOCKED)
        output_profiles = {**shared_output_profiles, **profile_output_profiles}
        selected = []
        for output_id in requested:
            spec = output_profiles.get(output_id)
            if not isinstance(spec, dict) and output_id in STANDARD_LOG_OUTPUTS:
                format_id, role, path, _suffix = STANDARD_LOG_OUTPUTS[output_id]
                spec = {"format_id": format_id, "role": role, "path": path}
            if not isinstance(spec, dict):
                raise InterfaceError("OUTPUT_PROFILE_NOT_CONFIGURED", f"Requested output {output_id!r} is not defined in the local BeiLong resource profile", EXIT_BLOCKED)
            selected.append({
                "artifact_id": output_id,
                "format_id": str(spec.get("format_id") or output_id),
                "role": str(spec.get("role") or "result"),
                "remote_path": validate_relpath(spec.get("path"), f"outputs.{output_id}.path"),
            })

        internal["package"] = {
            "package_id": package.get("package_id") or "pkg-" + str(shared.get("package_sha256") or "")[:24],
            "engine_name": engine_name,
            "required_packages": package.get("required_packages"),
            "claimed_package_sha256": shared.get("package_sha256"),
            "parent_package_sha256": package.get("parent_package_sha256"),
            "project_root": str(project_root),
            "files": files,
            "calculation_operation": package.get("calculation_operation"),
            "resource_profile": profile,
            "resource_profile_id": profile_id,
            "software": profile.get("software"),
            "module": profile.get("module"),
            "executable": profile.get("executable"),
            "workload_class": profile.get("workload_class", ""),
            "purpose": profile.get("purpose", "production"),
            "application_check": profile.get("application_check"),
            "selected_outputs": selected,
        }
        internal["package"]["backend_profile_sha256"] = sha256_bytes(canonical_json(profile))
        internal["shared_package"] = package
        internal["claimed_package_sha256"] = shared.get("package_sha256")

    auth = shared.get("authorization")
    if auth is not None and not isinstance(auth, dict):
        raise InterfaceError("INVALID_AUTHORIZATION", "authorization must be an object", EXIT_INVALID)
    source_present, source_value = resolve_authorization_source(
        shared, auth if isinstance(auth, dict) else None
    )
    if auth is not None:
        execution_authorization = {
            "authorization_ref": auth.get("authorization_ref"),
            "authorization_digest": auth.get("authorization_digest"),
            "package_sha256": auth.get("package_sha256"),
            "calculation_operation": auth.get("calculation_operation"),
            "receipt": auth.get("receipt"),
        }
        if source_present:
            execution_authorization["authorization_source"] = source_value
        internal["execution_authorization"] = execution_authorization
    elif source_present:
        # Preserve an optional top-level alias for downstream fail-closed checks.
        internal["execution_authorization"] = {"authorization_source": source_value}
    internal["package_sha256"] = shared.get("package_sha256")
    return internal

def validate_invocation(request: dict[str, Any]) -> dict[str, str]:
    invocation = request.get("invocation")
    if not isinstance(invocation, dict):
        raise InterfaceError("INVOCATION_REQUIRED", "invocation reference is required", EXIT_INVALID)
    values = {}
    required = ("invocation_id", "idempotency_ref", "pipeline_task_ref")
    for name in required:
        value = invocation.get(name)
        if not isinstance(value, str) or not value.strip() or not SAFE_ID_RE.fullmatch(value.strip()):
            raise InterfaceError("INVALID_INVOCATION_REFERENCE", f"Pipeline invocation reference {name} must be a non-empty stable identifier", EXIT_INVALID)
        values[name] = value.strip()
    for name in ("project_run_ref", "pipeline_run_ref", "stage_ref"):
        value = invocation.get(name) or "not-provided"
        if not isinstance(value, str) or not SAFE_ID_RE.fullmatch(value):
            raise InterfaceError("INVALID_INVOCATION_REFERENCE", f"Pipeline invocation reference {name} is invalid", EXIT_INVALID)
        values[name] = value
    return values

def _positive_resource_integer(raw: Any, name: str, *, error_code: str = "INVALID_RESOURCE_PROFILE") -> int:
    if isinstance(raw, bool):
        value = 0
    elif isinstance(raw, int):
        value = raw
    elif isinstance(raw, str) and re.fullmatch(r"[1-9][0-9]*", raw.strip()):
        value = int(raw.strip())
    else:
        value = 0
    if value < 1:
        raise InterfaceError(error_code, f"{name} must be a positive integer", EXIT_INVALID)
    return value


def _validate_cpu_allocation(resources: dict[str, Any]) -> int:
    nodes = _positive_resource_integer(resources.get("nodes"), "nodes")
    ntasks = _positive_resource_integer(resources.get("ntasks"), "ntasks")
    cpus_per_task = _positive_resource_integer(resources.get("cpus_per_task"), "cpus_per_task")
    allocated = ntasks * cpus_per_task
    max_cores = resources.get("max_cores_per_node")
    if max_cores is not None:
        max_cores = _positive_resource_integer(max_cores, "max_cores_per_node")
        capacity = nodes * max_cores
        if allocated > capacity:
            raise InterfaceError(
                "RESOURCE_ALLOCATION_OVERSUBSCRIBED",
                f"Requested Slurm CPU allocation is {allocated} cores "
                f"({ntasks} ntasks × {cpus_per_task} cpus_per_task), "
                f"exceeding the local profile capacity of {capacity} cores "
                f"({nodes} nodes × {max_cores} cores_per_node)",
                EXIT_BLOCKED,
                {"allocated_cores": allocated, "profile_capacity_cores": capacity},
            )
    return allocated


def _memory_bytes(raw: Any, field_name: str, *, error_code: str) -> int:
    if not isinstance(raw, str) or any(c in raw for c in "\r\n\x00"):
        raise InterfaceError(error_code, f"{field_name} must be a Slurm memory value such as 16G", EXIT_INVALID)
    match = re.fullmatch(r"([1-9][0-9]*)([KMGTP]?)", raw.strip(), re.IGNORECASE)
    if not match:
        raise InterfaceError(error_code, f"{field_name} must be a positive integer with an optional K/M/G/T/P unit", EXIT_INVALID)
    amount = int(match.group(1))
    unit = (match.group(2) or "M").upper()
    powers = {"K": 1, "M": 2, "G": 3, "T": 4, "P": 5}
    return amount * (1024 ** powers[unit])


def apply_resource_overrides(profile: dict[str, Any], overrides: Any) -> dict[str, Any]:
    """Apply only Pipeline's resource-reduction hints beneath a local profile ceiling."""
    if overrides is None:
        return dict(profile)
    if not isinstance(overrides, dict):
        raise InterfaceError("RESOURCE_OVERRIDES_INVALID", "resource_overrides must be an object", EXIT_INVALID)
    allowed = {"ntasks", "cpus_per_task", "memory"}
    unknown = sorted(set(overrides) - allowed)
    if unknown:
        raise InterfaceError(
            "RESOURCE_OVERRIDE_NOT_ALLOWED",
            "Only ntasks, cpus_per_task and memory may be overridden; "
            f"unsupported fields: {', '.join(str(x) for x in unknown)}",
            EXIT_BLOCKED,
        )
    ceiling = validate_resources(profile)
    effective = dict(ceiling)
    for field in ("ntasks", "cpus_per_task"):
        if field not in overrides:
            continue
        requested = _positive_resource_integer(
            overrides[field], field, error_code="RESOURCE_OVERRIDES_INVALID"
        )
        if requested > ceiling[field]:
            raise InterfaceError(
                "RESOURCE_OVERRIDE_EXCEEDS_PROFILE",
                f"resource_overrides.{field}={requested} exceeds the local profile limit {ceiling[field]}",
                EXIT_BLOCKED,
                {"field": field, "requested": requested, "profile_limit": ceiling[field]},
            )
        effective[field] = requested
    if "memory" in overrides:
        requested_memory = overrides["memory"]
        requested_bytes = _memory_bytes(
            requested_memory, "resource_overrides.memory", error_code="RESOURCE_OVERRIDES_INVALID"
        )
        profile_bytes = _memory_bytes(
            ceiling["memory"], "local profile memory", error_code="INVALID_RESOURCE_PROFILE"
        )
        if requested_bytes > profile_bytes:
            raise InterfaceError(
                "RESOURCE_OVERRIDE_EXCEEDS_PROFILE",
                f"resource_overrides.memory={requested_memory} exceeds the local profile limit {ceiling['memory']}",
                EXIT_BLOCKED,
                {"field": "memory", "requested": requested_memory, "profile_limit": ceiling["memory"]},
            )
        effective["memory"] = requested_memory.strip()
    return validate_resources(effective)


def validate_resources(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise InterfaceError("RESOURCE_PROFILE_REQUIRED", "package.resource_profile is required", EXIT_INVALID)
    required = ("partition", "nodes", "ntasks", "cpus_per_task", "memory")
    out = dict(raw)
    missing = [x for x in required if x not in out or out[x] in (None, "")]
    if missing:
        raise InterfaceError("RESOURCE_PROFILE_INCOMPLETE", f"Missing resource fields: {', '.join(missing)}", EXIT_INVALID)
    for key in ("nodes", "ntasks", "cpus_per_task"):
        out[key] = _positive_resource_integer(out[key], key)
    if out.get("max_cores_per_node") is not None:
        out["max_cores_per_node"] = _positive_resource_integer(
            out["max_cores_per_node"], "max_cores_per_node"
        )
    _validate_cpu_allocation(out)
    for key in ("partition", "memory"):
        if not isinstance(out[key], str) or not out[key].strip() or any(c in out[key] for c in "\r\n\x00"):
            raise InterfaceError("INVALID_RESOURCE_PROFILE", f"{key} must be a non-empty single-line string", EXIT_INVALID)
        out[key] = out[key].strip()
    raw_time = out.get("time")
    if raw_time is None or (isinstance(raw_time, str) and raw_time.strip().upper() in {"", "UNLIMITED"}):
        out["time"] = None
    elif not isinstance(raw_time, str) or any(c in raw_time for c in "\r\n\x00"):
        raise InterfaceError("INVALID_RESOURCE_PROFILE", "time must be a single-line finite Slurm duration or UNLIMITED", EXIT_INVALID)
    else:
        out["time"] = raw_time.strip()
        duration = parse_slurm_duration(out["time"])
        if duration is None or duration <= 0:
            raise InterfaceError("INVALID_RESOURCE_PROFILE", "time must be a positive finite Slurm duration or UNLIMITED", EXIT_INVALID)
    for key in ("account", "qos", "gres"):
        if out.get(key) is not None:
            if not isinstance(out[key], str) or any(c in out[key] for c in "\r\n\x00"):
                raise InterfaceError("INVALID_RESOURCE_PROFILE", f"{key} must be a single-line string", EXIT_INVALID)
            out[key] = out[key].strip()
    return out



def contract_package_digest(package: dict[str, Any]) -> str:
    """Match Pipeline's canonical immutable package identity exactly."""
    inputs = package.get("inputs")
    dependencies = package.get("dependencies", [])
    requested = package.get("requested_outputs", [])
    if not isinstance(inputs, list) or not inputs or not isinstance(dependencies, list) or not isinstance(requested, list):
        raise InterfaceError("PACKAGE_MANIFEST_INVALID", "package.inputs must be non-empty; dependencies and requested_outputs must be arrays", EXIT_INVALID)
    def project(rows: list[Any], keys: tuple[str, ...], label: str) -> list[dict[str, Any]]:
        result = []
        for item in rows:
            if not isinstance(item, dict):
                raise InterfaceError("PACKAGE_MANIFEST_INVALID", f"{label} entries must be objects", EXIT_INVALID)
            result.append({key: item.get(key) for key in keys})
        return result
    identity = {
        "calculation_operation": str(package.get("calculation_operation") or ""),
        "resource_profile": str(package.get("resource_profile") or ""),
        "requested_outputs": sorted(str(x) for x in requested),
        "inputs": project(inputs, ("artifact_id", "sha256", "format_id", "role"), "inputs"),
        "dependencies": project(dependencies, ("reference", "sha256", "format_id", "role", "name"), "dependencies"),
    }
    return sha256_bytes(canonical_json(identity))



MODULE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.+-]*(?:/[A-Za-z0-9][A-Za-z0-9_.+-]*)*$")
LAMMPS_PACKAGE_RE = re.compile(r"^[A-Z][A-Z0-9-]*$")


def validate_prerequisite_modules(raw: Any) -> list[str]:
    """Validate locally configured ORCA prerequisite module identifiers."""
    if raw is None:
        return []
    if not isinstance(raw, list) or len(raw) > 16:
        raise InterfaceError(
            "ORCA_PREREQUISITE_MODULES_INVALID",
            "ORCA prerequisite_modules must be a list containing at most 16 safe module identifiers",
            EXIT_BLOCKED,
        )
    if any(not isinstance(item, str) or not MODULE_NAME_RE.fullmatch(item) for item in raw):
        raise InterfaceError(
            "ORCA_PREREQUISITE_MODULES_INVALID",
            "ORCA prerequisite_modules contains an unsafe module identifier",
            EXIT_BLOCKED,
        )
    if len(set(raw)) != len(raw):
        raise InterfaceError(
            "ORCA_PREREQUISITE_MODULES_INVALID",
            "ORCA prerequisite_modules must not contain duplicates",
            EXIT_BLOCKED,
        )
    return list(raw)


def validate_lammps_package_capabilities(required_raw: Any, supported_raw: Any) -> list[str]:
    """Fail closed unless request package requirements are declared and built into the selected profile."""
    if not isinstance(supported_raw, list) or not supported_raw:
        raise InterfaceError(
            "LAMMPS_PROFILE_PACKAGES_UNDECLARED",
            "The selected LAMMPS resource profile must explicitly declare supported_packages",
            EXIT_BLOCKED,
        )
    if not isinstance(required_raw, list) or not required_raw:
        raise InterfaceError(
            "LAMMPS_REQUIRED_PACKAGES_UNDECLARED",
            "A LAMMPS request must explicitly declare a non-empty required_packages list",
            EXIT_BLOCKED,
        )
    for label, values in (("supported_packages", supported_raw), ("required_packages", required_raw)):
        if any(not isinstance(value, str) or not LAMMPS_PACKAGE_RE.fullmatch(value) for value in values):
            raise InterfaceError(
                "LAMMPS_PACKAGE_LIST_INVALID",
                f"LAMMPS {label} must contain uppercase package identifiers",
                EXIT_BLOCKED,
            )
        if len(set(values)) != len(values):
            raise InterfaceError(
                "LAMMPS_PACKAGE_LIST_INVALID",
                f"LAMMPS {label} must not contain duplicates",
                EXIT_BLOCKED,
            )
    unsupported = sorted(set(required_raw) - set(supported_raw))
    if unsupported:
        raise InterfaceError(
            "LAMMPS_REQUIRED_PACKAGES_UNSUPPORTED",
            "The selected LAMMPS build does not include required package(s): " + ", ".join(unsupported),
            EXIT_BLOCKED,
            {
                "required_packages": list(required_raw),
                "supported_packages": list(supported_raw),
                "unsupported_packages": unsupported,
            },
        )
    return list(required_raw)


def validate_package(request: dict[str, Any]) -> dict[str, Any]:
    package = request.get("package")
    if not isinstance(package, dict):
        raise InterfaceError("PACKAGE_REQUIRED", "package object is required", EXIT_INVALID)
    shared_package = request.get("shared_package")
    if not isinstance(shared_package, dict):
        raise InterfaceError("PACKAGE_REQUIRED", "shared package manifest is missing", EXIT_INVALID)
    claimed = request.get("claimed_package_sha256") or package.get("claimed_package_sha256")
    if not isinstance(claimed, str) or not SHA_RE.fullmatch(claimed.lower()):
        raise InterfaceError("PACKAGE_DIGEST_REQUIRED", "top-level package_sha256 must be a 64-character SHA-256", EXIT_INVALID)
    computed = contract_package_digest(shared_package)
    engine_name = resolve_engine_name(
        request.get("engine_name"),
        shared_package.get("engine_name"),
        shared_package.get("calculation_operation"),
    )
    calculation_operation = shared_package.get("calculation_operation")
    if calculation_operation not in ENGINE_OPERATIONS.get(engine_name, frozenset()) and not (
        request.get("operation") == "validate_input" and calculation_operation == "cp2k.validate_input"
    ):
        raise InterfaceError(
            "UNSUPPORTED_CALCULATION_OPERATION",
            f"{calculation_operation!r} is not a supported operation for engine {engine_name!r}",
            EXIT_BLOCKED,
        )
    if claimed.lower() != computed:
        raise InterfaceError("PACKAGE_DIGEST_MISMATCH", "package_sha256 differs from Pipeline's canonical immutable package identity", EXIT_BLOCKED,
                             {"computed_package_sha256": computed})

    project_root = Path(package["project_root"]).expanduser().resolve(strict=True)
    if not project_root.is_dir():
        raise InterfaceError("PROJECT_ROOT_INVALID", "Installed Skill project root is not an existing directory", EXIT_BLOCKED)
    raw_files = package.get("files")
    if not isinstance(raw_files, list) or not raw_files:
        raise InterfaceError("INPUT_FILES_REQUIRED", "The immutable package has no explicitly selected local input/dependency files", EXIT_INVALID)
    manifest = []
    by_remote = {}
    by_local = {}
    for index, item in enumerate(raw_files):
        if not isinstance(item, dict):
            raise InterfaceError("INVALID_FILE_ENTRY", f"package file {index} must be an object", EXIT_INVALID)
        local_raw = item.get("local_path")
        expected = item.get("sha256")
        remote_rel = validate_relpath(item.get("remote_path"), f"package.files[{index}].remote_path")
        if not isinstance(local_raw, str) or not local_raw:
            raise InterfaceError("INVALID_FILE_ENTRY", f"package file {index} is missing local_path", EXIT_INVALID)
        if not isinstance(expected, str) or not SHA_RE.fullmatch(expected.lower()):
            raise InterfaceError("INVALID_FILE_DIGEST", f"package file {index} requires a valid SHA-256", EXIT_INVALID)
        local = Path(local_raw).expanduser()
        if local.is_symlink():
            raise InterfaceError("LOCAL_INPUT_SYMLINK", f"Selected input for role {item.get('role')} must not be a symlink", EXIT_BLOCKED)
        try:
            resolved = local.resolve(strict=True)
        except OSError as exc:
            raise InterfaceError("LOCAL_INPUT_MISSING", f"Selected input for role {item.get('role')} is unavailable", EXIT_INVALID) from exc
        if not resolved.is_file():
            raise InterfaceError("LOCAL_INPUT_NOT_FILE", f"Selected input for role {item.get('role')} is not a regular file", EXIT_INVALID)
        digest = sha256_file(resolved)
        if digest != expected.lower():
            raise InterfaceError("INPUT_DIGEST_MISMATCH", f"SHA-256 mismatch for selected input artifact {item.get('artifact_id')}", EXIT_BLOCKED,
                                 {"expected": expected.lower(), "actual": digest})
        if remote_rel in by_remote or str(resolved) in by_local:
            raise InterfaceError("DUPLICATE_PACKAGE_INPUT", "Immutable package contains duplicate local or remote file entries", EXIT_INVALID)
        artifact_id = item.get("artifact_id")
        format_id = item.get("format_id")
        role = item.get("role")
        if not all(isinstance(x, str) and x.strip() for x in (artifact_id, format_id, role)):
            raise InterfaceError("INPUT_METADATA_REQUIRED", f"Package file {index} requires artifact ID, format ID and role", EXIT_INVALID)
        size = resolved.stat().st_size
        if item.get("size_bytes") is not None and int(item["size_bytes"]) != size:
            raise InterfaceError("INPUT_SIZE_MISMATCH", f"Byte size mismatch for artifact {artifact_id}", EXIT_BLOCKED)
        row = {
            "local_path": str(resolved), "remote_path": remote_rel, "sha256": digest,
            "size_bytes": size, "artifact_id": artifact_id.strip(),
            "format_id": format_id.strip(), "role": role.strip(),
            "package_group": item.get("package_group"),
        }
        manifest.append(row)
        by_remote[remote_rel] = row
        by_local[str(resolved)] = row

    primary_roles = {"primary_input", f"{engine_name}_input"}
    if engine_name == "cp2k":
        primary_roles.add("cp2k_input")
    primary_rows = [x for x in manifest if x["role"] in primary_roles]
    if not primary_rows:
        allowed_suffixes = {
            "cp2k": {".inp", ".cp2k"},
            "orca": {".inp"},
            "lammps": {".lmp", ".lammps", ".in"},
        }[engine_name]
        input_candidates = [x for x in manifest if x.get("package_group") == "input"]
        deck_candidates = [x for x in input_candidates if Path(x["local_path"]).suffix.lower() in allowed_suffixes]
        if len(deck_candidates) == 1:
            primary_rows = deck_candidates
            deck_candidates[0]["role"] = "primary_input"
    if len(primary_rows) != 1:
        raise InterfaceError("PRIMARY_INPUT_AMBIGUOUS", f"Exactly one {engine_name} primary input must be identified by role or a unique supported input file", EXIT_INVALID)
    primary = primary_rows[0]
    if engine_name != "cp2k" and primary["role"] != "primary_input":
        primary["role"] = "primary_input"
    if engine_name == "lammps":
        validate_lammps_sidecars(primary, manifest)

    operation = request.get("operation")
    is_validate_input = operation == "validate_input"
    if is_validate_input:
        resources = dict(package.get("resource_profile") or {})
        for field in ("software", "module", "executable", "expected_cp2k_version"):
            value = resources.get(field)
            if not isinstance(value, str) or not value.strip() or any(c in value for c in "\r\n\x00"):
                raise InterfaceError("RESOURCE_PROFILE_INCOMPLETE", f"Local validation profile must define a safe single-line {field}", EXIT_BLOCKED)
            resources[field] = value.strip()
        if resources["software"].lower() != "cp2k":
            raise InterfaceError("SOFTWARE_PROFILE_MISMATCH", "validate_input currently supports CP2K only", EXIT_BLOCKED)
        if package.get("calculation_operation") != "cp2k.validate_input":
            raise InterfaceError("VALIDATION_OPERATION_MISMATCH", "validate_input requires calculation_operation=cp2k.validate_input", EXIT_INVALID)
    else:
        resources = validate_resources(package.get("resource_profile"))
        required_profile_fields = ["software", "module"]
        if engine_name == "cp2k":
            required_profile_fields.extend(["executable", "launch_command_template"])
        elif engine_name == "lammps":
            required_profile_fields.extend(["executable", "mpi_launcher"])
        for field in required_profile_fields:
            value = resources.get(field)
            if not isinstance(value, str) or not value.strip() or any(c in value for c in "\r\n\x00"):
                raise InterfaceError("RESOURCE_PROFILE_INCOMPLETE", f"Local {engine_name} resource profile must define a safe single-line {field}", EXIT_BLOCKED)
            resources[field] = value.strip()
        if resources["software"].lower() != engine_name:
            raise InterfaceError("SOFTWARE_PROFILE_MISMATCH", f"Resource profile software must match engine_name={engine_name}", EXIT_BLOCKED)
        if engine_name == "lammps" and resources["mpi_launcher"] not in {"srun", "mpirun"}:
            raise InterfaceError("LAMMPS_MPI_LAUNCHER_INVALID", "LAMMPS mpi_launcher must be explicitly configured as srun or mpirun", EXIT_BLOCKED)
        if engine_name == "orca":
            resources["prerequisite_modules"] = validate_prerequisite_modules(
                resources.get("prerequisite_modules")
            )
        elif resources.get("prerequisite_modules") not in (None, []):
            raise InterfaceError(
                "PREREQUISITE_MODULES_ENGINE_UNSUPPORTED",
                "prerequisite_modules is currently supported only for ORCA profiles",
                EXIT_BLOCKED,
            )
        if engine_name == "lammps":
            package["required_packages"] = validate_lammps_package_capabilities(
                package.get("required_packages"), resources.get("supported_packages")
            )
        if engine_name == "lammps" and PurePosixPath(primary["remote_path"]).name != "in.lammps":
            raise InterfaceError("LAMMPS_INPUT_NAME_REQUIRED", "LAMMPS primary input must be named in.lammps so the generated launcher uses the contracted -in in.lammps argument", EXIT_BLOCKED)
    if not isinstance(package.get("calculation_operation"), str) or not package["calculation_operation"].strip():
        raise InterfaceError("CALCULATION_OPERATION_REQUIRED", "package.calculation_operation is required", EXIT_INVALID)
    if package.get("purpose", "production") not in {"smoke", "production", "benchmark"}:
        raise InterfaceError("INVALID_PURPOSE", "purpose must be smoke, production or benchmark", EXIT_INVALID)

    if is_validate_input:
        app_check = None
        selected_norm = []
    else:
        app = package.get("application_check")
        if not isinstance(app, dict):
            raise InterfaceError("APPLICATION_CHECK_NOT_CONFIGURED", "The local resource profile must define application_check", EXIT_BLOCKED)
        stdout_rel = validate_relpath(app.get("stdout"), "application_check.stdout")
        marker = app.get("success_marker")
        if not isinstance(marker, str) or not marker.strip() or any(c in marker for c in "\r\n\x00"):
            raise InterfaceError("SUCCESS_MARKER_REQUIRED", "The local resource profile must define application_check.success_marker", EXIT_BLOCKED)
        expected_outputs = app.get("expected_outputs", [])
        if not isinstance(expected_outputs, list):
            raise InterfaceError("INVALID_EXPECTED_OUTPUTS", "application_check.expected_outputs must be an array", EXIT_INVALID)
        app_check = {
            "stdout": stdout_rel, "success_marker": marker.strip(),
            "expected_outputs": [validate_relpath(x, "application_check.expected_outputs[]") for x in expected_outputs],
        }

        selected = package.get("selected_outputs", [])
        if not isinstance(selected, list):
            raise InterfaceError("INVALID_SELECTED_OUTPUTS", "selected outputs must be an array", EXIT_INVALID)
        seen_ids, seen_paths, selected_norm = set(), set(), []
        for item in selected:
            if not isinstance(item, dict):
                raise InterfaceError("INVALID_SELECTED_OUTPUT", "Selected output entries must be objects", EXIT_INVALID)
            artifact_id, format_id, role = item.get("artifact_id"), item.get("format_id"), item.get("role")
            remote = validate_relpath(item.get("remote_path"), "selected_outputs.remote_path")
            if not all(isinstance(x, str) and x.strip() for x in (artifact_id, format_id, role)):
                raise InterfaceError("OUTPUT_METADATA_REQUIRED", "Selected outputs require artifact_id, format_id and role", EXIT_INVALID)
            if artifact_id in seen_ids or remote in seen_paths:
                raise InterfaceError("DUPLICATE_SELECTED_OUTPUT", "Selected output IDs and paths must be unique", EXIT_INVALID)
            seen_ids.add(artifact_id); seen_paths.add(remote)
            selected_norm.append({"artifact_id": artifact_id, "format_id": format_id, "role": role, "remote_path": remote})

    package_id = package.get("package_id")
    if not isinstance(package_id, str) or not package_id.strip() or not SAFE_ID_RE.fullmatch(package_id.strip()):
        raise InterfaceError("PACKAGE_ID_REQUIRED", "package.package_id must be a stable opaque identifier", EXIT_INVALID)

    normalized = {
        "package_id": package_id.strip(),
        "engine_name": engine_name,
        "required_packages": package.get("required_packages"),
        "claimed_package_sha256": claimed.lower(),
        "package_sha256": computed,
        # The authorization receipt is bound to the user-confirmed source
        # package, while the backend derives a separate execution-package
        # digest from this case's deck/dependencies.  Preserve that binding
        # through normalization so submit can prove it is executing the exact
        # authorized parent rather than an unrelated transformed package.
        "parent_package_sha256": package.get("parent_package_sha256"),
        "resource_profile_id": package.get("resource_profile_id"),
        "backend_profile_sha256": package.get("backend_profile_sha256"),
        "project_root": str(project_root),
        "primary_input": primary["remote_path"],
        "batch_script": None,
        "files": manifest,
        "calculation_operation": package["calculation_operation"].strip(),
        "software": resources["software"],
        "module": resources["module"],
        "executable": resources.get("executable") or ("orca" if engine_name == "orca" else None),
        "workload_class": str(resources.get("workload_class") or ""),
        "purpose": package.get("purpose", resources.get("purpose", "production")),
        "resource_profile": resources,
        "application_check": app_check,
        "selected_outputs": selected_norm,
        "expected_cp2k_version": resources.get("expected_cp2k_version"),
        "_file_by_remote": by_remote,
    }
    backend_manifest = {
        "package_sha256": computed,
        "profile_id": package.get("resource_profile_id"),
        "profile_sha256": package.get("backend_profile_sha256"),
        "files": [{k: x[k] for k in ("artifact_id", "format_id", "role", "remote_path", "sha256", "size_bytes")} for x in manifest],
        "application_check": app_check,
        "selected_outputs": selected_norm,
        "required_packages": normalized.get("required_packages"),
    }
    normalized["backend_manifest_sha256"] = sha256_bytes(canonical_json(backend_manifest))
    return normalized

def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_sbatch_directives(script: str) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for line in script.splitlines():
        match = re.match(r"^\s*#SBATCH\s+--([A-Za-z0-9-]+)(?:=(.*)|\s+(.*))?\s*$", line)
        if match:
            key = match.group(1).replace("-", "_")
            value = match.group(2) if match.group(2) is not None else (match.group(3) or "")
            found.setdefault(key, []).append(value.strip().strip('"\''))
    return found


def validate_batch_script(script: str, resources: dict[str, Any]) -> None:
    directives = parse_sbatch_directives(script)
    job_name_lines = [line.strip() for line in script.splitlines() if re.match(r"^\s*#SBATCH\s+--job-name\b", line)]
    if job_name_lines != ["#SBATCH --job-name=wcl"]:
        raise InterfaceError("SBATCH_JOB_NAME_PRIVACY", "Batch script must contain exactly one literal '#SBATCH --job-name=wcl' directive", EXIT_BLOCKED)
    allowed = {
        "job_name", "partition", "nodes", "ntasks", "cpus_per_task", "mem", "time",
        "output", "error", "account", "qos", "gres",
    }
    for line_number, line in enumerate(script.splitlines(), start=1):
        if re.match(r"^\s*#SBATCH\b", line) and not re.match(
            r"^\s*#SBATCH\s+--[A-Za-z0-9-]+(?:=.*|\s+.*)?$", line
        ):
            raise InterfaceError("UNSUPPORTED_SBATCH_DIRECTIVE", f"Unsupported SBATCH directive syntax at line {line_number}", EXIT_BLOCKED)
    unknown = sorted(set(directives) - allowed)
    if unknown:
        raise InterfaceError("UNAPPROVED_SBATCH_DIRECTIVE", f"Batch script contains unsupported SBATCH directives: {', '.join(unknown)}", EXIT_BLOCKED)
    required = {
        "job_name": "wcl",
        "partition": resources["partition"],
        "nodes": str(resources["nodes"]),
        "ntasks": str(resources["ntasks"]),
        "cpus_per_task": str(resources["cpus_per_task"]),
        "mem": resources["memory"],
        "output": f"{REMOTE_LOGS}/wcl-%j.out",
        "error": f"{REMOTE_LOGS}/wcl-%j.err",
    }
    if resources.get("time") is not None:
        required["time"] = resources["time"]
    elif directives.get("time"):
        raise InterfaceError("SBATCH_TIME_NOT_APPROVED", "Batch script must omit --time when profile has no finite time limit", EXIT_BLOCKED)
    for key, expected in required.items():
        vals = directives.get(key, [])
        if vals != [str(expected)]:
            raise InterfaceError("SBATCH_DIRECTIVE_MISMATCH", f"Batch script must contain exactly one --{key.replace('_', '-')}={expected}", EXIT_BLOCKED)
    for key in ("account", "qos", "gres"):
        expected = resources.get(key)
        vals = directives.get(key, [])
        if expected:
            if vals != [str(expected)]:
                raise InterfaceError("SBATCH_DIRECTIVE_MISMATCH", f"Batch script --{key} must match the approved resource profile", EXIT_BLOCKED)
        elif vals:
            raise InterfaceError("UNAPPROVED_SBATCH_DIRECTIVE", f"Batch script contains --{key} but resource_profile does not approve it", EXIT_BLOCKED)
    # Check the allocation independently of profile parsing so this gate also
    # protects callers that validate a rendered/staged script directly.
    _validate_cpu_allocation(resources)
    thread_exports = {
        "OMP_NUM_THREADS": str(resources["cpus_per_task"]),
        "OPENBLAS_NUM_THREADS": "1",
        "MKL_NUM_THREADS": "1",
        "BLIS_NUM_THREADS": "1",
    }
    for variable, expected in thread_exports.items():
        found = re.findall(
            rf"^\s*export\s+{re.escape(variable)}\s*=\s*([0-9]+)\s*$",
            script,
            re.MULTILINE,
        )
        if found != [expected]:
            raise InterfaceError(
                "SBATCH_THREAD_EXPORT_MISMATCH",
                f"Batch script must export {variable}={expected} exactly once",
                EXIT_BLOCKED,
            )
    # Duplicates and unknown privacy-sensitive directives fail closed.
    if any(len(values) != 1 for values in directives.values()):
        raise InterfaceError("DUPLICATE_SBATCH_DIRECTIVE", "Every SBATCH directive must appear at most once", EXIT_BLOCKED)
    if directives.get("chdir"):
        raise InterfaceError("SBATCH_CHDIR_OVERRIDE", "Do not set #SBATCH --chdir; the interface supplies the opaque job directory", EXIT_BLOCKED)
    if not script.startswith("#!"):
        raise InterfaceError("BATCH_SCRIPT_SHEBANG", "Batch script must start with a shebang", EXIT_INVALID)
    if not re.search(r"^\s*(?:source|\.)\s+/public1/soft/modules/module\.sh\s*$", script, re.MULTILINE):
        raise InterfaceError("MODULE_INIT_MISSING", "BSCC-A /public1 batch scripts must initialize Modules from /public1/soft/modules/module.sh", EXIT_BLOCKED)
    loaded_modules = []
    for line in script.splitlines():
        module_match = re.match(r"^\s*module\s+load\s+(.+?)\s*$", line)
        if module_match:
            loaded_modules.extend(shlex.split(module_match.group(1)))
    if resources.get("module") and resources["module"] not in loaded_modules:
        raise InterfaceError("MODULE_LOAD_MISMATCH", "Batch script must load the exact package.module", EXIT_BLOCKED)
    if not re.search(r"^\s*umask\s+077\s*$", script, re.MULTILINE):
        raise InterfaceError("PRIVATE_UMASK_MISSING", "Batch script must set umask 077 before creating private job files", EXIT_BLOCKED)
    if re.search(r"^\s*set\s+-[^#\n]*u|^\s*set\s+-o\s+nounset\b", script, re.MULTILINE):
        raise InterfaceError("MODULE_NOUNSET_UNSAFE", "Do not enable nounset in BSCC Modules batch scripts", EXIT_BLOCKED)


def _guard_optional_cp2k_trajectory_copy(command_line: str) -> str:
    """Guard optional CP2K GEO_OPT trajectory copies so ENERGY jobs remain successful."""
    guarded = re.compile(
        r"""if\s+compgen\s+-G\s+["']\./\*-pos-1\.xyz["']\s*>\s*/dev/null\s*;\s*then\s*cp\s+-f\s+\./\*-pos-1\.xyz"""
    )
    if guarded.search(command_line):
        return command_line
    copy_pattern = re.compile(
        r'(?P<separator>^|&&|;)(?P<space>\s*)cp\s+-f\s+'
        r'(?P<source>(?:"\./\*-pos-1\.xyz"|\'\./\*-pos-1\.xyz\'|\./\*-pos-1\.xyz))'
        r'\s+(?P<destination>(?:"[^"]*"|\'[^\']*\'|[^\s;&|])+)',
    )
    expected_copies = len(re.findall(
        r'(?<![A-Za-z0-9_])cp\s+-f\s+(?:"\./\*-pos-1\.xyz"|\'\./\*-pos-1\.xyz\'|\./\*-pos-1\.xyz)\s+',
        command_line,
    ))
    if not expected_copies:
        return command_line

    def replace_copy(match: re.Match[str]) -> str:
        return (
            match.group("separator") + match.group("space")
            + 'if compgen -G "./*-pos-1.xyz" >/dev/null; then '
            + 'cp -f ./*-pos-1.xyz ' + match.group("destination") + '; fi'
        )

    revised, replacements = copy_pattern.subn(replace_copy, command_line)
    if replacements != expected_copies:
        raise InterfaceError(
            "LAUNCH_TEMPLATE_TRAJECTORY_COPY_UNSAFE",
            "Optional *-pos-1.xyz copies must use a recognized conditional glob guard",
            EXIT_BLOCKED,
        )
    return revised


def render_engine_slurm_template(package: dict[str, Any], engine_name: str) -> str:
    """Render a checked-in ORCA/LAMMPS template with only locally approved profile values."""
    resources = package["resource_profile"]
    template_path = (
        Path(__file__).resolve().parents[1]
        / "templates" / "slurm" / f"bscc-a-{engine_name}.slurm"
    )
    try:
        template = template_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise InterfaceError("ENGINE_TEMPLATE_MISSING", f"Checked-in {engine_name} Slurm template is unavailable", EXIT_BLOCKED) from exc

    primary = PurePosixPath(package["primary_input"])
    stdout_path = validate_relpath(package["application_check"]["stdout"], "application_check.stdout")
    output_paths = [stdout_path]
    output_paths.extend(package["application_check"].get("expected_outputs", []))
    output_paths.extend(item["remote_path"] for item in package["selected_outputs"])
    setup_lines = []
    for output in dict.fromkeys(output_paths):
        parent = str(PurePosixPath(output).parent)
        if parent != ".":
            setup_lines.append('mkdir -p -- "$WORKDIR"/' + shlex.quote(parent))
    deck_parent = str(primary.parent)
    deck_setup = [] if deck_parent == "." else ['cd -- "$WORKDIR"/' + shlex.quote(deck_parent)]

    directives = [
        "#SBATCH --job-name=wcl",
        f"#SBATCH --partition={resources['partition']}",
        f"#SBATCH --nodes={resources['nodes']}",
        f"#SBATCH --ntasks={resources['ntasks']}",
        f"#SBATCH --cpus-per-task={resources['cpus_per_task']}",
        f"#SBATCH --mem={resources['memory']}",
        f"#SBATCH --output={REMOTE_LOGS}/wcl-%j.out",
        f"#SBATCH --error={REMOTE_LOGS}/wcl-%j.err",
    ]
    if resources.get("time") is not None:
        directives.append(f"#SBATCH --time={resources['time']}")
    for key, flag in (("account", "--account"), ("qos", "--qos"), ("gres", "--gres")):
        if resources.get(key):
            directives.append(f"#SBATCH {flag}={resources[key]}")

    thread_exports = "\n".join([
        f"export OMP_NUM_THREADS={resources['cpus_per_task']}",
        "export OPENBLAS_NUM_THREADS=1",
        "export MKL_NUM_THREADS=1",
        "export BLIS_NUM_THREADS=1",
    ])
    replacements = {
        "@@SBATCH_DIRECTIVES@@": "\n".join(directives),
        "@@OUTPUT_SETUP@@": "\n".join(setup_lines),
        "@@DECK_SETUP@@": "\n".join(deck_setup),
        "@@MODULE_NAME@@": shlex.quote(resources["module"]),
        "@@THREAD_EXPORTS@@": thread_exports,
        "@@STDOUT_PATH@@": shlex.quote(stdout_path),
    }
    if engine_name == "orca":
        prerequisite_modules = validate_prerequisite_modules(resources.get("prerequisite_modules"))
        replacements["@@PREREQUISITE_MODULE_LOADS@@"] = "\n".join(
            "module load " + shlex.quote(module_name) for module_name in prerequisite_modules
        )
        replacements["@@INPUT_NAME@@"] = shlex.quote(primary.name)
    elif engine_name == "lammps":
        if primary.name != "in.lammps":
            raise InterfaceError("LAMMPS_INPUT_NAME_REQUIRED", "LAMMPS primary input must be named in.lammps", EXIT_BLOCKED)
        executable = resources.get("executable")
        if not isinstance(executable, str) or not executable.strip() or any(c in executable for c in "\r\n\x00"):
            raise InterfaceError("RESOURCE_PROFILE_INCOMPLETE", "LAMMPS profile must define a safe executable name", EXIT_BLOCKED)
        launcher = resources.get("mpi_launcher")
        if launcher == "srun":
            mpi_command = f'srun -n {resources["ntasks"]} "$LMP_EXE" -in in.lammps'
        elif launcher == "mpirun":
            mpi_command = f'mpirun -np {resources["ntasks"]} "$LMP_EXE" -in in.lammps'
        else:
            raise InterfaceError("LAMMPS_MPI_LAUNCHER_INVALID", "LAMMPS mpi_launcher must be explicitly configured as srun or mpirun", EXIT_BLOCKED)
        replacements["@@EXECUTABLE@@"] = shlex.quote(executable)
        replacements["@@MPI_COMMAND@@"] = mpi_command
    else:
        raise InterfaceError("ENGINE_TEMPLATE_UNSUPPORTED", f"No dedicated Slurm template is registered for {engine_name}", EXIT_BLOCKED)

    for token, value in replacements.items():
        template = template.replace(token, value)
    if re.search(r"@@[A-Z0-9_]+@@", template):
        raise InterfaceError("ENGINE_TEMPLATE_RENDER_FAILED", "Checked-in engine Slurm template contains an unresolved placeholder", EXIT_BLOCKED)
    validate_batch_script(template, resources)
    return template


def render_batch_script(package: dict[str, Any]) -> str:
    """Render the BeiLong-owned Slurm script for the selected calculation engine."""
    engine_name = package.get("engine_name") or str(package.get("calculation_operation", "")).split(".", 1)[0]
    if engine_name in {"orca", "lammps"}:
        return render_engine_slurm_template(package, engine_name)
    resources = package["resource_profile"]
    template = resources.get("launch_command_template")
    if not isinstance(template, str) or not template.strip() or any(c in template for c in "\r\n\x00"):
        raise InterfaceError("LAUNCH_TEMPLATE_INVALID", "Local profile launch_command_template must be one non-empty shell command line", EXIT_BLOCKED)
    placeholders = re.findall(r"\{([^{}]+)\}", template)
    allowed = {"executable", "input", "stdout", "ntasks", "cpus_per_task"}
    unknown = sorted(set(placeholders) - allowed)
    if unknown:
        raise InterfaceError("LAUNCH_TEMPLATE_PLACEHOLDER_UNSUPPORTED", "Local launch template contains unsupported placeholders: " + ", ".join(unknown), EXIT_BLOCKED)
    required_placeholders = {"executable", "input", "stdout"}
    if not required_placeholders.issubset(set(placeholders)):
        raise InterfaceError("LAUNCH_TEMPLATE_PLACEHOLDER_MISSING", "Local launch template must use {executable}, {input}, and {stdout}", EXIT_BLOCKED)
    primary = PurePosixPath(package["primary_input"])
    input_name = shlex.quote(primary.name)
    stdout_expr = '"$WORKDIR"/' + shlex.quote(package["application_check"]["stdout"])
    values = {
        "executable": shlex.quote(package["executable"]),
        "input": input_name,
        "stdout": stdout_expr,
        "ntasks": str(resources["ntasks"]),
        "cpus_per_task": str(resources["cpus_per_task"]),
    }
    command_line = re.sub(r"\{([A-Za-z_][A-Za-z0-9_]*)\}", lambda match: values[match.group(1)], template.strip())
    command_line = _guard_optional_cp2k_trajectory_copy(command_line)
    # All placeholders were enumerated/validated before interpolation. Do not
    # scan the rendered shell command with a generic brace regex: legitimate
    # shell parameters such as ${SLURM_SUBMIT_DIR:?} also use braces.
    if any(c in command_line for c in "\r\n\x00"):
        raise InterfaceError("LAUNCH_TEMPLATE_RENDER_FAILED", "Local launch template could not be safely rendered", EXIT_BLOCKED)

    directives = [
        "#!/usr/bin/env bash",
        "#SBATCH --job-name=wcl",
        f"#SBATCH --partition={resources['partition']}",
        f"#SBATCH --nodes={resources['nodes']}",
        f"#SBATCH --ntasks={resources['ntasks']}",
        f"#SBATCH --cpus-per-task={resources['cpus_per_task']}",
        f"#SBATCH --mem={resources['memory']}",
         f"#SBATCH --output={REMOTE_LOGS}/wcl-%j.out",
        f"#SBATCH --error={REMOTE_LOGS}/wcl-%j.err",
    ]
    if resources.get("time") is not None:
        directives.insert(7, f"#SBATCH --time={resources['time']}")
    for key, flag in (("account", "--account"), ("qos", "--qos"), ("gres", "--gres")):
        value = resources.get(key)
        if value:
            directives.append(f"#SBATCH {flag}={value}")

    setup = [
        "set -eo pipefail",
        "umask 077",
        # Slurm sets WorkDir from --chdir, but SLURM_SUBMIT_DIR can still point
        # at the shell's submission directory.  Capture the actual job working
        # directory once and use it for every generated path.
        'WORKDIR="$(pwd)"',
        'cd -- "$WORKDIR"',
    ]
    output_paths = [package["application_check"]["stdout"]]
    output_paths.extend(package["application_check"].get("expected_outputs", []))
    output_paths.extend(item["remote_path"] for item in package["selected_outputs"])
    for output in output_paths:
        parent = str(PurePosixPath(output).parent)
        if parent != ".":
            setup.append('mkdir -p -- "$WORKDIR"/' + shlex.quote(parent))
    deck_parent = str(primary.parent)
    if deck_parent != ".":
        setup.append('cd -- "$WORKDIR"/' + shlex.quote(deck_parent))
    setup.extend([
        "source /public1/soft/modules/module.sh",
        "module load " + shlex.quote(resources["module"]),
        f"export OMP_NUM_THREADS={resources['cpus_per_task']}",
        "export OPENBLAS_NUM_THREADS=1",
        "export MKL_NUM_THREADS=1",
        "export BLIS_NUM_THREADS=1",
        command_line,
    ])
    script = "\n".join(directives + [""] + setup) + "\n"
    validate_batch_script(script, resources)
    return script


def install_batch_script(package: dict[str, Any], key_hash: str) -> None:
    """Persist one deterministic generated script in the ignored private Skill area."""
    script = render_batch_script(package)
    # Normalize template-provided Windows line endings before hashing or writing.
    script = script.replace("\r\n", "\n")
    content = script.encode("utf-8")
    hpc_root = Path(package["project_root"]) / ".agents" / "skills" / "bscc-a-hpc-workflow" / ".hpc"
    if hpc_root.is_symlink() or (hpc_root.exists() and not hpc_root.is_dir()):
        raise InterfaceError("LOCAL_HPC_ROOT_INVALID", "The ignored local .hpc path must be a real directory, not a symlink", EXIT_BLOCKED)
    if not hpc_root.exists():
        hpc_root.mkdir(mode=0o700, parents=True, exist_ok=True)
    script_root = hpc_root / "callable-scripts"
    if script_root.is_symlink() or (script_root.exists() and not script_root.is_dir()):
        raise InterfaceError("LOCAL_SCRIPT_ROOT_INVALID", "The generated-script directory must be a real directory, not a symlink", EXIT_BLOCKED)
    if not script_root.exists():
        script_root.mkdir(mode=0o700)
    target = script_root / f"{key_hash}.slurm"
    digest = sha256_bytes(content)
    if target.exists():
        if target.is_symlink() or not target.is_file() or sha256_file(target) != digest:
            raise InterfaceError("LOCAL_BATCH_SCRIPT_COLLISION", "Generated BeiLong batch script path already exists with different content; refusing to overwrite", EXIT_BLOCKED)
    else:
        try:
            fd = os.open(str(target), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            if target.is_symlink() or not target.is_file() or sha256_file(target) != digest:
                raise InterfaceError("LOCAL_BATCH_SCRIPT_COLLISION", "Generated BeiLong batch script appeared with different content; refusing to overwrite", EXIT_BLOCKED)
        else:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
                stream.write(script)
                stream.flush()
                os.fsync(stream.fileno())
    remote_path = "scripts/job.slurm"
    if remote_path in package["_file_by_remote"]:
        existing = package["_file_by_remote"][remote_path]
        if existing.get("sha256") != digest:
            raise InterfaceError("GENERATED_SCRIPT_PATH_COLLISION", "Package already contains a different file at scripts/job.slurm", EXIT_BLOCKED)
        package["batch_script"] = remote_path
        return
    row = {
        "local_path": str(target.resolve(strict=True)),
        "remote_path": remote_path,
        "sha256": digest,
        "size_bytes": len(content),
        "artifact_id": "beilong-generated-script:" + key_hash[:20],
        "format_id": "slurm_batch_script",
        "role": "batch_script",
    }
    package["files"].append(row)
    package["_file_by_remote"][remote_path] = row
    package["batch_script"] = remote_path

def invocation_hash(ref: str) -> str:
    return sha256_bytes(ref.encode("utf-8"))


@contextlib.contextmanager
def run_lock(path: Path, timeout: float = 30.0):
    """Cross-platform advisory lock for a single invocation journal record."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = path.open("a+b")
    if path.stat().st_size == 0:
        handle.write(b"0")
        handle.flush()
    start = time.monotonic()
    try:
        if os.name == "nt":
            import msvcrt
            while True:
                try:
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    if time.monotonic() - start >= timeout:
                        raise InterfaceError("INVOCATION_BUSY", "Another process is handling this idempotency reference", EXIT_BLOCKED)
                    time.sleep(0.1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        yield
    finally:
        try:
            if os.name == "nt":
                import msvcrt
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        finally:
            handle.close()


@contextlib.contextmanager
def invocation_lock(path: Path):
    with run_lock(path):
        yield


def ledger_dir(project_root: Path) -> Path:
    return project_root / ".agents" / "skills" / "bscc-a-hpc-workflow" / ".hpc" / "job-records"


def intent_path(project_root: Path, key_hash: str) -> Path:
    return ledger_dir(project_root) / f"invocation-{key_hash}.json"


def find_job_record(project_root: Path, key_hash: str) -> tuple[Path, dict[str, Any]] | None:
    folder = ledger_dir(project_root)
    if not folder.is_dir():
        return None
    for candidate in folder.glob("*.json"):
        try:
            record = RECORD.load(candidate)
        except Exception:
            continue
        if (record.get("interface") or {}).get("idempotency_sha256") == key_hash and record.get("job_id"):
            return candidate, record
    return None


def remote_command(config: str, ssh_exe: str, command: str, *, timeout: int = DEFAULT_SSH_TIMEOUT) -> subprocess.CompletedProcess[str]:
    argv = [ssh_exe, "-F", config, "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=2", DEFAULT_ALIAS, command]
    try:
        return subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, check=False)
    except subprocess.TimeoutExpired as exc:
        raise InterfaceError("SSH_TIMEOUT", f"SSH command timed out after {timeout}s", EXIT_REMOTE) from exc
    except OSError as exc:
        raise InterfaceError("SSH_EXECUTION_ERROR", f"Unable to start Windows OpenSSH: {exc}", EXIT_REMOTE) from exc


def require_remote_success(result: subprocess.CompletedProcess[str], context: str) -> str:
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "no diagnostic").strip()
        raise InterfaceError("REMOTE_COMMAND_FAILED", f"{context} failed ({result.returncode}): {detail[:1500]}", EXIT_REMOTE)
    return result.stdout.strip()



def parse_slurm_duration(value: str) -> int | None:
    raw = str(value).strip().upper()
    if raw in {"UNLIMITED", "INFINITE", "UNLIMITED*", "NOT_SET"}:
        return None
    match = re.fullmatch(r"(?:(\d+)-)?(\d+):(\d{2})(?::(\d{2}))?", raw)
    if not match:
        return None
    days = int(match.group(1) or 0)
    first = int(match.group(2))
    minute = int(match.group(3))
    second = int(match.group(4) or 0)
    if match.group(4) is None:
        # Slurm may render short limits as MM:SS.
        return days * 86400 + first * 60 + minute
    return days * 86400 + first * 3600 + minute * 60 + second

def remote_preflight(package: dict[str, Any], config: str, ssh_exe: str, *, timeout: int = DEFAULT_SSH_TIMEOUT) -> dict[str, Any]:
    partition = shlex.quote(package["resource_profile"]["partition"])
    cmd = (
        "set -eu; "
        f"test \"$(id -un)\" = {shlex.quote(REMOTE_USER)}; "
        f"root=$(realpath -e {shlex.quote(REMOTE_ROOT)}); "
        f"test \"$root\" = {shlex.quote(REMOTE_ROOT)}; "
        f"sinfo -h -p {partition} -o '%P|%a|%l|%D|%C'"
    )
    result = remote_command(config, ssh_exe, cmd, timeout=timeout)
    raw = require_remote_success(result, "Remote identity/workspace/partition preflight")
    rows = []
    for line in raw.splitlines():
        cols = line.split("|")
        if len(cols) >= 5:
            rows.append({"partition": cols[0].rstrip("*"), "availability": cols[1].lower(), "time_limit": cols[2], "nodes": cols[3], "cpus": cols[4]})
    matching = [r for r in rows if r["partition"] == package["resource_profile"]["partition"]]
    if not matching or not any(r["availability"] == "up" for r in matching):
        raise InterfaceError("PARTITION_NOT_UP", f"Requested partition {package['resource_profile']['partition']} is not currently reported UP", EXIT_BLOCKED, {"observed": rows})
    limit = matching[0]["time_limit"]
    requested_time = package["resource_profile"].get("time")
    requested_seconds = parse_slurm_duration(requested_time) if requested_time is not None else None
    unlimited_partition = limit.strip().upper() in {"UNLIMITED", "INFINITE", "UNLIMITED*"}
    limit_seconds = parse_slurm_duration(limit)
    if not unlimited_partition and limit_seconds is None:
        raise InterfaceError("PARTITION_TIME_LIMIT_UNPARSEABLE", "Unable to interpret the selected partition's live time limit; submission is blocked", EXIT_BLOCKED)
    if requested_seconds is None and not unlimited_partition:
        raise InterfaceError("PARTITION_TIME_LIMIT_REQUIRED", "The selected partition has finite MaxTime; specify an explicit finite time not exceeding the partition limit", EXIT_BLOCKED, {"partition_time_limit": limit})
    if limit_seconds is not None and requested_seconds is not None and requested_seconds > limit_seconds:
        raise InterfaceError("PARTITION_TIME_LIMIT_EXCEEDED", "Requested wall time exceeds the selected partition's live time limit", EXIT_BLOCKED, {"partition_time_limit": limit, "requested_time": requested_time})
    return {"remote_user": REMOTE_USER, "remote_root": REMOTE_ROOT, "partition": matching[0], "ssh_alias": DEFAULT_ALIAS}


def make_job_dir(key_hash: str) -> str:
    return f"{REMOTE_JOBS}/bl-{key_hash[:24]}"


def remote_path_checks(job_dir: str, rel: str) -> tuple[str, str]:
    path = safe_remote_join(job_dir, rel)
    return path, shlex.quote(path)


def remote_sha(path: str, config: str, ssh_exe: str, job_dir: str | None = None) -> str | None:
    q = shlex.quote(path)
    if job_dir:
        rootq = shlex.quote(job_dir)
        containment = (
            f"root=$(realpath -e {rootq}) || exit 45; "
            f"parent=$(dirname {q}); parent=$(realpath -e \"$parent\") || exit 44; "
            'case "$parent/" in "$root/"*) ;; *) echo "remote path escaped job directory" >&2; exit 45;; esac; '
        )
    else:
        containment = ""
    command = (
        "set -eu; " + containment +
        f"if [ -L {q} ]; then exit 45; "
        f"elif [ -e {q} ]; then test -f {q} || exit 46; sha256sum -- {q}; "
        "else exit 44; fi"
    )
    result = remote_command(config, ssh_exe, command)
    if result.returncode == 44:
        return None
    raw = require_remote_success(result, f"Remote checksum [redacted]")
    match = re.match(r"^([0-9a-fA-F]{64})\s+", raw)
    if not match:
        raise InterfaceError("REMOTE_CHECKSUM_INVALID", "Unable to parse remote SHA-256 output", EXIT_REMOTE)
    return match.group(1).lower()


def remote_relative_path(job_dir: str, remote_path: str) -> str:
    """Return a validated path relative to job_dir for remote shell operations.

    Absolute paths are accepted only when they are lexically beneath job_dir.
    Relative paths retain the existing strict validate_relpath policy.
    """
    if not isinstance(remote_path, str) or not remote_path or any(
        char in remote_path for char in "\x00\n\r\t\\"
    ):
        raise InterfaceError("INVALID_REMOTE_PATH", "remote_path must be a valid POSIX path", EXIT_BLOCKED)

    job = PurePosixPath(job_dir)
    job_text = job.as_posix()
    if (
        not job.is_absolute()
        or job_dir != job_text
        or job_text.startswith("//")
        or "//" in job_text
        or ".." in job.parts
    ):
        raise InterfaceError("INVALID_REMOTE_PATH", "job_dir must be a canonical absolute POSIX path", EXIT_BLOCKED)

    if remote_path.startswith("/"):
        # Do not let PurePosixPath silently collapse malformed separators or
        # dot/traversal components before the workspace-boundary check.
        absolute_parts = remote_path[1:].split("/")
        if remote_path.startswith("//") or any(part in {"", ".", ".."} for part in absolute_parts):
            raise InterfaceError("INVALID_REMOTE_PATH", "absolute remote_path contains an unsafe path component", EXIT_BLOCKED)
        try:
            relative = PurePosixPath(remote_path).relative_to(job)
        except ValueError as exc:
            raise InterfaceError("INVALID_REMOTE_PATH", "absolute remote_path is outside the allowed job directory", EXIT_BLOCKED) from exc
        candidate = relative.as_posix()
    else:
        candidate = remote_path

    return validate_relpath(candidate, "remote_path")


def ensure_remote_parent(job_dir: str, remote_path: str, config: str, ssh_exe: str) -> None:
    relative_path = remote_relative_path(job_dir, remote_path)
    relative_parent = PurePosixPath(relative_path).parent
    job_path = PurePosixPath(job_dir).as_posix()
    current = job_path
    baseq = shlex.quote(job_path)
    for component in relative_parent.parts:
        if component == ".":
            continue
        current = current.rstrip("/") + "/" + component
        q = shlex.quote(current)
        cmd = (
            "set -eu; umask 077; "
            f"base=$(realpath -e {baseq}); "
            f"d={q}; "
            "if [ -L \"$d\" ]; then echo 'symlink directory refused' >&2; exit 45; fi; "
            "if [ ! -e \"$d\" ]; then mkdir -m 700 \"$d\"; fi; "
            "test -d \"$d\"; resolved=$(realpath -e \"$d\"); "
            "case \"$resolved/\" in \"$base/\"*) ;; *) echo 'remote path escaped job directory' >&2; exit 45;; esac; "
            "test \"$resolved\" = \"$d\""
        )
        result = remote_command(config, ssh_exe, cmd)
        require_remote_success(result, f"Create/check remote subdirectory {current}")


def upload_one(local_path: str, remote_path: str, job_dir: str, config: str, ssh_exe: str, scp_exe: str, expected_sha: str) -> None:
    current = remote_sha(remote_path, config, ssh_exe, job_dir)
    if current is not None:
        if current == expected_sha:
            return
        raise InterfaceError("REMOTE_FILE_COLLISION", f"Remote file exists with a different digest; refusing to overwrite: {remote_path}", EXIT_BLOCKED)
    ensure_remote_parent(job_dir, remote_path, config, ssh_exe)
    # Upload to a digest-specific temporary name and atomically hard-link it to
    # the final destination. A concurrent existing target is never overwritten.
    temp_path = remote_path + ".upload-" + expected_sha[:16]
    temp_sha = remote_sha(temp_path, config, ssh_exe, job_dir)
    if temp_sha is None:
        dest = f"{DEFAULT_ALIAS}:{shlex.quote(temp_path)}"
        argv = [scp_exe, "-F", config, "-o", "BatchMode=yes", local_path, dest]
        try:
            result = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120, check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise InterfaceError("SCP_TRANSFER_FAILED", f"SCP transfer failed for selected input: {exc}", EXIT_REMOTE) from exc
        if result.returncode != 0:
            detail = (result.stderr or result.stdout or "no diagnostic").strip()
            raise InterfaceError("SCP_TRANSFER_FAILED", f"SCP failed ({result.returncode}): {detail[:1200]}", EXIT_REMOTE)
        temp_sha = remote_sha(temp_path, config, ssh_exe, job_dir)
    if temp_sha != expected_sha:
        raise InterfaceError("STAGED_DIGEST_MISMATCH", f"Remote temporary upload SHA-256 mismatch: {remote_path}", EXIT_BLOCKED,
                             {"expected": expected_sha, "actual": temp_sha})
    qtemp = shlex.quote(temp_path)
    qdest = shlex.quote(remote_path)
    cmd = (
        "set -eu; "
        f"if ln -- {qtemp} {qdest} 2>/dev/null; then rm -- {qtemp}; "
        f"elif [ -f {qdest} ] && [ \"$(sha256sum -- {qdest} | cut -d ' ' -f 1)\" = {shlex.quote(expected_sha)} ]; then rm -- {qtemp}; "
        "else echo 'destination collision; refusing to overwrite' >&2; exit 46; fi"
    )
    result = remote_command(config, ssh_exe, cmd)
    require_remote_success(result, f"Commit uploaded file without overwrite {remote_path}")
    current = remote_sha(remote_path, config, ssh_exe, job_dir)
    if current != expected_sha:
        raise InterfaceError("STAGED_DIGEST_MISMATCH", f"Remote SHA-256 did not match selected input: {remote_path}", EXIT_BLOCKED,
                             {"expected": expected_sha, "actual": current})


def make_intent(package: dict[str, Any], invocation: dict[str, str], key_hash: str, job_dir: str, state: str) -> dict[str, Any]:
    by_remote = package["_file_by_remote"]
    primary = by_remote[package["primary_input"]]
    script = by_remote[package["batch_script"]]
    now = utc_now()
    return {
        "schema_version": 1,
        "job_id": None,
        "created_at_utc": now,
        "updated_at_utc": now,
        "status": state,
        "purpose": package["purpose"],
        "software": package["software"],
        "module": package["module"],
        "workload_class": package["workload_class"] or None,
        "project_root": package["project_root"],
        "primary_input": {"path": primary["local_path"], "project_relative_path": None, "size_bytes": primary["size_bytes"], "sha256": primary["sha256"]},
        "inputs": [{"path": x["local_path"], "project_relative_path": None, "size_bytes": x["size_bytes"], "sha256": x["sha256"]} for x in package["files"] if x.get("role") != "batch_script"],
        "job_script": {"path": script["local_path"], "project_relative_path": None, "size_bytes": script["size_bytes"], "sha256": script["sha256"]},
        "remote": {"connection_alias": DEFAULT_ALIAS, "directory": job_dir},
        "slurm": {
            "account": package["resource_profile"].get("account") or "",
            "partition": package["resource_profile"]["partition"],
            "qos": package["resource_profile"].get("qos") or None,
            "nodes": package["resource_profile"]["nodes"],
            "ntasks": package["resource_profile"]["ntasks"],
            "cpus_per_task": package["resource_profile"]["cpus_per_task"],
            "memory_requested": package["resource_profile"]["memory"],
            "time_limit": package["resource_profile"]["time"],
            "gres": package["resource_profile"].get("gres") or None,
            "state": state,
            "node_list": None, "elapsed": None, "max_rss": None, "max_rss_scope": None,
            "memory_peak_job_gib": None, "memory_peak_source": None, "exit_code": None,
        },
        "application": {"normal_termination": None, "success_marker": package["application_check"]["success_marker"],
                        "observed_marker": None, "stdout": package["application_check"]["stdout"], "stderr": None, "diagnosis": None},
        "results": [], "notes": [],
        "interface": {
            "contract_version": CONTRACT_VERSION,
            "files": [{k: x[k] for k in ("artifact_id", "format_id", "role", "remote_path", "sha256", "size_bytes")} for x in package["files"]],
            "idempotency_sha256": key_hash,
            "idempotency_ref": invocation["idempotency_ref"],
            "pipeline_task_ref": invocation["pipeline_task_ref"],
            "pipeline_run_ref": invocation["pipeline_run_ref"],
            "package_sha256": package["package_sha256"],
            "backend_manifest_sha256": package["backend_manifest_sha256"],
            "resource_profile_id": package["resource_profile_id"],
            "backend_profile_sha256": package["backend_profile_sha256"],
            "input_artifacts": [{k: x[k] for k in ("artifact_id", "format_id", "role", "sha256", "size_bytes")} for x in package["files"] if x.get("role") != "batch_script"],
            "calculation_operation": package["calculation_operation"],
            "batch_script_remote_path": package["batch_script"],
            "application_check": package["application_check"],
            "selected_outputs": package["selected_outputs"],
            "backend_revision": WORKFLOW_REVISION,
            "job_comment_token": f"bl-{key_hash[:24]}",
        },
    }


def validate_same_package(record: dict[str, Any], package: dict[str, Any]) -> None:
    prior = (record.get("interface") or {}).get("package_sha256")
    prior_manifest = (record.get("interface") or {}).get("backend_manifest_sha256")
    if prior != package["package_sha256"] or prior_manifest != package["backend_manifest_sha256"]:
        raise InterfaceError("IDEMPOTENCY_CONFLICT", "This idempotency reference was already bound to a different immutable package or backend profile manifest", EXIT_BLOCKED,
                             {"existing_package_sha256": prior, "requested_package_sha256": package["package_sha256"]})


def prepare_remote(package: dict[str, Any], job_dir: str, key_hash: str, config: str, ssh_exe: str, scp_exe: str) -> None:
    # Create only missing path components, checking each physical path before
    # proceeding. Existing symlinks are refused; no writes are made through them.
    components = [REMOTE_ROOT + "/hpc", REMOTE_JOBS, REMOTE_LOGS]
    for directory in components:
        q = shlex.quote(directory)
        rootq = shlex.quote(REMOTE_ROOT)
        cmd = (
            "set -eu; umask 077; "
            f"root=$(realpath -e {rootq}); test \"$root\" = {rootq}; "
            f"d={q}; "
            "if [ -L \"$d\" ]; then echo 'symlink directory refused' >&2; exit 45; fi; "
            "if [ ! -e \"$d\" ]; then mkdir -m 700 \"$d\"; fi; "
            "test -d \"$d\"; resolved=$(realpath -e \"$d\"); test \"$resolved\" = \"$d\""
        )
        result = remote_command(config, ssh_exe, cmd)
        require_remote_success(result, f"Create/check private workspace directory {directory}")
    qjob = shlex.quote(job_dir)
    jobsq = shlex.quote(REMOTE_JOBS)
    cmd = (
        "set -eu; umask 077; "
        f"jobs=$(realpath -e {jobsq}); test \"$jobs\" = {jobsq}; "
        f"job={qjob}; "
        "if [ -L \"$job\" ]; then echo 'symlink job directory refused' >&2; exit 45; fi; "
        "if [ ! -e \"$job\" ]; then mkdir -m 700 \"$job\"; fi; "
        "test -d \"$job\"; resolved=$(realpath -e \"$job\"); "
        "case \"$resolved/\" in \"$jobs/\"*) ;; *) echo 'job directory escaped jobs root' >&2; exit 45;; esac; "
        "test \"$resolved\" = \"$job\""
    )
    result = remote_command(config, ssh_exe, cmd)
    require_remote_success(result, "Create/check private remote package directory")
    for item in package["files"]:
        remote = safe_remote_join(job_dir, item["remote_path"])
        upload_one(item["local_path"], remote, job_dir, config, ssh_exe, scp_exe, item["sha256"])


def normalize_record_state(state: str) -> str:
    upper = str(state).upper().split()[0].split("+")[0]
    if upper in {"PENDING", "CONFIGURING", "REQUEUED", "RESIZING", "SUSPENDED", "SUBMITTED"}:
        return "QUEUED"
    if upper in {"RUNNING", "COMPLETING", "STAGE_OUT"}:
        return "RUNNING"
    if upper == "COMPLETED":
        return "COMPLETED"
    if upper in {"FAILED", "TIMEOUT", "OUT_OF_MEMORY", "CANCELLED", "NODE_FAIL", "PREEMPTED", "BOOT_FAIL", "DEADLINE"}:
        return "FAILED"
    return "BLOCKED"


def build_record_from_intent(intent: dict[str, Any], job_id: str) -> tuple[Path, dict[str, Any]]:
    if not JOB_ID_RE.fullmatch(job_id):
        raise InterfaceError("INVALID_SCHEDULER_JOB_ID", "Scheduler returned an invalid job ID", EXIT_REMOTE)
    root = Path(intent["project_root"])
    p = intent["interface"]
    try:
        primary_input = intent["primary_input"]["path"]
        script = intent["job_script"]["path"]
        inputs = [x["path"] for x in intent["inputs"] if x["path"] != primary_input]
        rsrc = intent["slurm"]
        app = intent["interface"]["application_check"]
        args = type("Args", (), {
            "project_root": str(root), "job_id": job_id, "software": intent["software"], "module": intent["module"],
            "primary_input": primary_input, "script": script, "remote_dir": intent["remote"]["directory"],
            "mem": rsrc["memory_requested"], "time": rsrc["time_limit"] or "UNLIMITED", "input": inputs,
            "workload_class": intent.get("workload_class") or "", "purpose": intent.get("purpose", "production"),
            "partition": rsrc["partition"], "connection_alias": DEFAULT_ALIAS, "account": rsrc.get("account") or "",
            "qos": rsrc.get("qos") or "", "nodes": rsrc["nodes"], "ntasks": rsrc["ntasks"],
            "cpus_per_task": rsrc["cpus_per_task"], "gres": rsrc.get("gres") or "",
            "success_marker": app["success_marker"],
        })()
        with open(os.devnull, "w", encoding="utf-8") as devnull, contextlib.redirect_stdout(devnull):
            RECORD.create(args)
        path = RECORD.target_path(root, job_id)
        record = RECORD.load(path)
        record["interface"] = p
        record["interface"]["job_id"] = job_id
        record["slurm"]["state"] = "SUBMITTED"
        record["status"] = "SUBMITTED"
        record["updated_at_utc"] = utc_now()
        RECORD.save(path, record)
    except FileExistsError:
        path = RECORD.target_path(root, job_id)
        record = RECORD.load(path)
        existing = (record.get("interface") or {}).get("idempotency_sha256")
        if existing != p["idempotency_sha256"]:
            raise InterfaceError("JOB_RECORD_COLLISION", f"Existing job record {job_id} belongs to another invocation", EXIT_BLOCKED)
    except Exception as exc:
        raise InterfaceError("JOB_RECORD_WRITE_FAILED", f"Unable to persist confirmed scheduler Job ID in BeiLong job records: {exc}", EXIT_REMOTE) from exc
    return path, record


def load_intent(project_root: Path, key_hash: str) -> tuple[Path, dict[str, Any]] | None:
    path = intent_path(project_root, key_hash)
    if path.exists():
        try:
            return path, RECORD.load(path)
        except Exception as exc:
            raise InterfaceError("INVOCATION_RECORD_CORRUPT", f"Existing idempotency record cannot be read safely: {exc}", EXIT_BLOCKED) from exc
    return None


def state_from_record(record: dict[str, Any]) -> str:
    status = record.get("status", "UNKNOWN")
    if status in {"PREPARING", "PREPARED", "SUBMISSION_UNKNOWN", "BLOCKED"}:
        return status
    scheduler_state = record.get("slurm", {}).get("state", status)
    mapped = normalize_record_state(str(scheduler_state))
    app_ok = record.get("application", {}).get("normal_termination")
    if mapped == "COMPLETED":
        if status == "PASS" and app_ok is True:
            return "COMPLETED"
        if app_ok is False or status == "FAIL":
            return "FAILED"
        return "BLOCKED"
    return mapped


def response_for_record(record: dict[str, Any], path: Path | None = None, *, operation: str | None = None,
                        invocation_id: str | None = None) -> dict[str, Any]:
    state = state_from_record(record)
    interface = record.get("interface") or {}
    outputs = []
    for item in interface.get("collected_outputs", []):
        outputs.append({
            "artifact_id": item.get("artifact_id"), "sha256": item.get("sha256"),
            "format_id": item.get("format_id"), "role": item.get("role"),
            "uri": item.get("uri"), "size_bytes": item.get("size_bytes"),
            "local_relative_path": item.get("local_relative_path"),
            "local_path": item.get("local_path"),
        })
    diagnostics = list(record.get("diagnostics", []))
    if state == "BLOCKED" and record.get("slurm", {}).get("state") == "COMPLETED":
        diagnostics.append({"code": "APPLICATION_CHECK_PENDING", "message": "Scheduler completed but application termination marker/output checks are not verified"})
    return response(
        state, operation=operation, invocation_id=invocation_id,
        job_reference=(f"beilong-job:{record['job_id']}" if record.get("job_id") else None),
        job_record_reference=(opaque_reference("beilong-record", path.name) if path else None),
        prepared_reference=(opaque_reference("beilong-prepared", interface.get("idempotency_sha256", "")) if not record.get("job_id") else None),
        package_sha256=interface.get("package_sha256"),
        input_digests=interface.get("input_artifacts", []), outputs=outputs,
        diagnostics=diagnostics,
    )


def operation_capabilities() -> dict[str, Any]:
    return response(
        "READY", operation="capabilities",
        capabilities={
            "supported_operations": ["capabilities", "preflight", "prepare", "validate_input", "submit", "status", "reconcile", "collect"],
            "supported_engine_names": ["cp2k", "orca", "lammps"],
            "supported_calculation_software": ["cp2k", "orca", "lammps"],
            "supported_calculation_operations": sorted(CALCULATION_RUN_TYPES),
            "engine_operations": {
                engine: sorted(operations)
                for engine, operations in ENGINE_OPERATIONS.items()
            },
            "workflow_scope": "Callable package dispatch for CP2K, ORCA and LAMMPS; validate_input remains CP2K-specific, while ORCA/LAMMPS submit authorization requires matching engine-specific validation evidence.",
            "authorization": {
                "required": True,
                "authorization_fields": ["authorization_ref", "authorization_digest", "package_sha256",
                                         "calculation_operation", "receipt"],
                "verification": "AVAILABLE: verifies the existing Pipeline USER_SUPPLIED authorization/report digests, exact case/dependency bytes, backend and resource binding",
                "submission_blocker": None,
                "noninteractive_submission": "ALLOWED_WITH_VERIFIED_USER_SUPPLIED_RECEIPT",
                "identity_trust": "The existing receipt explicitly records a declared local identity that is not cryptographically authenticated; this verifier does not claim otherwise.",
            },
            "side_effect_policy": {"preflight": "read-only identity and workspace check",
                                   "prepare": "creates an opaque private directory and stages only explicitly listed files; writes the existing job-record intent; never submits",
                                   "validate_input": "CP2K-only: stages the exact input/dependency manifest into a private temporary workspace, runs CP2K --version and --check, and removes that workspace; never writes a job record or submits",
                                   "submit": "requires and verifies the existing digest-bound USER_SUPPLIED authorization record, validation report and exact selected case before any submission intent or sbatch call",
                                   "status": "read-only scheduler sync through the existing job-record helper",
                                   "reconcile": "read-only exact Slurm comment lookup; never resubmits",
                                   "collect": "retrieves only selected outputs, verifies remote/local SHA-256, retains the opaque output reference, and returns same-workstation local_path only for a regular non-symlink file"},
            "local_configuration_required": ["<project>/.agents/skills/bscc-a-hpc-workflow/.hpc/callable-config.json"],
        },
    )


def do_preflight_environment(request: dict[str, Any]) -> dict[str, Any]:
    """Read-only connection and mandatory workspace check used before input validation."""
    config, ssh_exe, _ = ssh_defaults(request)
    command = (
        "set -eu; "
        f"test \"$(id -un)\" = {shlex.quote(REMOTE_USER)}; "
        f"root=$(realpath -e {shlex.quote(REMOTE_ROOT)}); "
        f"test \"$root\" = {shlex.quote(REMOTE_ROOT)}; "
        "printf 'BEILONG_IDENTITY_OK\\n'"
    )
    result = remote_command(config, ssh_exe, command)
    require_remote_success(result, "BeiLong connection/workspace preflight")
    return response("READY", diagnostics=[])


def create_validation_workspace(workspace: str, config: str, ssh_exe: str) -> None:
    rootq = shlex.quote(REMOTE_ROOT)
    targetq = shlex.quote(workspace)
    temp_root = REMOTE_ROOT + "/hpc/tmp"
    temp_root_q = shlex.quote(temp_root)
    command = (
        "set -eu; umask 077; "
        f"root=$(realpath -e {rootq}); test \"$root\" = {rootq}; "
        f"hpc={shlex.quote(REMOTE_ROOT + '/hpc')}; "
        "if [ -L \"$hpc\" ]; then echo 'hpc root is a symlink' >&2; exit 45; fi; "
        "if [ ! -e \"$hpc\" ]; then mkdir -m 700 \"$hpc\"; fi; "
        "hpc_real=$(realpath -e \"$hpc\"); test \"$hpc_real\" = \"$hpc\"; "
        f"tmp_root={temp_root_q}; "
        "if [ -L \"$tmp_root\" ]; then echo 'validation tmp root is a symlink' >&2; exit 45; fi; "
        "if [ ! -e \"$tmp_root\" ]; then mkdir -m 700 \"$tmp_root\"; fi; "
        "tmp_real=$(realpath -e \"$tmp_root\"); test \"$tmp_real\" = \"$tmp_root\"; "
        f"target={targetq}; "
        "if [ -e \"$target\" ] || [ -L \"$target\" ]; then echo 'validation workspace collision' >&2; exit 46; fi; "
        "mkdir -m 700 \"$target\"; "
        "target_real=$(realpath -e \"$target\"); "
        "case \"$target_real/\" in \"$tmp_real/\"*) ;; *) echo 'validation workspace escaped tmp root' >&2; exit 45;; esac; "
        "test \"$target_real\" = \"$target\""
    )
    result = remote_command(config, ssh_exe, command)
    require_remote_success(result, "Create isolated validation workspace")


def cleanup_validation_workspace(workspace: str, config: str, ssh_exe: str) -> None:
    """Remove and confirm removal of only this call's private validation directory."""
    targetq = shlex.quote(workspace)
    rootq = shlex.quote(REMOTE_ROOT + "/hpc/tmp")
    command = (
        "set -eu; "
        f"target={targetq}; "
        "if [ -L \"$target\" ]; then echo 'validation workspace became a symlink' >&2; exit 45; fi; "
        "if [ ! -e \"$target\" ]; then exit 0; fi; "
        "test -d \"$target\" || exit 46; "
        f"root=$(realpath -e {rootq}) || exit 47; "
        "test \"$root\" = " + rootq + " || exit 48; "
        "target_real=$(realpath -e \"$target\") || exit 49; "
        "test \"$target_real\" = \"$target\" || exit 50; "
        "case \"$target_real/\" in \"$root/\"*) rm -rf -- \"$target_real\";; *) exit 45;; esac; "
        "test ! -e \"$target\" && test ! -L \"$target\""
    )
    # Removal is idempotent and confined to the verified private tmp root, so a
    # bounded retry absorbs transient login-node/SSH latency without weakening
    # the fail-closed guarantee: after the final attempt the caller still fails.
    last_problem = "unknown transient failure"
    for attempt in range(3):
        try:
            result = remote_command(config, ssh_exe, command, timeout=60)
            if result.returncode == 0:
                return
            last_problem = f"remote exit {result.returncode}"
        except InterfaceError as exc:
            last_problem = exc.code
        except Exception as exc:  # noqa: BLE001 - normalize to a typed, sanitized failure
            last_problem = type(exc).__name__
        if attempt < 2:
            time.sleep(2 * (attempt + 1))
    raise InterfaceError(
        "VALIDATION_TEMP_CLEANUP_FAILED",
        "Unable to confirm removal of the private CP2K validation workspace after bounded retries; validation is not accepted",
        EXIT_REMOTE,
        {"last_problem": last_problem},
    )


def parse_marked_output(raw: str, begin: str, end: str) -> str:
    match = re.search(
        rf"(?:^|\n){re.escape(begin)}\r?\n(.*?)(?:\r?\n){re.escape(end)}(?:\r?\n|$)",
        raw, re.DOTALL,
    )
    return match.group(1).strip() if match else ""


def summarize_cp2k_check_output(raw: str, success: bool, return_code: int) -> str:
    if success:
        return "SUCCESS, the input could be parsed correctly."
    # Do not echo an input deck, its scientific values, or machine paths back
    # through the orchestration envelope. Keep a typed summary only.
    # Do not return parser lines: they can quote scientific input values,
    # coordinates or absolute software/input paths. The local operator can
    # re-run this read-only check locally to obtain detailed diagnostics.
    return f"CP2K --check did not produce its success marker (exit={return_code}); detailed parser output stays local to the BeiLong session."


def do_validate_input(request: dict[str, Any], package: dict[str, Any]) -> dict[str, Any]:
    """Run CP2K --version and --check in a disposable, private remote workspace.

    This operation does not create a job record, render a Slurm script, invoke a
    scheduler command or submit calculation work.
    """
    validate_invocation(request)
    config, ssh_exe, scp_exe = ssh_defaults(request)
    profile = package["resource_profile"]
    expected_version = package["expected_cp2k_version"]
    primary = package["_file_by_remote"][package["primary_input"]]
    token = uuid.uuid4().hex
    workspace = f"{REMOTE_ROOT}/hpc/tmp/validate-{token}"
    created = False
    raw = ""
    try:
        identity_command = (
            "set -eu; "
            f"test \"$(id -un)\" = {shlex.quote(REMOTE_USER)}; "
            f"root=$(realpath -e {shlex.quote(REMOTE_ROOT)}); "
            f"test \"$root\" = {shlex.quote(REMOTE_ROOT)}; "
            "printf 'BEILONG_IDENTITY_OK\\n'"
        )
        identity_result = remote_command(config, ssh_exe, identity_command)
        require_remote_success(identity_result, "BeiLong validation identity/workspace preflight")
        create_validation_workspace(workspace, config, ssh_exe)
        created = True
        for item in package["files"]:
            remote = safe_remote_join(workspace, item["remote_path"])
            upload_one(item["local_path"], remote, workspace, config, ssh_exe, scp_exe, item["sha256"])

        deck_parent = PurePosixPath(primary["remote_path"]).parent
        deck_name = PurePosixPath(primary["remote_path"]).name
        deck_directory = "" if str(deck_parent) == "." else str(deck_parent)
        cwd = workspace if not deck_directory else safe_remote_join(workspace, deck_directory)
        workspace_q = shlex.quote(workspace)
        cwd_q = shlex.quote(cwd)
        temp_root_q = shlex.quote(REMOTE_ROOT + "/hpc/tmp")
        executable_q = shlex.quote(profile["executable"])
        module_q = shlex.quote(profile["module"])
        deck_q = shlex.quote(deck_name)
        command = (
            "set -eo pipefail; umask 077; "
            f"tmp_root=$(realpath -e {temp_root_q}); "
            f"work=$(realpath -e {workspace_q}); "
            "case \"$work/\" in \"$tmp_root/\"*) ;; *) echo 'validation workspace escaped tmp root' >&2; exit 45;; esac; "
            f"cd -- {cwd_q}; "
            "source /public1/soft/modules/module.sh; "
            f"module load {module_q}; "
            f"exe=$(command -v {executable_q}) || {{ echo 'configured CP2K executable not found after module load' >&2; exit 47; }}; "
            "exe_real=$(readlink -f -- \"$exe\"); test -x \"$exe_real\"; "
            "exe_sha=$(sha256sum -- \"$exe_real\" | awk '{print $1}'); "
            "set +e; "
            "version_output=$(\"$exe_real\" --version 2>&1); version_rc=$?; "
            f"check_output=$(\"$exe_real\" --check -i {deck_q} 2>&1); check_rc=$?; "
            "set -e; "
            "printf '\\n__BEILONG_EXE_SHA256_BEGIN\\n%s\\n__BEILONG_EXE_SHA256_END\\n' \"$exe_sha\"; "
            "printf '__BEILONG_VERSION_RC=%s\\n' \"$version_rc\"; "
            "printf '__BEILONG_VERSION_BEGIN\\n%s\\n__BEILONG_VERSION_END\\n' \"$version_output\"; "
            "printf '__BEILONG_CHECK_RC=%s\\n' \"$check_rc\"; "
            "printf '__BEILONG_CHECK_BEGIN\\n%s\\n__BEILONG_CHECK_END\\n' \"$check_output\"; "
            "if [ \"$version_rc\" -ne 0 ] || [ \"$check_rc\" -ne 0 ]; then exit 48; fi"
        )
        result = remote_command(config, ssh_exe, command, timeout=180)
        raw = result.stdout or ""
        if result.returncode not in {0, 48}:
            detail = result.stderr or result.stdout or "no diagnostic"
            raise InterfaceError("CP2K_VALIDATION_REMOTE_FAILED", f"Remote CP2K validation command failed: {redact_message(detail)[:600]}", EXIT_REMOTE)

        version_rc_match = re.search(r"__BEILONG_VERSION_RC=(\d+)", raw)
        check_rc_match = re.search(r"__BEILONG_CHECK_RC=(\d+)", raw)
        exe_sha = parse_marked_output(raw, "__BEILONG_EXE_SHA256_BEGIN", "__BEILONG_EXE_SHA256_END")
        version_text = parse_marked_output(raw, "__BEILONG_VERSION_BEGIN", "__BEILONG_VERSION_END")
        check_text = parse_marked_output(raw, "__BEILONG_CHECK_BEGIN", "__BEILONG_CHECK_END")
        if not version_rc_match or not check_rc_match or not SHA_RE.fullmatch(exe_sha):
            raise InterfaceError("CP2K_VALIDATION_RECEIPT_INVALID", "Remote validation did not return version, executable digest and check receipts", EXIT_REMOTE)
        version_rc = int(version_rc_match.group(1))
        check_rc = int(check_rc_match.group(1))
        version_match = re.search(r"CP2K\s+version\s+([0-9]+(?:\.[0-9]+){1,2})", version_text, re.I)
        if not version_match:
            version_match = re.search(r"\b([0-9]{4}\.[0-9]+(?:\.[0-9]+)?)\b", version_text)
        observed_version = version_match.group(1) if version_match else ""
        # Return a normalized version receipt, not raw executable output that
        # could disclose the module installation path.
        version_evidence = f"CP2K version {observed_version}" if observed_version else ""
        if version_rc != 0 or not observed_version:
            raise InterfaceError("CP2K_VERSION_UNVERIFIED", "Unable to establish the loaded CP2K executable version", EXIT_BLOCKED)
        if observed_version != expected_version:
            raise InterfaceError("CP2K_VERSION_MISMATCH", f"Configured CP2K version {expected_version} does not match loaded version {observed_version}", EXIT_BLOCKED)
        success_marker = re.search(r"SUCCESS,\s*the input could be parsed correctly", check_text, re.I)
        check_ok = check_rc == 0 and success_marker is not None
        if not check_ok:
            summary = summarize_cp2k_check_output(check_text, False, check_rc)
            return response(
                "BLOCKED", operation="validate_input", invocation_id=request.get("invocation", {}).get("invocation_id"),
                package_sha256=package["package_sha256"],
                validation={
                    "cp2k_version": observed_version,
                    "cp2k_version_evidence": version_evidence,
                    "cp2k_executable_path": f"module://{quote(profile['module'], safe='')}/{quote(profile['executable'], safe='')}",
                    "cp2k_executable_sha256": exe_sha,
                    "cp2k_check_status": "failed",
                    "cp2k_check_output": summary,
                },
                diagnostics=[{"code": "CP2K_CHECK_FAILED", "message": summary}],
            )
        return response(
            "VALIDATED", operation="validate_input", invocation_id=request.get("invocation", {}).get("invocation_id"),
            package_sha256=package["package_sha256"],
            input_digests=[{k: x[k] for k in ("artifact_id", "format_id", "role", "sha256", "size_bytes")} for x in package["files"]],
            validation={
                "cp2k_version": observed_version,
                "cp2k_version_evidence": version_evidence,
                "cp2k_executable_path": f"module://{quote(profile['module'], safe='')}/{quote(profile['executable'], safe='')}",
                "cp2k_executable_sha256": exe_sha,
                "cp2k_check_status": "passed",
                "cp2k_check_output": summarize_cp2k_check_output(check_text, True, check_rc),
            },
            diagnostics=[],
        )
    finally:
        if created:
            cleanup_validation_workspace(workspace, config, ssh_exe)


def do_preflight(request: dict[str, Any], package: dict[str, Any]) -> dict[str, Any]:
    invocation = validate_invocation(request)
    config, ssh_exe, _ = ssh_defaults(request)
    # Render/validate the same backend-owned script that prepare will persist,
    # but do not write a local script, create remote directories or upload files.
    render_batch_script(package)
    remote_preflight(package, config, ssh_exe)
    return response("READY", package_sha256=package["package_sha256"],
                    input_digests=[{k: x[k] for k in ("artifact_id", "format_id", "role", "sha256", "size_bytes")} for x in package["files"]],
                    diagnostics=[])


def do_prepare(request: dict[str, Any], package: dict[str, Any]) -> dict[str, Any]:
    invocation = validate_invocation(request)
    key_hash = invocation_hash(invocation["idempotency_ref"])
    config, ssh_exe, scp_exe = ssh_defaults(request)
    root = Path(package["project_root"])
    folder = ledger_dir(root)
    folder.mkdir(parents=True, exist_ok=True)
    lock_path = folder / f"invocation-{key_hash}.lock"
    with invocation_lock(lock_path):
        existing_job = find_job_record(root, key_hash)
        if existing_job:
            path, record = existing_job
            validate_same_package(record, package)
            return response_for_record(record, path)
        saved = load_intent(root, key_hash)
        job_dir = make_job_dir(key_hash)
        remote_preflight(package, config, ssh_exe)
        if saved:
            intent_file, intent = saved
            validate_same_package(intent, package)
            if intent.get("status") == "SUBMISSION_UNKNOWN":
                raise InterfaceError("SUBMISSION_UNKNOWN_REQUIRES_RECONCILE", "Cannot prepare or submit again while this idempotency reference is SUBMISSION_UNKNOWN; call reconcile", EXIT_UNKNOWN)
            if intent.get("status") == "BLOCKED":
                raise InterfaceError("INVOCATION_BLOCKED", "This idempotency reference is already BLOCKED; use a new reference after correcting the package", EXIT_BLOCKED)
            install_batch_script(package, key_hash)
        else:
            install_batch_script(package, key_hash)
            intent_file = intent_path(root, key_hash)
            intent = make_intent(package, invocation, key_hash, job_dir, "PREPARING")
            RECORD.save(intent_file, intent)
        prepare_remote(package, job_dir, key_hash, config, ssh_exe, scp_exe)
        intent["status"] = "PREPARED"
        intent["slurm"]["state"] = "PREPARED"
        intent["updated_at_utc"] = utc_now()
        RECORD.save(intent_file, intent)
        return response("PREPARED", package_sha256=package["package_sha256"],
                        prepared_reference=opaque_reference("beilong-prepared", key_hash),
                        job_record_reference=opaque_reference("beilong-record", intent_file.name),
                        input_digests=[{k: x[k] for k in ("artifact_id", "format_id", "role", "sha256", "size_bytes")} for x in package["files"] if x.get("role") != "batch_script"])


def verify_authorization(request: dict[str, Any], package: dict[str, Any]) -> None:
    """Verify Pipeline's persisted USER_SUPPLIED authorization record and exact case binding.

    The record's actor field is explicitly a declared local identity, not a
    cryptographically authenticated person. This verifier checks the existing
    confirmation record, report integrity and exact package/case/resource
    binding; it does not invent a second authorization mechanism.
    """
    auth = request.get("execution_authorization")
    _source_present, authorization_source = resolve_authorization_source(
        request, auth if isinstance(auth, dict) else None
    )
    if not isinstance(auth, dict):
        raise InterfaceError("EXECUTION_AUTHORIZATION_REQUIRED", "submit requires the existing USER_SUPPLIED authorization record", EXIT_BLOCKED)
    engine_name = package.get("engine_name") or str(package.get("calculation_operation", "")).split(".", 1)[0]
    if authorization_source == "backend_existing_user_authorization":
        if engine_name != "cp2k":
            raise InterfaceError(
                "ENGINE_VALIDATION_EVIDENCE_REQUIRED",
                f"{engine_name.upper()} requires the persisted USER_SUPPLIED validation report and matching executable identity; legacy backend authorization is CP2K-only",
                EXIT_BLOCKED,
            )
        ref = auth.get("authorization_ref")
        if not isinstance(ref, str) or not ref.strip():
            raise InterfaceError("AUTHORIZATION_REFERENCE_REQUIRED", "authorization_ref must be a non-empty string", EXIT_BLOCKED)
        authorized_digest = auth.get("package_sha256")
        package_digest = package.get("package_sha256")
        if (
            not isinstance(authorized_digest, str)
            or not SHA_RE.fullmatch(authorized_digest)
            or not isinstance(package_digest, str)
            or not SHA_RE.fullmatch(package_digest)
            or authorized_digest != package_digest
        ):
            raise InterfaceError("AUTHORIZATION_PACKAGE_MISMATCH", "backend_existing_user_authorization must bind the exact lowercase SHA-256 of the current package", EXIT_BLOCKED)
        authorized_operation = auth.get("calculation_operation")
        package_operation = package.get("calculation_operation")
        if (
            not isinstance(authorized_operation, str)
            or authorized_operation != package_operation
            or authorized_operation not in CALCULATION_RUN_TYPES
        ):
            raise InterfaceError("AUTHORIZATION_OPERATION_MISMATCH", "backend_existing_user_authorization must bind a registered calculation operation exactly", EXIT_BLOCKED)
        return

    ref = auth.get("authorization_ref")
    if not isinstance(ref, str) or not ref.strip():
        raise InterfaceError("AUTHORIZATION_REFERENCE_REQUIRED", "authorization_ref must identify the existing USER_SUPPLIED authorization record", EXIT_BLOCKED)
    # The user's authorization is for the source package. A backend-prepared
    # runtime package may be a transformed child, so bind to its parent digest
    # when present and otherwise to the package digest itself.
    expected_package_digest = package.get("parent_package_sha256") or package.get("package_sha256")
    if auth.get("package_sha256") != expected_package_digest:
        raise InterfaceError("AUTHORIZATION_PACKAGE_MISMATCH", "Authorization must bind the exact package digest", EXIT_BLOCKED)
    if auth.get("calculation_operation") != package.get("calculation_operation"):
        raise InterfaceError("AUTHORIZATION_OPERATION_MISMATCH", "Authorization must bind the exact calculation operation", EXIT_BLOCKED)

    receipt = auth.get("receipt")
    required = (
        "source_kind", "package_path", "authorization_path", "validation_report_path",
        "authorization_id", "authorization_digest", "validation_report_digest",
        "package_digest", "runtime_config_sha256", "case_id", "deck_sha256",
        "dependencies", "backend_id", "resource_profile",
    )
    if not isinstance(receipt, dict) or any(not receipt.get(key) for key in required):
        raise InterfaceError("AUTHORIZATION_RECEIPT_UNVERIFIABLE", "The existing Pipeline USER_SUPPLIED receipt context is incomplete; no submission was attempted.", EXIT_BLOCKED)
    if receipt.get("source_kind") != "USER_SUPPLIED" or receipt.get("backend_id") != BACKEND_ID:
        raise InterfaceError("AUTHORIZATION_SCOPE_MISMATCH", "Receipt source or backend does not match this BeiLong invocation", EXIT_BLOCKED)
    if receipt.get("authorization_id") != ref or receipt.get("authorization_digest") != auth.get("authorization_digest"):
        raise InterfaceError("AUTHORIZATION_REFERENCE_MISMATCH", "Receipt identity/digest differs from the submitted authorization reference", EXIT_BLOCKED)
    if (
        receipt.get("package_digest") != auth.get("package_sha256")
        or receipt.get("package_digest") != package.get("parent_package_sha256")
    ):
        raise InterfaceError("AUTHORIZATION_PARENT_PACKAGE_MISMATCH", "Receipt parent package digest differs from the authorized parent package", EXIT_BLOCKED)
    if receipt.get("resource_profile") != package.get("resource_profile_id"):
        raise InterfaceError("AUTHORIZATION_RESOURCE_PROFILE_MISMATCH", "Receipt resource profile differs from the backend-local selected profile", EXIT_BLOCKED)
    if not isinstance(receipt.get("dependencies"), list):
        raise InterfaceError("AUTHORIZATION_DEPENDENCIES_INVALID", "Receipt dependencies must be a list", EXIT_BLOCKED)

    package_root_raw = receipt.get("package_path")
    if not isinstance(package_root_raw, str) or not package_root_raw.strip():
        raise InterfaceError("AUTHORIZATION_PACKAGE_ROOT_INVALID", "Receipt package root is missing", EXIT_BLOCKED)
    package_root_input = Path(package_root_raw).expanduser()
    if package_root_input.is_symlink():
        raise InterfaceError("AUTHORIZATION_PACKAGE_ROOT_INVALID", "Receipt package root must not be a symlink", EXIT_BLOCKED)
    try:
        package_root = package_root_input.resolve(strict=True)
    except OSError as exc:
        raise InterfaceError("AUTHORIZATION_PACKAGE_ROOT_INVALID", "Receipt package root is unavailable", EXIT_BLOCKED) from exc
    if not package_root.is_dir():
        raise InterfaceError("AUTHORIZATION_PACKAGE_ROOT_INVALID", "Receipt package root is not a directory", EXIT_BLOCKED)

    def receipt_file(raw_path: Any, dirname: str, expected_name: str) -> Path:
        if not isinstance(raw_path, str) or not raw_path.strip():
            raise InterfaceError("AUTHORIZATION_RECEIPT_FILE_MISSING", "A required receipt evidence path is missing", EXIT_BLOCKED)
        directory = package_root / dirname
        if directory.is_symlink() or not directory.is_dir():
            raise InterfaceError("AUTHORIZATION_RECEIPT_DIRECTORY_INVALID", "Receipt evidence directory is missing or symlinked", EXIT_BLOCKED)
        supplied = Path(raw_path).expanduser()
        if supplied.is_symlink():
            raise InterfaceError("AUTHORIZATION_RECEIPT_FILE_INVALID", "Receipt evidence files must not be symlinks", EXIT_BLOCKED)
        try:
            resolved = supplied.resolve(strict=True)
            resolved.relative_to(directory.resolve(strict=True))
        except (OSError, ValueError) as exc:
            raise InterfaceError("AUTHORIZATION_RECEIPT_FILE_INVALID", "Receipt evidence file must remain inside its immutable package evidence directory", EXIT_BLOCKED) from exc
        if not resolved.is_file() or resolved.name != expected_name:
            raise InterfaceError("AUTHORIZATION_RECEIPT_FILE_INVALID", "Receipt evidence filename or file type is invalid", EXIT_BLOCKED)
        return resolved

    auth_path = receipt_file(
        receipt.get("authorization_path"), "authorizations", str(ref) + ".json",
    )
    report_digest = str(receipt.get("validation_report_digest") or "")
    if not re.fullmatch(r"[0-9a-f]{64}", report_digest):
        raise InterfaceError("AUTHORIZATION_REPORT_DIGEST_INVALID", "Validation report digest is invalid", EXIT_BLOCKED)
    report_path = receipt_file(
        receipt.get("validation_report_path"), "validation_reports", report_digest + ".json",
    )
    try:
        authorization_record = json.loads(auth_path.read_text(encoding="utf-8"))
        report = json.loads(report_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise InterfaceError("AUTHORIZATION_RECEIPT_UNVERIFIABLE", "Unable to read the existing authorization/report evidence", EXIT_BLOCKED) from exc
    if not isinstance(authorization_record, dict) or not isinstance(report, dict):
        raise InterfaceError("AUTHORIZATION_RECEIPT_UNVERIFIABLE", "Authorization and validation evidence must be JSON objects", EXIT_BLOCKED)

    record_digest = authorization_record.get("authorization_digest")
    record_payload = dict(authorization_record)
    record_payload.pop("authorization_digest", None)
    if (
        record_digest != receipt.get("authorization_digest")
        or record_digest != sha256_bytes(canonical_json(record_payload))
        or authorization_record.get("authorization_id") != ref
        or authorization_record.get("source_kind") != "USER_SUPPLIED"
        or authorization_record.get("confirmed_action") != "AUTHORIZE_EXECUTION_OF_EXACT_USER_SUPPLIED_PACKAGE"
        or authorization_record.get("actor_trust") != "declared_local_interactive_identity_not_cryptographically_verified"
    ):
        raise InterfaceError("AUTHORIZATION_RECORD_INVALID", "Existing USER_SUPPLIED authorization record identity, digest or confirmation action is invalid", EXIT_BLOCKED)

    report_payload = dict(report)
    saved_report_digest = report_payload.pop("report_digest", None)
    if (
        saved_report_digest != report_digest
        or saved_report_digest != sha256_bytes(canonical_json(report_payload))
        or report.get("status") != "READY_FOR_USER_CONFIRMATION"
        or report.get("package_digest") != receipt.get("package_digest")
    ):
        raise InterfaceError("AUTHORIZATION_VALIDATION_REPORT_INVALID", "The persisted validation report is stale, blocked or has an invalid digest", EXIT_BLOCKED)

    binding = authorization_record.get("execution_binding")
    if not isinstance(binding, dict):
        raise InterfaceError("AUTHORIZATION_BINDING_INVALID", "Authorization record has no execution binding", EXIT_BLOCKED)
    execution_target = report.get("execution_target")
    report_structure = report.get("structure")
    binding_resources = binding.get("resources")
    engine_name = package.get("engine_name") or str(package.get("calculation_operation", "")).split(".", 1)[0]
    engine_version_key = "cp2k_version" if engine_name == "cp2k" else f"{engine_name}_version"
    report_version_key = "target_cp2k_version" if engine_name == "cp2k" else f"target_{engine_name}_version"
    if (
        not isinstance(execution_target, dict)
        or not isinstance(report_structure, dict)
        or not isinstance(binding_resources, dict)
        or authorization_record.get("actor") in (None, "")
        or authorization_record.get("confirmed_at") in (None, "")
        or authorization_record.get("scientific_review") != "NOT_ASSESSED"
        or authorization_record.get("model_approval") != "NOT_CREATED"
        or authorization_record.get("binding_digest") != sha256_bytes(canonical_json(binding))
        or binding.get("package_digest") != receipt.get("package_digest")
        or binding.get("validation_report_digest") != report_digest
        or binding.get("runtime_config_sha256") != receipt.get("runtime_config_sha256")
        or binding.get("backend") != BACKEND_ID
        or execution_target.get("backend") != BACKEND_ID
        or binding_resources != execution_target.get("resources")
        or str(binding_resources.get("profile") or "") != str(receipt.get("resource_profile"))
        or binding.get(engine_version_key) != report.get(report_version_key)
        or binding.get("structure_sha256") != report_structure.get("sha256")
        or binding.get("structure_target_id") != report.get("structure_target_id")
    ):
        raise InterfaceError("AUTHORIZATION_BINDING_MISMATCH", "Authorization is not bound to this backend, resource profile, runtime and validation report", EXIT_BLOCKED)

    cases = report.get("cases")
    if not isinstance(cases, list) or not cases:
        raise InterfaceError("AUTHORIZATION_CASES_MISSING", "Validation report contains no confirmed calculation cases", EXIT_BLOCKED)
    expected_cases = []
    for item in cases:
        if not isinstance(item, dict):
            raise InterfaceError("AUTHORIZATION_CASE_INVALID", "Validation report case entry is invalid", EXIT_BLOCKED)
        expected_cases.append({
            "case_id": str(item.get("case_id") or ""),
            "deck_sha256": str(item.get("deck_sha256") or ""),
            "dependency_sha256": sorted(str(dep.get("sha256") or "") for dep in item.get("dependencies", []) if isinstance(dep, dict)),
        })
    if binding.get("cases") != expected_cases:
        raise InterfaceError("AUTHORIZATION_CASE_BINDING_MISMATCH", "Authorization case/dependency binding differs from the validated report", EXIT_BLOCKED)

    case_id = str(receipt.get("case_id"))
    selected = next((item for item in cases if str(item.get("case_id") or "") == case_id), None)
    if not selected or selected.get("deck_sha256") != receipt.get("deck_sha256"):
        raise InterfaceError("AUTHORIZATION_CASE_MISMATCH", "Selected task is not the exact validated case/deck", EXIT_BLOCKED)
    if selected.get("workflow_operation") != package.get("calculation_operation"):
        raise InterfaceError("AUTHORIZATION_OPERATION_MISMATCH", "Selected case operation differs from the backend package operation", EXIT_BLOCKED)
    expected_run_type = CALCULATION_RUN_TYPES.get(str(package.get("calculation_operation")))
    if not expected_run_type or str(selected.get("run_type") or "").upper() != expected_run_type:
        raise InterfaceError("AUTHORIZATION_RUN_TYPE_MISMATCH", "Selected calculation run type is not authorized for this engine operation", EXIT_BLOCKED)

    case_dependencies = selected.get("dependencies") or []
    if not isinstance(case_dependencies, list):
        raise InterfaceError("AUTHORIZATION_DEPENDENCIES_INVALID", "Validated case dependency closure is invalid", EXIT_BLOCKED)
    expected_dependency_pairs = sorted(
        (str(item.get("path") or ""), str(item.get("sha256") or ""))
        for item in case_dependencies if isinstance(item, dict)
    )
    receipt_dependency_pairs = sorted(
        (str(item.get("path") or ""), str(item.get("sha256") or ""))
        for item in receipt.get("dependencies", []) if isinstance(item, dict)
    )
    if receipt_dependency_pairs != expected_dependency_pairs:
        raise InterfaceError("AUTHORIZATION_DEPENDENCIES_MISMATCH", "Receipt dependency closure differs from the confirmed validation report", EXIT_BLOCKED)

    files = package.get("files") or []
    primary_rows = [item for item in files if item.get("role") == "primary_input"]
    if len(primary_rows) != 1 or primary_rows[0].get("sha256") != receipt.get("deck_sha256"):
        raise InterfaceError("AUTHORIZATION_DECK_BYTES_MISMATCH", "Submitted primary input is not the confirmed deck", EXIT_BLOCKED)
    actual_dependencies = []
    for item in files:
        if item.get("role") in {"primary_input", "batch_script"}:
            continue
        local_path = Path(str(item.get("local_path") or ""))
        if local_path.is_symlink() or not local_path.is_file() or sha256_file(local_path) != item.get("sha256"):
            raise InterfaceError("AUTHORIZATION_DEPENDENCY_BYTES_MISMATCH", "Submitted dependency bytes changed after package validation", EXIT_BLOCKED)
        actual_dependencies.append((str(item.get("role") or ""), str(item.get("sha256") or "")))
    if sorted(actual_dependencies) != sorted(receipt_dependency_pairs):
        raise InterfaceError("AUTHORIZATION_DEPENDENCY_BYTES_MISMATCH", "Submitted dependency files do not match the confirmed case closure", EXIT_BLOCKED)
    primary_path = Path(str(primary_rows[0].get("local_path") or ""))
    if primary_path.is_symlink() or not primary_path.is_file() or sha256_file(primary_path) != receipt.get("deck_sha256"):
        raise InterfaceError("AUTHORIZATION_DECK_BYTES_MISMATCH", "Submitted deck bytes changed after package validation", EXIT_BLOCKED)

    executable_path_key = f"{engine_name}_executable_path"
    executable_sha_key = f"{engine_name}_executable_sha256"
    binding_executable_key = f"{engine_name}_executable"
    executable_identities = {
        (str(item.get("linter", {}).get(executable_path_key) or ""),
         str(item.get("linter", {}).get(executable_sha_key) or "").lower())
        for item in cases
    }
    expected_executable = next(iter(executable_identities)) if len(executable_identities) == 1 else None
    if (
        not expected_executable
        or not expected_executable[0]
        or not re.fullmatch(r"[0-9a-f]{64}", expected_executable[1])
        or binding.get(binding_executable_key) != {"path": expected_executable[0], "sha256": expected_executable[1]}
    ):
        raise InterfaceError("AUTHORIZATION_EXECUTABLE_MISMATCH", f"Confirmed {engine_name.upper()} executable identity is incomplete or inconsistent", EXIT_BLOCKED)


def do_submit(request: dict[str, Any], package: dict[str, Any]) -> dict[str, Any]:
    invocation = validate_invocation(request)
    key_hash = invocation_hash(invocation["idempotency_ref"])
    root = Path(package["project_root"])
    folder = ledger_dir(root)
    folder.mkdir(parents=True, exist_ok=True)
    with invocation_lock(folder / f"invocation-{key_hash}.lock"):
        existing_job = find_job_record(root, key_hash)
        if existing_job:
            path, record = existing_job
            validate_same_package(record, package)
            return response_for_record(record, path)
        saved = load_intent(root, key_hash)
        if not saved:
            raise InterfaceError("PACKAGE_NOT_PREPARED", "Call prepare successfully before submit", EXIT_BLOCKED)
        intent_file, intent = saved
        validate_same_package(intent, package)
        if intent.get("status") == "SUBMISSION_UNKNOWN":
            raise InterfaceError("SUBMISSION_UNKNOWN_REQUIRES_RECONCILE", "This invocation may already have been submitted; reconcile it instead of submitting again", EXIT_UNKNOWN)
        if intent.get("status") != "PREPARED":
            raise InterfaceError("PACKAGE_NOT_PREPARED", f"Cannot submit from local state {intent.get('status')}", EXIT_BLOCKED)
        # Verify the existing Skill's digest-bound authorization receipt before
        # any SSH query, local script mutation, or other submit-side operation.
        verify_authorization(request, package)
        config, ssh_exe, _ = ssh_defaults(request)
        install_batch_script(package, key_hash)
        # Verify every staged file again immediately before submission.
        # A changed remote package cannot inherit an earlier approval.
        for item in package["files"]:
            remote = safe_remote_join(intent["remote"]["directory"], item["remote_path"])
            staged_digest = remote_sha(remote, config, ssh_exe, intent["remote"]["directory"])
            if staged_digest != item["sha256"]:
                raise InterfaceError("STAGED_PACKAGE_CHANGED", f"Staged file changed after prepare: {item['remote_path']}", EXIT_BLOCKED,
                                     {"expected": item["sha256"], "actual": staged_digest})
        # Refresh the selected partition's live state/time limit after the
        # authorization verifier has returned a verifiable receipt.
        remote_preflight(package, config, ssh_exe)
        # The verified receipt is already bound to this immutable package.
        # Recheck bytes and live policy immediately before the submission boundary.
        for item in package["files"]:
            remote = safe_remote_join(intent["remote"]["directory"], item["remote_path"])
            staged_digest = remote_sha(remote, config, ssh_exe, intent["remote"]["directory"])
            if staged_digest != item["sha256"]:
                raise InterfaceError("STAGED_PACKAGE_CHANGED", "Staged package changed during the authorization step", EXIT_BLOCKED)
        remote_preflight(package, config, ssh_exe)
        auth_ref = request["execution_authorization"]["authorization_ref"].strip()
        intent["interface"]["authorization_ref_sha256"] = sha256_bytes(auth_ref.encode("utf-8"))
        intent["interface"]["authorized_package_sha256"] = package["package_sha256"]
        intent["interface"]["authorized_calculation_operation"] = package["calculation_operation"]
        # Write SUBMISSION_UNKNOWN before crossing the network boundary. A crash
        # or lost response after this point can only be reconciled, never retried.
        intent["status"] = "SUBMISSION_UNKNOWN"
        intent["slurm"]["state"] = "SUBMISSION_UNKNOWN"
        intent["interface"]["submission_attempted_at_utc"] = utc_now()
        intent["updated_at_utc"] = utc_now()
        RECORD.save(intent_file, intent)
        remote_dir = intent["remote"]["directory"]
        script_path = safe_remote_join(remote_dir, package["batch_script"])
        token = intent["interface"]["job_comment_token"]
        rsrc = package["resource_profile"]
        # The job comment is an opaque digest-derived correlation token, not
        # scientific metadata; the Slurm job name remains exactly 'wcl'.
        command = (
            "set +e; umask 077; "
            f"sbatch --parsable --comment={shlex.quote(token)} --chdir={shlex.quote(remote_dir)} {shlex.quote(script_path)}; "
            "rc=$?; printf '\\n__BEILONG_SBATCH_RC=%s\\n' \"$rc\"; exit 0"
        )
        try:
            result = remote_command(config, ssh_exe, command, timeout=60)
        except InterfaceError as exc:
            # The remote command may have reached sbatch. Keep unknown state.
            intent.setdefault("diagnostics", []).append({"code": "SUBMISSION_UNKNOWN", "message": str(exc), "at_utc": utc_now()})
            RECORD.save(intent_file, intent)
            raise InterfaceError("SUBMISSION_UNKNOWN", "SSH timed out or failed after submission may have started; do not retry sbatch. Call reconcile", EXIT_UNKNOWN) from exc
        if result.returncode != 0:
            intent.setdefault("diagnostics", []).append({"code": "SUBMISSION_UNKNOWN", "message": (result.stderr or "SSH transport failed")[:1000], "at_utc": utc_now()})
            RECORD.save(intent_file, intent)
            raise InterfaceError("SUBMISSION_UNKNOWN", "SSH transport failed after submission may have started; call reconcile", EXIT_UNKNOWN)
        sentinel = re.search(r"(?:^|\n)__BEILONG_SBATCH_RC=([0-9]+)\s*$", result.stdout)
        if not sentinel:
            intent.setdefault("diagnostics", []).append({"code": "SUBMISSION_UNKNOWN", "message": "No sbatch return sentinel was received", "at_utc": utc_now()})
            RECORD.save(intent_file, intent)
            raise InterfaceError("SUBMISSION_UNKNOWN", "No definitive sbatch result was received; call reconcile", EXIT_UNKNOWN)
        rc = int(sentinel.group(1))
        output = result.stdout[:sentinel.start()].strip()
        if rc != 0:
            intent["status"] = "BLOCKED"
            intent["slurm"]["state"] = "BLOCKED"
            intent.setdefault("diagnostics", []).append({"code": "SBATCH_REJECTED", "message": (result.stderr or output or f"sbatch exit {rc}")[:1500], "at_utc": utc_now()})
            RECORD.save(intent_file, intent)
            raise InterfaceError("SBATCH_REJECTED", "Slurm rejected the submission; no Job ID was returned. The invocation is BLOCKED", EXIT_BLOCKED,
                                 {"scheduler_message": (result.stderr or output or f"sbatch exit {rc}")[:1200]})
        match = SLURM_JOB_RE.fullmatch(output.splitlines()[-1].strip() if output else "")
        if not match:
            intent.setdefault("diagnostics", []).append({"code": "SUBMISSION_UNKNOWN", "message": f"Unexpected sbatch response: {output[:500]}", "at_utc": utc_now()})
            RECORD.save(intent_file, intent)
            raise InterfaceError("SUBMISSION_UNKNOWN", "sbatch returned success without a parseable Job ID; reconcile before any retry", EXIT_UNKNOWN)
        job_id = match.group(1)
        try:
            path, record = build_record_from_intent(intent, job_id)
        except Exception as exc:
            # sbatch has already returned a Job ID. If the local record cannot
            # be committed, retain the prewritten intent and recover by its
            # exact comment; do not describe this as an ordinary failure or retry.
            intent.setdefault("diagnostics", []).append({
                "code": "JOB_RECORD_PERSISTENCE_UNKNOWN",
                "message": "Slurm returned a Job ID, but the local BeiLong job record could not be confirmed.",
                "at_utc": utc_now(),
            })
            intent["interface"]["observed_job_id_hint"] = job_id
            RECORD.save(intent_file, intent)
            raise InterfaceError("SUBMISSION_UNKNOWN", "Slurm returned a Job ID but the existing BeiLong job record was not confirmed; reconcile the exact invocation before any further action", EXIT_UNKNOWN) from exc
        try:
            intent_file.unlink()
        except OSError:
            # The numeric BeiLong job record is authoritative; a leftover intent
            # is harmless and will be reconciled to this same Job ID.
            pass
        return response_for_record(record, path)


def run_existing_sync(record: dict[str, Any], root: Path, job_id: str, request: dict[str, Any]) -> tuple[Path, dict[str, Any]]:
    config, ssh_exe, _ = ssh_defaults(request)
    path = RECORD.target_path(root, job_id)
    args = type("SyncArgs", (), {"project_root": str(root), "job_id": job_id, "connection_alias": DEFAULT_ALIAS,
                                   "ssh_config": config, "ssh_executable": ssh_exe})()
    with open(os.devnull, "w", encoding="utf-8") as devnull, contextlib.redirect_stdout(devnull):
        RECORD.sync_record(args)
    updated = RECORD.load(path)
    if updated.get("slurm", {}).get("state") == "COMPLETED" and updated.get("slurm", {}).get("exit_code") in {"0:0", "0"}:
        app = (record.get("interface") or {}).get("application_check") or (updated.get("interface") or {}).get("application_check")
        if app:
            check_application_success(updated, app, config, ssh_exe)
    return path, RECORD.load(path)


def check_application_success(record: dict[str, Any], app: dict[str, Any], config: str, ssh_exe: str) -> None:
    job_dir = record["remote"]["directory"]
    stdout_path = safe_remote_join(job_dir, app["stdout"])
    expected = [safe_remote_join(job_dir, x) for x in app.get("expected_outputs", [])]
    rootq = shlex.quote(job_dir)
    def checked_file(path: str, require_nonempty: bool) -> str:
        q = shlex.quote(path)
        size_check = f"test -s {q}" if require_nonempty else f"test -f {q}"
        return (
            f"p=$(realpath -e {q}) && root=$(realpath -e {rootq}) && "
            "case \"$p\" in \"$root\"/*) ;; *) exit 45;; esac && "
            f"{size_check}"
        )
    cmd_parts = [checked_file(stdout_path, False), f"grep -Fq -- {shlex.quote(app['success_marker'])} {shlex.quote(stdout_path)}"]
    cmd_parts.extend(checked_file(p, True) for p in expected)
    cmd = "set +e; " + " && ".join(cmd_parts) + "; rc=$?; printf '__BEILONG_APP_RC=%s\\n' \"$rc\"; exit 0"
    result = remote_command(config, ssh_exe, cmd)
    if result.returncode != 0:
        return
    match = re.search(r"__BEILONG_APP_RC=([0-9]+)", result.stdout)
    if not match:
        return
    ok = int(match.group(1)) == 0
    args = type("UpdateArgs", (), {
        "project_root": record["project_root"], "job_id": record["job_id"], "state": None,
        "node": None, "elapsed": None, "max_rss": None, "max_rss_scope": None,
        "memory_peak_job_gib": None, "memory_peak_source": "", "exit_code": None,
        "application_ok": "yes" if ok else "no", "marker": app["success_marker"] if ok else None,
        "stdout": app["stdout"], "stderr": None, "diagnosis": None, "result": [],
    })()
    with open(os.devnull, "w", encoding="utf-8") as devnull, contextlib.redirect_stdout(devnull):
        RECORD.update(args)


def lookup_invocation(request: dict[str, Any], package: dict[str, Any] | None = None) -> tuple[Path, dict[str, Any], Path]:
    invocation = validate_invocation(request)
    key_hash = invocation_hash(invocation["idempotency_ref"])
    project_raw = (request.get("package") or {}).get("project_root") or (request.get("project_root"))
    if not project_raw:
        raise InterfaceError("PROJECT_ROOT_REQUIRED", "package.project_root or project_root is required for this operation", EXIT_INVALID)
    root = Path(project_raw).expanduser().resolve(strict=True)
    job = find_job_record(root, key_hash)
    operation = request.get("operation")
    expected_ref = request.get("backend_job_reference") or request.get("prepared_reference")
    if operation in {"status", "reconcile", "collect"} and not expected_ref:
        raise InterfaceError("BACKEND_JOB_REFERENCE_REQUIRED", "This operation requires the opaque backend_job_reference or prepared_reference returned by BeiLong", EXIT_INVALID)
    allowed_prefixes = ("beilong-job:", "beilong-prepared:", "beilong-record:")
    if expected_ref is not None and (
        not isinstance(expected_ref, str) or not expected_ref.startswith(allowed_prefixes)
        or len(expected_ref.split(":", 1)[1]) == 0
    ):
        raise InterfaceError("INVALID_BACKEND_JOB_REFERENCE", "backend_job_reference must be an opaque BeiLong job, prepared, or record reference", EXIT_INVALID)
    if job:
        path, record = job
        if package:
            validate_same_package(record, package)
        interface = record.get("interface") or {}
        valid_refs = {
            f"beilong-job:{record.get('job_id')}",
            opaque_reference("beilong-prepared", interface.get("idempotency_sha256", "")),
        }
        if path:
            valid_refs.add(opaque_reference("beilong-record", path.name))
        if expected_ref and expected_ref not in valid_refs:
            raise InterfaceError("BACKEND_JOB_REFERENCE_MISMATCH", "backend_job_reference does not match the existing idempotency record", EXIT_BLOCKED)
        if operation == "collect" and expected_ref != f"beilong-job:{record.get('job_id')}":
            raise InterfaceError("JOB_REFERENCE_REQUIRED_FOR_COLLECT", "collect requires the submitted beilong-job reference, not a preparation reference", EXIT_BLOCKED)
        return path, record, root
    saved = load_intent(root, key_hash)
    if saved:
        path, record = saved
        if package:
            validate_same_package(record, package)
        interface = record.get("interface") or {}
        valid_refs = {
            opaque_reference("beilong-prepared", interface.get("idempotency_sha256", "")),
            opaque_reference("beilong-record", path.name),
        }
        if expected_ref and expected_ref not in valid_refs:
            raise InterfaceError("BACKEND_JOB_REFERENCE_MISMATCH", "backend_job_reference does not match the prepared/unknown invocation record", EXIT_BLOCKED)
        if operation == "collect":
            raise InterfaceError("JOB_NOT_SUBMITTED", "collect requires an existing submitted BeiLong job", EXIT_BLOCKED)
        return path, record, root
    raise InterfaceError("INVOCATION_NOT_FOUND", "No BeiLong job record or prepared invocation exists for this idempotency reference", EXIT_BLOCKED)


def do_status(request: dict[str, Any], package: dict[str, Any] | None = None) -> dict[str, Any]:
    path, record, root = lookup_invocation(request, package)
    if not record.get("job_id"):
        return response_for_record(record, path)
    job_id = str(record["job_id"])
    path, updated = run_existing_sync(record, root, job_id, request)
    return response_for_record(updated, path)


def reconcile_remote(intent: dict[str, Any], config: str, ssh_exe: str) -> list[str]:
    token = intent["interface"]["job_comment_token"]
    submitted = intent["interface"].get("submission_attempted_at_utc") or intent["created_at_utc"]
    # squeue catches live jobs; sacct catches completed jobs. Match exact opaque
    # comment only. WorkDir is deliberately not used as a loose fallback.
    q = remote_command(config, ssh_exe,
                       f"squeue -h -u {shlex.quote(REMOTE_USER)} -o '%i|%k'", timeout=35)
    qtext = require_remote_success(q, "Read-only Slurm queue reconciliation")
    hits = []
    for line in qtext.splitlines():
        fields = line.split("|", 1)
        if len(fields) == 2 and fields[1] == token and JOB_ID_RE.fullmatch(fields[0]):
            hits.append(fields[0])
    since = submitted[:10]
    s = remote_command(config, ssh_exe,
                       f"sacct -X -n -P -u {shlex.quote(REMOTE_USER)} -S {shlex.quote(since)} --format=JobIDRaw,Comment", timeout=45)
    stext = require_remote_success(s, "Read-only Slurm accounting reconciliation")
    for line in stext.splitlines():
        fields = line.rstrip("|").split("|")
        if len(fields) >= 2 and fields[1] == token and JOB_ID_RE.fullmatch(fields[0]):
            hits.append(fields[0])
    return sorted(set(hits))


def do_reconcile(request: dict[str, Any], package: dict[str, Any] | None = None) -> dict[str, Any]:
    path, record, root = lookup_invocation(request, package)
    if record.get("job_id"):
        return do_status(request, package)
    if record.get("status") != "SUBMISSION_UNKNOWN":
        return response_for_record(record, path)
    config, ssh_exe, _ = ssh_defaults(request)
    with invocation_lock(ledger_dir(root) / f"{path.stem}.lock"):
        # Reload after lock to avoid racing another reconciler.
        record = RECORD.load(path)
        if record.get("job_id"):
            return do_status(request, package)
        matches = reconcile_remote(record, config, ssh_exe)
        if len(matches) == 0:
            return response("SUBMISSION_UNKNOWN", code="SUBMISSION_NOT_YET_RECONCILED",
                            message="No exact comment match is visible in squeue/sacct yet. The intent remains unknown; do not resubmit.",
                            package_sha256=(record.get("interface") or {}).get("package_sha256"),
                            job_record_reference=opaque_reference("beilong-record", path.name),
                            diagnostics=record.get("diagnostics", []))
        if len(matches) > 1:
            record.setdefault("diagnostics", []).append({"code": "MULTIPLE_RECONCILIATION_MATCHES", "matches": matches, "at_utc": utc_now()})
            RECORD.save(path, record)
            raise InterfaceError("MULTIPLE_RECONCILIATION_MATCHES", "More than one Slurm job matched the exact invocation token; manual review required; no resubmission performed", EXIT_BLOCKED, {"job_ids": matches})
        job_path, job_record = build_record_from_intent(record, matches[0])
        try:
            path.unlink()
        except OSError:
            pass
        return response_for_record(job_record, job_path)


def remote_output_digest(
    job_dir: str,
    relative: str,
    config: str,
    ssh_exe: str,
    *,
    fallback_relative: str | None = None,
) -> tuple[str, str]:
    """Hash a selected output, preferring its configured path then a safe deck-parent fallback.

    The remote shell resolves the job directory once, chooses only validated
    relative candidates, rejects symlink/non-canonical components with an exact
    realpath comparison, and proves the final regular file remains below job_dir.
    """
    candidates = [validate_relpath(relative, "selected_outputs[].backend_remote_path")]
    if fallback_relative:
        fallback = validate_relpath(
            fallback_relative, "selected_outputs[].fallback_backend_remote_path"
        )
        if fallback not in candidates:
            candidates.append(fallback)

    rootq = shlex.quote(job_dir)
    branches = []
    for index, candidate in enumerate(candidates):
        relative_q = shlex.quote(candidate)
        keyword = "if" if index == 0 else "elif"
        branches.append(
            f"{keyword} test -e \"$root\"/{relative_q} || "
            f"test -L \"$root\"/{relative_q}; then "
            f"candidate=\"$root\"/{relative_q}; selected={relative_q};"
        )
    cmd = (
        "set -eu; "
        f"root=$(realpath -e {rootq}); "
        "candidate=''; selected=''; "
        + " ".join(branches)
        + " else echo 'selected output is missing' >&2; exit 44; fi; "
        "resolved=$(realpath -e \"$candidate\"); "
        "test \"$resolved\" = \"$candidate\" || { echo 'selected output traverses a symlink or non-canonical path' >&2; exit 45; }; "
        "case \"$resolved\" in \"$root/\"*) ;; *) echo 'path escapes job directory' >&2; exit 45;; esac; "
        "test -f \"$resolved\"; "
        "line=$(sha256sum -- \"$resolved\"); digest=${line%% *}; "
        "printf '%s\\t%s\\n' \"$digest\" \"$selected\""
    )
    result = remote_command(config, ssh_exe, cmd)
    raw = require_remote_success(result, f"Verify selected remote output {relative}")
    match = re.fullmatch(r"([0-9a-fA-F]{64})\t([^\r\n]+)", raw.strip())
    if not match:
        raise InterfaceError("REMOTE_CHECKSUM_INVALID", f"Unable to parse selected output checksum/path: {relative}", EXIT_REMOTE)
    selected_relative = validate_relpath(match.group(2), "remote_selected_output_path")
    if selected_relative not in candidates:
        raise InterfaceError("REMOTE_CHECKSUM_INVALID", "Remote output verification returned an unrequested path", EXIT_REMOTE)
    return match.group(1).lower(), selected_relative


def remote_standard_log_digest(job_id: str, suffix: str, config: str, ssh_exe: str) -> str:
    """Hash one backend-owned Slurm log after proving it stays in the allowed log root."""
    remote = f"{REMOTE_LOGS}/wcl-{job_id}.{suffix}"
    q = shlex.quote(remote)
    rootq = shlex.quote(REMOTE_LOGS)
    cmd = (
        "set -eu; "
        f"root=$(realpath -e {rootq}); "
        f"p=$(realpath -e {q}); "
        f"test \"$root\" = {rootq}; "
        "case \"$p\" in \"$root/\"*) ;; *) echo 'log path escapes allowed log directory' >&2; exit 45;; esac; "
        "test -f \"$p\"; sha256sum -- \"$p\""
    )
    result = remote_command(config, ssh_exe, cmd)
    raw = require_remote_success(result, f"Verify standard Slurm log {remote}")
    match = re.match(r"^([0-9a-fA-F]{64})\s+", raw)
    if not match:
        raise InterfaceError("REMOTE_CHECKSUM_INVALID", f"Unable to parse standard log checksum: {remote}", EXIT_REMOTE)
    return match.group(1).lower()


def do_collect(request: dict[str, Any]) -> dict[str, Any]:
    path, record, root = lookup_invocation(request)
    if not record.get("job_id"):
        raise InterfaceError("JOB_NOT_SUBMITTED", "Cannot collect outputs before a Slurm Job ID is recorded", EXIT_BLOCKED)
    if record.get("status") != "PASS":
        raise InterfaceError("APPLICATION_NOT_VERIFIED", "Result collection requires scheduler completion and a verified application-success record", EXIT_BLOCKED)
    interface = record.get("interface") or {}
    selected = interface.get("selected_outputs") or []
    if not selected:
        raise InterfaceError("NO_SELECTED_OUTPUTS", "No selected_outputs were bound into the immutable package", EXIT_BLOCKED)
    config, ssh_exe, scp_exe = ssh_defaults(request)
    job_dir = record["remote"]["directory"]
    primary_local = Path(record["primary_input"]["path"])
    destination = primary_local.parent
    if not destination.is_dir():
        raise InterfaceError("LOCAL_RESULT_DESTINATION_MISSING", "Primary input directory is not available for result collection", EXIT_BLOCKED)
    collected = []
    for item in selected:
        standard = STANDARD_LOG_OUTPUTS.get(str(item.get("artifact_id") or ""))
        if standard:
            _format_id, _role, _relative, suffix = standard
            digest = remote_standard_log_digest(record["job_id"], suffix, config, ssh_exe)
            name = f"slurm-{record['job_id']}.{suffix}"
            rel = None
        else:
            rel = validate_relpath(item["remote_path"], "selected_outputs[].backend_remote_path")
            primary_input = next(
                (
                    row for row in (interface.get("files") or [])
                    if isinstance(row, dict) and row.get("role") == "primary_input"
                ),
                None,
            )
            fallback_rel = None
            if primary_input is not None:
                primary_remote = validate_relpath(
                    str(primary_input.get("remote_path") or ""),
                    "interface.files[].primary_input.remote_path",
                )
                deck_parent = PurePosixPath(primary_remote).parent.as_posix()
                if deck_parent != ".":
                    fallback_rel = validate_relpath(
                        (PurePosixPath(deck_parent) / rel).as_posix(),
                        "selected_outputs[].fallback_backend_remote_path",
                    )
            digest, rel = remote_output_digest(
                job_dir, rel, config, ssh_exe, fallback_relative=fallback_rel,
            )
            name = PurePosixPath(rel).name
        target = destination / name
        already_present = False
        if target.exists() or target.is_symlink():
            if not target.is_symlink() and target.is_file() and sha256_file(target) == digest:
                already_present = True
            else:
                base = target
                index = 0
                while True:
                    suffix = f".{record['job_id']}" + (f".{index}" if index else "")
                    target = base.with_name(base.name + suffix)
                    if not target.exists() and not target.is_symlink():
                        break
                    if not target.is_symlink() and target.is_file() and sha256_file(target) == digest:
                        already_present = True
                        break
                    index += 1
        if not already_present:
            remote = (f"{REMOTE_LOGS}/wcl-{record['job_id']}.{standard[3]}" if standard
                      else safe_remote_join(job_dir, rel))
            fd, temporary_name = tempfile.mkstemp(prefix=f".{target.name}.download-", dir=str(destination))
            os.close(fd)
            temporary = Path(temporary_name)
            try:
                argv = [scp_exe, "-F", config, "-o", "BatchMode=yes", f"{DEFAULT_ALIAS}:{shlex.quote(remote)}", str(temporary)]
                try:
                    result = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180, check=False)
                except (OSError, subprocess.TimeoutExpired) as exc:
                    raise InterfaceError("SCP_RETRIEVAL_FAILED", f"Unable to retrieve selected output {item['artifact_id']}: {exc}", EXIT_REMOTE) from exc
                if result.returncode != 0:
                    detail = (result.stderr or result.stdout or "no diagnostic").strip()
                    raise InterfaceError("SCP_RETRIEVAL_FAILED", f"SCP download failed for selected output {item['artifact_id']}: {detail[:1200]}", EXIT_REMOTE)
                staged_digest = sha256_file(temporary)
                if staged_digest != digest:
                    raise InterfaceError("RETRIEVED_DIGEST_MISMATCH", f"Downloaded output digest mismatch for artifact {item['artifact_id']}", EXIT_BLOCKED,
                                         {"expected": digest, "actual": staged_digest})
                try:
                    os.link(temporary, target)
                except FileExistsError as exc:
                    raise InterfaceError("LOCAL_OUTPUT_COLLISION", "A local file appeared at the result destination during retrieval; no existing file was overwritten", EXIT_BLOCKED) from exc
            finally:
                try:
                    temporary.unlink()
                except OSError:
                    pass
        if target.is_symlink() or not target.is_file():
            raise InterfaceError("LOCAL_OUTPUT_INVALID", "Selected result destination is not a regular local file", EXIT_BLOCKED)
        actual = sha256_file(target)
        if actual != digest:
            raise InterfaceError("RETRIEVED_DIGEST_MISMATCH", f"Downloaded output digest mismatch for artifact {item['artifact_id']}", EXIT_BLOCKED,
                                 {"expected": digest, "actual": actual})
        collected.append({
            "artifact_id": item["artifact_id"], "format_id": item["format_id"], "role": item["role"],
            "sha256": digest, "size_bytes": target.stat().st_size,
            "uri": opaque_reference("beilong-output", f"{record['job_id']}|{item['artifact_id']}|{digest}"),
            "local_relative_path": target.relative_to(destination).as_posix(),
            "local_path": str(target),
        })
    # Persist digest metadata using the existing BeiLong record API, then keep
    # only opaque Artifact references in the public response.
    update_args = type("UpdateArgs", (), {
        "project_root": str(root), "job_id": str(record["job_id"]), "state": None,
        "node": None, "elapsed": None, "max_rss": None, "max_rss_scope": None,
        "memory_peak_job_gib": None, "memory_peak_source": "", "exit_code": None,
        "application_ok": None, "marker": None, "stdout": None, "stderr": None,
        "diagnosis": None, "result": [x["local_path"] for x in collected],
    })()
    with open(os.devnull, "w", encoding="utf-8") as devnull, contextlib.redirect_stdout(devnull):
        RECORD.update(update_args)
    latest = RECORD.load(path)
    latest.setdefault("interface", {})["collected_outputs"] = [
        {k: x[k] for k in ("artifact_id", "format_id", "role", "sha256", "size_bytes", "uri", "local_relative_path", "local_path")} for x in collected
    ]
    RECORD.save(path, latest)
    return response_for_record(latest, path)


def execute(shared_request: dict[str, Any]) -> dict[str, Any]:
    operation = shared_request["operation"]
    invocation_id = shared_request.get("invocation_id")
    internal = normalize_shared_request(shared_request)
    if operation == "capabilities":
        return operation_capabilities()
    package = None
    if operation == "preflight":
        if internal.get("package"):
            package = validate_package(internal)
            result = do_preflight(internal, package)
        else:
            result = do_preflight_environment(internal)
    elif operation == "validate_input":
        package = validate_package(internal)
        result = do_validate_input(internal, package)
    elif operation in {"prepare", "submit"}:
        package = validate_package(internal)
        if operation == "prepare":
            result = do_prepare(internal, package)
        else:
            result = do_submit(internal, package)
    elif operation == "status":
        if internal.get("package"):
            package = validate_package(internal)
        result = do_status(internal, package)
    elif operation == "reconcile":
        if internal.get("package"):
            package = validate_package(internal)
        result = do_reconcile(internal, package)
    elif operation == "collect":
        result = do_collect(internal)
    else:
        raise InterfaceError("UNSUPPORTED_OPERATION", f"Unsupported operation: {operation}", EXIT_INVALID)
    result["operation"] = operation
    result["invocation_id"] = invocation_id
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("capabilities", "preflight", "prepare", "validate_input", "submit", "status", "reconcile", "collect"))
    parser.add_argument("--request", required=False, help="Path to one versioned JSON request file, or '-' for stdin")
    args = parser.parse_args(argv)
    req = None
    try:
        if args.operation == "capabilities" and not args.request:
            emit(operation_capabilities())
            return EXIT_OK
        if not args.request:
            raise InterfaceError("REQUEST_REQUIRED", "--request is required for this operation", EXIT_INVALID)
        req = load_request(args.request)
        if req.get("operation") != args.operation:
            raise InterfaceError("OPERATION_MISMATCH", "CLI operation must match request.operation", EXIT_INVALID)
        result = execute(req)
        emit(result)
        state = str(result.get("state") or "").upper()
        if state == "SUBMISSION_UNKNOWN":
            return EXIT_UNKNOWN
        if state in {"BLOCKED", "UNAVAILABLE"}:
            return EXIT_BLOCKED
        if state == "FAILED":
            return EXIT_REMOTE
        return EXIT_OK
    except InterfaceError as exc:
        stderr(f"{exc.code}: {redact_message(str(exc))}")
        payload = response(
            "SUBMISSION_UNKNOWN" if exc.exit_code == EXIT_UNKNOWN else ("BLOCKED" if exc.exit_code in {EXIT_BLOCKED, EXIT_INVALID} else "FAILED"),
            operation=args.operation, invocation_id=(req.get("invocation_id") if isinstance(req, dict) else None),
            code=exc.code, message=str(exc), diagnostics=exc.details,
        )
        emit(payload)
        return exc.exit_code
    except (OSError, ValueError, RuntimeError, KeyError, TypeError) as exc:
        stderr(f"INTERNAL_ERROR: {redact_message(str(exc))}")
        emit(response("FAILED", operation=args.operation, invocation_id=(req.get("invocation_id") if isinstance(req, dict) else None),
                      code="INTERNAL_ERROR", message=str(exc)))
        return EXIT_FAILED


if __name__ == "__main__":
    raise SystemExit(main())
