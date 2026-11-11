#!/usr/bin/env python3
"""Maintain local BSCC-A Slurm run records; hash only explicitly named files."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

SKILL_REL = Path(".agents") / "skills" / "bscc-a-hpc-workflow"
JOB_RE = re.compile(r"^[0-9]+(?:_[0-9]+)?$")
STATES = {
    "PENDING", "RUNNING", "COMPLETED", "FAILED", "TIMEOUT",
    "OUT_OF_MEMORY", "CANCELLED", "NODE_FAIL", "PREEMPTED",
    "BOOT_FAIL", "DEADLINE", "SUSPENDED", "UNKNOWN",
}


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def default_ssh_config() -> Path:
    home = Path(os.environ.get("USERPROFILE") or Path.home())
    return home / ".ssh" / "config_bscc_a"


def default_ssh_executable() -> str:
    explicit = os.environ.get("BSCC_A_SSH_EXE")
    if explicit:
        return explicit
    windir = os.environ.get("WINDIR")
    if windir:
        return str(Path(windir) / "System32" / "OpenSSH" / "ssh.exe")
    return "ssh"


def file_info(raw: str, root: Path) -> dict:
    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = root / path
    path = path.resolve(strict=True)
    if not path.is_file():
        raise ValueError(f"Not a regular file: {raw}")
    try:
        relative = str(path.relative_to(root.resolve()))
    except ValueError:
        relative = None
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return {
        "path": str(path),
        "project_relative_path": relative,
        "size_bytes": path.stat().st_size,
        "sha256": digest.hexdigest(),
    }


def target_path(root: Path, job_id: str) -> Path:
    if not JOB_RE.fullmatch(job_id):
        raise ValueError(f"Invalid Slurm Job ID: {job_id}")
    safe_id = job_id.replace("_", "-")
    return root / SKILL_REL / ".hpc" / "job-records" / f"{safe_id}.json"


def save(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(data, stream, indent=2, ensure_ascii=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except Exception:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def load(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema_version") != 1:
        raise ValueError(f"Unsupported job record schema: {path}")
    return data


def refresh_status(record: dict) -> None:
    slurm = record["slurm"]
    state = str(slurm.get("state", "UNKNOWN")).split()[0].split("+")[0].upper()
    code = str(slurm.get("exit_code") or "")
    app_ok = record["application"].get("normal_termination")
    if state == "COMPLETED" and code in {"0:0", "0"} and app_ok is True:
        record["status"] = "PASS"
    elif state in {
        "FAILED", "TIMEOUT", "OUT_OF_MEMORY", "CANCELLED",
        "NODE_FAIL", "PREEMPTED", "BOOT_FAIL", "DEADLINE",
    }:
        record["status"] = "FAIL"
    elif state == "COMPLETED" and code in {"0:0", "0"}:
        record["status"] = "AWAITING_APPLICATION_CHECK"
    elif state in {"PENDING", "RUNNING", "SUSPENDED"}:
        record["status"] = state
    else:
        record["status"] = "UNKNOWN"


def create(args) -> int:
    root = Path(args.project_root).expanduser().resolve(strict=True)
    if min(args.nodes, args.ntasks, args.cpus_per_task) < 1:
        raise ValueError("nodes, ntasks, and cpus-per-task must be positive")
    primary = file_info(args.primary_input, root)
    script = file_info(args.script, root)
    inputs = [primary]
    seen = {primary["path"]}
    for raw in args.input:
        item = file_info(raw, root)
        if item["path"] not in seen:
            inputs.append(item)
            seen.add(item["path"])
    path = target_path(root, args.job_id)
    if path.exists():
        raise FileExistsError(f"Refusing to overwrite existing record: {path}")
    record = {
        "schema_version": 1,
        "job_id": args.job_id,
        "created_at_utc": now(),
        "updated_at_utc": now(),
        "status": "SUBMITTED",
        "purpose": args.purpose,
        "software": args.software,
        "module": args.module,
        "workload_class": args.workload_class or None,
        "project_root": str(root),
        "primary_input": primary,
        "inputs": inputs,
        "job_script": script,
        "remote": {"connection_alias": args.connection_alias, "directory": args.remote_dir},
        "slurm": {
            "account": args.account or None,
            "partition": args.partition or None,
            "qos": args.qos or None,
            "nodes": args.nodes,
            "ntasks": args.ntasks,
            "cpus_per_task": args.cpus_per_task,
            "memory_requested": args.mem or None,
            "time_limit": args.time or None,
            "gres": args.gres or None,
            "state": "SUBMITTED",
            "node_list": None,
            "elapsed": None,
            "max_rss": None,
            "max_rss_scope": None,
            "memory_peak_job_gib": None,
            "memory_peak_source": None,
            "exit_code": None,
        },
        "application": {
            "normal_termination": None,
            "success_marker": args.success_marker or None,
            "observed_marker": None,
            "stdout": None,
            "stderr": None,
            "diagnosis": None,
        },
        "results": [],
        "notes": [],
    }
    save(path, record)
    print(path)
    return 0


def update(args) -> int:
    root = Path(args.project_root).expanduser().resolve(strict=True)
    path = target_path(root, args.job_id)
    record = load(path)
    slurm = record["slurm"]
    app = record["application"]
    if args.state:
        state = args.state.upper().split()[0].split("+")[0]
        if state not in STATES and state != "SUBMITTED":
            raise ValueError(f"Unsupported Slurm state: {args.state}")
        slurm["state"] = state
    for arg, key in (
        ("node", "node_list"), ("elapsed", "elapsed"),
        ("max_rss", "max_rss"), ("max_rss_scope", "max_rss_scope"),
        ("exit_code", "exit_code"),
    ):
        value = getattr(args, arg)
        if value is not None:
            slurm[key] = value
    if args.memory_peak_job_gib is not None:
        if args.memory_peak_job_gib <= 0:
            raise ValueError("--memory-peak-job-gib must be positive")
        if not args.memory_peak_source:
            raise ValueError("provide --memory-peak-source")
        slurm["memory_peak_job_gib"] = args.memory_peak_job_gib
        slurm["memory_peak_source"] = args.memory_peak_source
    if args.application_ok is not None:
        app["normal_termination"] = {
            "yes": True, "no": False, "unknown": None
        }[args.application_ok]
    for arg, key in (
        ("marker", "observed_marker"), ("stdout", "stdout"),
        ("stderr", "stderr"), ("diagnosis", "diagnosis"),
    ):
        value = getattr(args, arg)
        if value:
            app[key] = value
    existing = {
        item.get("path") if isinstance(item, dict) else str(item)
        for item in record["results"]
    }
    for raw in args.result:
        item = file_info(raw, root)
        if item["path"] not in existing:
            record["results"].append(item)
            existing.add(item["path"])
    record["updated_at_utc"] = now()
    refresh_status(record)
    save(path, record)
    print(f"{path}\nstatus={record['status']}")
    return 0


def parse_parsable_rows(raw: str, expected_fields: int) -> list[list[str]]:
    rows = []
    for line in raw.splitlines():
        if not line.strip():
            continue
        fields = line.rstrip("\r\n").split("|")
        if len(fields) == expected_fields + 1 and fields[-1] == "":
            fields.pop()
        if len(fields) >= expected_fields:
            rows.append(fields[:expected_fields])
    return rows


def memory_sort_key(value: str) -> float:
    match = re.fullmatch(r"\s*([0-9]+(?:\.[0-9]+)?)\s*([KMGTP]?)\s*", str(value), re.I)
    if not match:
        return -1.0
    unit = match.group(2).upper() or "B"
    scale = {"B": 1, "K": 1024, "M": 1024**2, "G": 1024**3, "T": 1024**4, "P": 1024**5}[unit]
    return float(match.group(1)) * scale


def ssh_sacct(args, job_id: str, allocation_only: bool):
    if allocation_only:
        fields = "JobIDRaw,State,Elapsed,ExitCode,NodeList"
        flag = "-X "
    else:
        fields = "JobIDRaw,State,MaxRSS"
        flag = ""
    remote = "sacct " + flag + "-n -P -j " + shlex.quote(job_id) + " --format=" + fields
    ssh_config = Path(args.ssh_config).expanduser()
    if not ssh_config.is_file():
        raise RuntimeError(f"SSH config file not found: {ssh_config}")
    command = [
        args.ssh_executable, "-F", str(ssh_config),
        "-o", "BatchMode=yes", "-o", "ConnectTimeout=15",
        args.connection_alias, remote,
    ]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=40, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(f"SSH/sacct query failed: {exc}") from exc
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "no diagnostic").strip()
        raise RuntimeError(f"Remote sacct command failed ({result.returncode}): {detail}")
    return result.stdout, fields.count(",") + 1


def sync_record(args) -> int:
    root = Path(args.project_root).expanduser().resolve(strict=True)
    path = target_path(root, args.job_id)
    record = load(path)
    allocation_raw, count = ssh_sacct(args, args.job_id, True)
    rows = parse_parsable_rows(allocation_raw, count)
    main = next((row for row in rows if row[0] == args.job_id), None)
    if main is None:
        raise RuntimeError(
            f"No allocation row for Job ID {args.job_id}; accounting may not have indexed it yet."
        )
    slurm = record["slurm"]
    slurm["state"] = main[1].split()[0].split("+")[0].upper()
    slurm["elapsed"] = main[2]
    slurm["exit_code"] = main[3]
    slurm["node_list"] = main[4] or None

    step_raw, count = ssh_sacct(args, args.job_id, False)
    step_rows = parse_parsable_rows(step_raw, count)
    peaks = []
    for row in step_rows:
        row_id, _state, max_rss = row
        if row_id.startswith(args.job_id + ".") and not row_id.endswith(".extern"):
            if memory_sort_key(max_rss) > 0:
                peaks.append(max_rss)
    if peaks:
        slurm["max_rss"] = max(peaks, key=memory_sort_key)
        slurm["max_rss_scope"] = "per_task"

    record["updated_at_utc"] = now()
    refresh_status(record)
    save(path, record)
    print(f"record={path}")
    print(f"state={slurm['state']}")
    print(f"elapsed={slurm.get('elapsed') or '-'}")
    print(f"node={slurm.get('node_list') or '-'}")
    print(f"max_rss_per_task={slurm.get('max_rss') or '-'}")
    print(f"exit_code={slurm.get('exit_code') or '-'}")
    print(f"status={record['status']}")
    print("Application success marker is unchanged; inspect the application log separately.")
    return 0


def list_records(args) -> int:
    root = Path(args.project_root).expanduser().resolve(strict=True)
    folder = root / SKILL_REL / ".hpc" / "job-records"
    if not folder.is_dir():
        print("No job records found.")
        return 0
    records = []
    for path in sorted(folder.glob("*.json")):
        try:
            record = load(path)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            print(f"WARNING: {path.name}: {exc}", file=sys.stderr)
            continue
        if args.software and record.get("software", "").lower() != args.software.lower():
            continue
        records.append(record)
    print("JOB_ID\tSOFTWARE\tPURPOSE\tWORKLOAD\tSTATUS\tSTATE\tELAPSED\tMAX_RSS")
    for record in records:
        slurm = record["slurm"]
        values = (
            record.get("job_id"), record.get("software"), record.get("purpose"),
            record.get("workload_class"), record.get("status"), slurm.get("state"),
            slurm.get("elapsed"), slurm.get("max_rss"),
        )
        print("\t".join(str(value or "-") for value in values))
    return 0


def show_record(args) -> int:
    root = Path(args.project_root).expanduser().resolve(strict=True)
    record = load(target_path(root, args.job_id))
    print(json.dumps(record, indent=2, ensure_ascii=False))
    return 0


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    create_parser = sub.add_parser("create", help="Create record after sbatch returns a Job ID")
    for name in ("project-root", "job-id", "software", "module", "primary-input", "script", "remote-dir"):
        create_parser.add_argument("--" + name, required=True)
    create_parser.add_argument("--input", action="append", default=[])
    create_parser.add_argument("--workload-class", default="")
    create_parser.add_argument("--purpose", choices=("smoke", "production", "benchmark"), default="smoke")
    create_parser.add_argument("--connection-alias", default="bscc-a")
    create_parser.add_argument("--account", default="")
    create_parser.add_argument("--partition", default="")
    create_parser.add_argument("--qos", default="")
    create_parser.add_argument("--nodes", type=int, default=1)
    create_parser.add_argument("--ntasks", type=int, default=1)
    create_parser.add_argument("--cpus-per-task", type=int, default=1)
    create_parser.add_argument("--mem", default="")
    create_parser.add_argument("--time", default="")
    create_parser.add_argument("--gres", default="")
    create_parser.add_argument("--success-marker", default="")
    create_parser.set_defaults(func=create)

    update_parser = sub.add_parser("update", help="Update scheduler and application observations")
    update_parser.add_argument("--project-root", required=True)
    update_parser.add_argument("--job-id", required=True)
    update_parser.add_argument("--state")
    update_parser.add_argument("--node")
    update_parser.add_argument("--elapsed")
    update_parser.add_argument("--max-rss")
    update_parser.add_argument("--max-rss-scope", choices=("per_task", "whole_job", "unknown"))
    update_parser.add_argument("--memory-peak-job-gib", type=float)
    update_parser.add_argument("--memory-peak-source", choices=("sacct:TRESUsageInMax", "site-monitoring"), default="")
    update_parser.add_argument("--exit-code")
    update_parser.add_argument("--application-ok", choices=("yes", "no", "unknown"))
    update_parser.add_argument("--marker")
    update_parser.add_argument("--stdout")
    update_parser.add_argument("--stderr")
    update_parser.add_argument("--diagnosis")
    update_parser.add_argument("--result", action="append", default=[])
    update_parser.set_defaults(func=update)

    list_parser = sub.add_parser("list", help="List local job records")
    list_parser.add_argument("--project-root", required=True)
    list_parser.add_argument("--software")
    list_parser.set_defaults(func=list_records)

    show_parser = sub.add_parser("show", help="Print one record as JSON")
    show_parser.add_argument("--project-root", required=True)
    show_parser.add_argument("--job-id", required=True)
    show_parser.set_defaults(func=show_record)

    sync_parser = sub.add_parser("sync", help="Read allocation and step metrics from Slurm over SSH")
    sync_parser.add_argument("--project-root", required=True)
    sync_parser.add_argument("--job-id", required=True)
    sync_parser.add_argument("--connection-alias", default="bscc-a")
    sync_parser.add_argument("--ssh-config", default=str(default_ssh_config()))
    sync_parser.add_argument("--ssh-executable", default=default_ssh_executable())
    sync_parser.set_defaults(func=sync_record)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        return args.func(args)
    except (OSError, ValueError, RuntimeError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
