"""Offline multi-engine callable contract tests; no SSH, SCP, or Slurm is invoked."""
from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / ".agents" / "skills" / "bscc-a-hpc-workflow" / "scripts" / "bscc_a_interface.py"
SPEC = importlib.util.spec_from_file_location("beilong_multi_engine_test", SCRIPT)
api = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(api)


class MultiEngineCallableTests(unittest.TestCase):
    def test_capabilities_declare_all_engine_operations(self):
        capabilities = api.operation_capabilities()["capabilities"]
        self.assertEqual(capabilities["supported_engine_names"], ["cp2k", "orca", "lammps"])
        self.assertEqual(
            set(capabilities["supported_calculation_operations"]),
            {
                "cp2k.energy", "cp2k.geo_opt", "cp2k.vibrational_analysis",
                "orca.sp", "orca.opt", "orca.freq",
                "lammps.minimize", "lammps.nvt", "lammps.npt",
            },
        )

    def test_legacy_cp2k_engine_is_inferred_and_all_declared_engines_match(self):
        self.assertEqual(api.resolve_engine_name(None, None, "cp2k.geo_opt"), "cp2k")
        for engine, operation in (
            ("cp2k", "cp2k.energy"),
            ("orca", "orca.freq"),
            ("lammps", "lammps.npt"),
        ):
            with self.subTest(engine=engine):
                self.assertEqual(api.resolve_engine_name(engine, engine, operation), engine)

    def test_top_level_and_package_engine_conflict_blocks_before_loading_config(self):
        shared = {
            "operation": "preflight",
            "engine_name": "orca",
            "package": {
                "engine_name": "lammps",
                "calculation_operation": "lammps.minimize",
            },
            "pipeline_reference": {},
        }
        with mock.patch.object(api, "installed_project_root", return_value=Path(".")), mock.patch.object(
            api, "load_callable_config"
        ) as load_config:
            with self.assertRaises(api.InterfaceError) as caught:
                api.normalize_shared_request(shared)
        self.assertEqual(caught.exception.code, "ENGINE_NAME_CONFLICT")
        load_config.assert_not_called()

    def test_engine_name_vs_operation_prefix_mismatch_blocks_before_loading_config(self):
        shared = {
            "operation": "preflight",
            "engine_name": "lammps",
            "package": {"calculation_operation": "orca.sp"},
            "pipeline_reference": {},
        }
        with mock.patch.object(api, "installed_project_root", return_value=Path(".")), mock.patch.object(
            api, "load_callable_config"
        ) as load_config:
            with self.assertRaises(api.InterfaceError) as caught:
                api.normalize_shared_request(shared)
        self.assertEqual(caught.exception.code, "ENGINE_OPERATION_MISMATCH")
        load_config.assert_not_called()

    def test_request_schema_exposes_engine_name_at_both_levels(self):
        schema = json.loads(
            (ROOT / "schemas" / "pipeline-hpc-call-1.0.0.request.schema.json").read_text(encoding="utf-8")
        )
        expected = ["cp2k", "orca", "lammps"]
        self.assertEqual(schema["properties"]["engine_name"]["enum"], expected)
        self.assertEqual(schema["$defs"]["package"]["properties"]["engine_name"]["enum"], expected)
        required_packages = schema["$defs"]["package"]["properties"]["required_packages"]
        self.assertTrue(required_packages["uniqueItems"])
        self.assertEqual(required_packages["items"]["pattern"], "^[A-Z][A-Z0-9-]*$")

    def test_legacy_backend_authorization_remains_cp2k_only(self):
        cp2k_request = {
            "execution_authorization": {
                "authorization_source": "backend_existing_user_authorization",
                "authorization_ref": "legacy-cp2k-auth",
                "package_sha256": "a" * 64,
                "calculation_operation": "cp2k.energy",
            },
        }
        cp2k_package = {
            "engine_name": "cp2k",
            "package_sha256": "a" * 64,
            "calculation_operation": "cp2k.energy",
        }
        api.verify_authorization(cp2k_request, cp2k_package)

        for engine, operation in (
            ("orca", "orca.sp"),
            ("lammps", "lammps.minimize"),
        ):
            with self.subTest(engine=engine):
                request = {
                    "execution_authorization": {
                        "authorization_source": "backend_existing_user_authorization",
                        "authorization_ref": f"legacy-{engine}-auth",
                        "package_sha256": "b" * 64,
                        "calculation_operation": operation,
                    },
                }
                package = {
                    "engine_name": engine,
                    "package_sha256": "b" * 64,
                    "calculation_operation": operation,
                }
                with self.assertRaises(api.InterfaceError) as caught:
                    api.verify_authorization(request, package)
                self.assertEqual(caught.exception.code, "ENGINE_VALIDATION_EVIDENCE_REQUIRED")

    def _lammps_validation_request(
        self, root: Path, *, sidecar_digest: str | None = None,
        required_packages: list[str] | None = None,
    ):
        deck = root / "in.lammps"
        data = root / "system.data"
        potential = root / "Cu.eam"
        deck.write_text(
            "units metal\natom_style atomic\nread_data system.data\n"
            "pair_style eam\npair_coeff * * Cu.eam Cu\nminimize 1.0e-8 1.0e-8 100 1000\n",
            encoding="utf-8",
        )
        data.write_text("synthetic LAMMPS data\n", encoding="utf-8")
        potential.write_text("synthetic EAM potential\n", encoding="utf-8")
        primary_sha = api.sha256_file(deck)
        data_sha = sidecar_digest or api.sha256_file(data)
        potential_sha = api.sha256_file(potential)

        shared_package = {
            "calculation_operation": "lammps.minimize",
            "resource_profile": "lammps-test-profile",
            "inputs": [{
                "artifact_id": "lammps-deck",
                "sha256": primary_sha,
                "format_id": "lammps_input",
                "role": "primary_input",
            }],
            "dependencies": [
                {
                    "reference": "data-ref", "sha256": data_sha,
                    "format_id": "lammps_data", "role": "dependency", "name": "system.data",
                },
                {
                    "reference": "potential-ref", "sha256": potential_sha,
                    "format_id": "lammps_potential", "role": "dependency", "name": "Cu.eam",
                },
            ],
            "requested_outputs": [],
            "required_packages": list(required_packages or ["MANYBODY"]),
        }
        internal_package = {
            "package_id": "pkg-lammps-test",
            "project_root": str(root),
            "resource_profile_id": "lammps-test-profile",
            "backend_profile_sha256": "f" * 64,
            "resource_profile": {
                "partition": "synthetic_partition",
                "nodes": 1,
                "ntasks": 4,
                "cpus_per_task": 1,
                "memory": "4G",
                "time": "00:10:00",
                "software": "lammps",
                "module": "lammps/openmpi/7Aug19-g++-Leicc",
                "executable": "lmp_mpi",
                "mpi_launcher": "srun",
                "runtime_version": "7 Aug 2019",
                "supported_packages": ["MANYBODY", "MOLECULE", "KSPACE"],
            },
            "required_packages": list(required_packages or ["MANYBODY"]),
            "files": [
                {
                    "local_path": str(deck), "remote_path": "files/in.lammps",
                    "sha256": primary_sha, "artifact_id": "lammps-deck",
                    "format_id": "lammps_input", "role": "primary_input", "package_group": "input",
                },
                {
                    "local_path": str(data), "remote_path": "files/system.data",
                    "sha256": data_sha, "artifact_id": "data-ref",
                    "format_id": "lammps_data", "role": "dependency", "package_group": "dependency",
                },
                {
                    "local_path": str(potential), "remote_path": "files/Cu.eam",
                    "sha256": potential_sha, "artifact_id": "potential-ref",
                    "format_id": "lammps_potential", "role": "dependency", "package_group": "dependency",
                },
            ],
            "application_check": {
                "stdout": "logs/lammps.out",
                "success_marker": "Loop time",
                "expected_outputs": [],
            },
            "selected_outputs": [],
            "calculation_operation": "lammps.minimize",
        }
        package_digest = api.contract_package_digest(shared_package)
        return {
            "operation": "prepare",
            "engine_name": "lammps",
            "claimed_package_sha256": package_digest,
            "shared_package": shared_package,
            "package": internal_package,
        }

    def test_valid_lammps_sidecars_pass_package_preflight(self):
        with tempfile.TemporaryDirectory() as temp:
            request = self._lammps_validation_request(Path(temp))
            package = api.validate_package(request)
        self.assertEqual(package["engine_name"], "lammps")
        self.assertEqual(package["primary_input"], "files/in.lammps")
        self.assertEqual(
            {item["remote_path"] for item in package["files"] if item["package_group"] == "dependency"},
            {"files/system.data", "files/Cu.eam"},
        )

    def test_lammps_sidecar_files_are_sha256_checked_before_package_acceptance(self):
        with tempfile.TemporaryDirectory() as temp:
            request = self._lammps_validation_request(Path(temp), sidecar_digest="0" * 64)
            with self.assertRaises(api.InterfaceError) as caught:
                api.validate_package(request)
        self.assertEqual(caught.exception.code, "INPUT_DIGEST_MISMATCH")

    def test_lammps_data_and_potential_sidecars_must_be_declared_as_dependencies(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            deck = root / "in.lammps"
            deck.write_text("read_data system.data\npair_style eam\npair_coeff * * Cu.eam Cu\n", encoding="utf-8")
            primary = {"local_path": str(deck), "remote_path": "files/in.lammps"}
            with self.assertRaises(api.InterfaceError) as caught:
                api.validate_lammps_sidecars(primary, [])
        self.assertEqual(caught.exception.code, "LAMMPS_SIDECAR_NOT_DECLARED")

    def test_lammps_nested_include_sidecars_are_scanned_recursively(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            deck = root / "in.lammps"
            include = root / "potentials.in"
            deck.write_text("include potentials.in\n", encoding="utf-8")
            include.write_text(
                "pair_style eam\npair_coeff * * Cu.eam Cu\n",
                encoding="utf-8",
            )
            manifest = [{
                "local_path": str(include),
                "remote_path": "files/potentials.in",
                "package_group": "dependency",
            }]
            with self.assertRaises(api.InterfaceError) as caught:
                api.validate_lammps_sidecars(
                    {"local_path": str(deck), "remote_path": "files/in.lammps"},
                    manifest,
                )
        self.assertEqual(caught.exception.code, "LAMMPS_SIDECAR_NOT_DECLARED")

    def test_lammps_shell_commands_are_blocked_before_sidecar_path_resolution(self):
        with tempfile.TemporaryDirectory() as temp:
            deck = Path(temp) / "in.lammps"
            deck.write_text("shell cd subdir\nread_data system.data\n", encoding="utf-8")
            primary = {"local_path": str(deck), "remote_path": "files/in.lammps"}
            with self.assertRaises(api.InterfaceError) as caught:
                api.validate_lammps_sidecars(primary, [])
        self.assertEqual(caught.exception.code, "LAMMPS_DYNAMIC_IO_UNSUPPORTED")

    def test_lammps_if_branch_jump_scripts_are_in_dependency_closure(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            deck = root / "in.lammps"
            deck.write_text(
                'if "$x > 0" then "jump hidden.in finish" else "print done"\n',
                encoding="utf-8",
            )
            primary = {"local_path": str(deck), "remote_path": "files/in.lammps"}
            with self.assertRaises(api.InterfaceError) as caught:
                api.validate_lammps_sidecars(primary, [])
        self.assertEqual(caught.exception.code, "LAMMPS_SIDECAR_NOT_DECLARED")

    def test_lammps_jump_script_is_scanned_for_nested_sidecars(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            deck = root / "in.lammps"
            jump_script = root / "later.in"
            deck.write_text("jump later.in finish\n", encoding="utf-8")
            jump_script.write_text("read_data hidden.data\n", encoding="utf-8")
            manifest = [{
                "local_path": str(jump_script),
                "remote_path": "files/later.in",
                "package_group": "dependency",
            }]
            with self.assertRaises(api.InterfaceError) as caught:
                api.validate_lammps_sidecars(
                    {"local_path": str(deck), "remote_path": "files/in.lammps"},
                    manifest,
                )
        self.assertEqual(caught.exception.code, "LAMMPS_SIDECAR_NOT_DECLARED")

    def test_lammps_shell_python_and_python_variables_are_blocked(self):
        commands = (
            "shell cat hidden.data",
            'python source here "open(\'hidden.data\').read()"',
            "variable dynamic_path python load_path",
        )
        with tempfile.TemporaryDirectory() as temp:
            deck = Path(temp) / "in.lammps"
            primary = {"local_path": str(deck), "remote_path": "files/in.lammps"}
            for command in commands:
                with self.subTest(command=command):
                    deck.write_text(command, encoding="utf-8")
                    with self.assertRaises(api.InterfaceError) as caught:
                        api.validate_lammps_sidecars(primary, [])
                    self.assertEqual(caught.exception.code, "LAMMPS_DYNAMIC_IO_UNSUPPORTED")

    def test_lammps_percent_file_pattern_is_rejected_as_non_literal(self):
        with tempfile.TemporaryDirectory() as temp:
            deck = Path(temp) / "in.lammps"
            deck.write_text("read_data data.%", encoding="utf-8")
            primary = {"local_path": str(deck), "remote_path": "files/in.lammps"}
            with self.assertRaises(api.InterfaceError) as caught:
                api.validate_lammps_sidecars(primary, [])
        self.assertEqual(caught.exception.code, "LAMMPS_SIDECAR_PATH_INVALID")

    def test_lammps_common_dump_molecule_variable_and_plugin_inputs_are_declared(self):
        cases = (
            ("read_dump trajectory.dump 0 x y z", "trajectory.dump"),
            ("rerun first.dump second.dump dump x y z", "first.dump"),
            ("molecule water water.mol", "water.mol"),
            ("variable values file values.txt", "values.txt"),
            ("variable atom_values atomfile atom-values.txt", "atom-values.txt"),
            ("plugin load pair_extra.so", "pair_extra.so"),
        )
        with tempfile.TemporaryDirectory() as temp:
            deck = Path(temp) / "in.lammps"
            primary = {"local_path": str(deck), "remote_path": "files/in.lammps"}
            for command, expected_path in cases:
                with self.subTest(command=command):
                    deck.write_text(command, encoding="utf-8")
                    with self.assertRaises(api.InterfaceError) as caught:
                        api.validate_lammps_sidecars(primary, [])
                    self.assertEqual(caught.exception.code, "LAMMPS_SIDECAR_NOT_DECLARED")
                    self.assertIn(expected_path, str(caught.exception))

    def test_lammps_pair_coeff_sidecar_is_detected_after_ampersand_continuation(self):
        with tempfile.TemporaryDirectory() as temp:
            deck = Path(temp) / "in.lammps"
            deck.write_text(
                "pair_style eam\npair_coeff * * &\n  Cu.eam Cu\n",
                encoding="utf-8",
            )
            primary = {"local_path": str(deck), "remote_path": "files/in.lammps"}
            with self.assertRaises(api.InterfaceError) as caught:
                api.validate_lammps_sidecars(primary, [])
        self.assertEqual(caught.exception.code, "LAMMPS_SIDECAR_NOT_DECLARED")

    def test_normalization_rejects_symlinked_main_input_before_resolving_it(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            real = root / "real.inp"
            link = root / "link.inp"
            real.write_text("! synthetic input\n", encoding="utf-8")
            try:
                link.symlink_to(real)
            except (OSError, NotImplementedError):
                self.skipTest("Symlink creation is not available on this runner")
            shared = {
                "operation": "preflight",
                "package": {
                    "engine_name": "orca",
                    "calculation_operation": "orca.sp",
                    "resource_profile": "orca-test-profile",
                    "inputs": [{
                        "local_path": str(link),
                        "sha256": api.sha256_file(real),
                        "role": "primary_input",
                    }],
                    "requested_outputs": [],
                },
                "pipeline_reference": {},
            }
            config = {"resource_profiles": {"orca-test-profile": {"software": "orca", "module": "owner-supplied"}}}
            with mock.patch.object(api, "installed_project_root", return_value=root), mock.patch.object(
                api, "load_callable_config", return_value=config
            ):
                with self.assertRaises(api.InterfaceError) as caught:
                    api.normalize_shared_request(shared)
        self.assertEqual(caught.exception.code, "LOCAL_INPUT_NOT_FILE")

    def test_lammps_sidecar_paths_reject_parent_traversal(self):
        with tempfile.TemporaryDirectory() as temp:
            deck = Path(temp) / "in.lammps"
            deck.write_text("read_data ../outside.data\n", encoding="utf-8")
            manifest = [{
                "remote_path": "outside.data",
                "package_group": "dependency",
            }]
            with self.assertRaises(api.InterfaceError) as caught:
                api.validate_lammps_sidecars(
                    {"local_path": str(deck), "remote_path": "files/in.lammps"},
                    manifest,
                )
        self.assertEqual(caught.exception.code, "INVALID_REMOTE_PATH")

    def _slurm_resources(self, software: str, **extra):
        return {
            "partition": "synthetic_partition",
            "nodes": 1,
            "ntasks": 8,
            "cpus_per_task": 1,
            "memory": "16G",
            "time": "00:20:00",
            "account": "",
            "qos": "",
            "gres": "",
            "software": software,
            "module": f"{software}-module-from-local-test-config",
            **extra,
        }

    def _render_package(self, engine: str, operation: str, input_name: str, resources: dict):
        return {
            "engine_name": engine,
            "calculation_operation": operation,
            "resource_profile": resources,
            "primary_input": f"files/{input_name}",
            "application_check": {
                "stdout": f"logs/{engine}.out",
                "success_marker": "synthetic normal termination",
                "expected_outputs": [],
            },
            "selected_outputs": [],
        }

    def test_install_batch_script_normalizes_crlf_and_writes_lf_bytes(self):
        rendered = "#!/usr/bin/env bash\r\n#SBATCH --job-name=wcl\r\nprintf 'ready'\n"
        with tempfile.TemporaryDirectory() as temp:
            package = {
                "project_root": temp,
                "_file_by_remote": {},
                "files": [],
            }
            with mock.patch.object(api, "render_batch_script", return_value=rendered):
                api.install_batch_script(package, "a" * 64)

            generated_path = Path(package["files"][0]["local_path"])
            generated_bytes = generated_path.read_bytes()

        self.assertNotIn(b"\r\n", generated_bytes)
        self.assertNotIn(b"\r", generated_bytes)
        self.assertEqual(
            generated_bytes,
            rendered.replace("\r\n", "\n").encode("utf-8"),
        )

    def test_orca_slurm_template_resolves_absolute_executable_without_mpi_wrapper(self):
        template_path = (
            ROOT / ".agents" / "skills" / "bscc-a-hpc-workflow"
            / "templates" / "slurm" / "bscc-a-orca.slurm"
        )
        template_bytes = template_path.read_bytes()
        self.assertNotIn(b"\r", template_bytes)
        template = template_bytes.decode("utf-8")
        required_placeholders = (
            "@@SBATCH_DIRECTIVES@@",
            "@@OUTPUT_SETUP@@",
            "@@DECK_SETUP@@",
            "@@PREREQUISITE_MODULE_LOADS@@",
            "@@MODULE_NAME@@",
            "@@THREAD_EXPORTS@@",
            "@@INPUT_NAME@@",
            "@@STDOUT_PATH@@",
        )
        for placeholder in required_placeholders:
            with self.subTest(placeholder=placeholder):
                self.assertIn(placeholder, template)

        package = self._render_package(
            "orca", "orca.sp", "sample.inp", self._slurm_resources("orca")
        )
        script = api.render_batch_script(package)
        self.assertNotIn("\r", script)
        self.assertNotRegex(script, r"@@[A-Z0-9_]+@@")
        self.assertIn('ORCA_EXE="$(which orca)"', script)
        self.assertIn('case "$ORCA_EXE" in /*)', script)
        self.assertIn('"$ORCA_EXE" "$(basename -- sample.inp)"', script)
        self.assertIn('JOB_TAG="${SLURM_JOB_ID:-' + "$" * 2 + '}"', script)
        self.assertIn('SCRATCH_DIR="${SLURM_TMPDIR}/orca-run-${JOB_TAG}"', script)
        self.assertIn('SCRATCH_DIR="${WORKDIR}/.orca_run_${JOB_TAG}"', script)
        self.assertIn('export TMPDIR="$SCRATCH_DIR"', script)
        self.assertIn('export ORCA_TMPDIR="$SCRATCH_DIR"', script)
        self.assertIn("ORCA_RC=$?", script)
        self.assertIn("ORCA TERMINATED NORMALLY", script)
        self.assertIn("exit 12", script)
        self.assertIn("umask 077", script)
        for sidecar_suffix in (".xyz", ".gbw", ".hess", ".cmp", ".bas", ".pot", ".pc"):
            self.assertIn(f"*{sidecar_suffix}", script)
        self.assertIn("*.tmp|*SHARKINP*", script)
        self.assertIn("STAGED_INPUTS=()", script)
        self.assertIn("cmp -s --", script)
        self.assertIn('mktemp -- "$INPUT_DIR/.orca-return.XXXXXX"', script)
        self.assertIn('mv -fT -- "$temp_file" "$destination"', script)
        self.assertIn('cd -- "$WORKDIR" >/dev/null 2>&1 || true', script)
        self.assertIsNone(re.search(r"(?m)^\s*(?:mpirun|srun)\b", script))
        self.assertIn("module load orca-module-from-local-test-config", script)
        self.assertIn("#SBATCH --job-name=wcl", script)

    def _run_orca_template_offline(self, root: Path, fake_orca_body: str, *, node_count: int = 1):
        if os.name != "posix":
            self.skipTest("ORCA template behavior test requires a POSIX environment")
        bash = shutil.which("bash")
        if bash is None:
            self.skipTest("bash is not available on this POSIX runner")

        workdir = root / "work"
        input_dir = workdir / "files"
        input_dir.mkdir(parents=True)
        (input_dir / "sample.inp").write_text("! synthetic ORCA input\n", encoding="utf-8")
        (input_dir / "restart.gbw").write_text("synthetic restart\n", encoding="utf-8")
        for suffix in (".xyz", ".hess", ".cmp", ".bas", ".pot", ".pc"):
            (input_dir / f"sidecar{suffix}").write_text("synthetic sidecar\n", encoding="utf-8")
        (input_dir / "ignored.tmp").write_text("must not be staged by ORCA template\n", encoding="utf-8")
        (input_dir / "ignored.SHARKINP.tmp").write_text("must not be staged\n", encoding="utf-8")
        nested = input_dir / "nested"
        nested.mkdir()
        (nested / "hidden.xyz").write_text("must remain nested\n", encoding="utf-8")

        fake_bin = root / "fake-bin"
        fake_bin.mkdir()
        fake_orca = fake_bin / "orca"
        fake_orca.write_text(
            "#!/bin/sh\n"
            'printf "%s\\n%s\\n" "$TMPDIR" "$ORCA_TMPDIR" > "$ORCA_TMP_CAPTURE"\n'
            + fake_orca_body.lstrip(),
            encoding="utf-8",
        )
        fake_orca.chmod(0o755)

        package = self._render_package(
            "orca", "orca.sp", "sample.inp", self._slurm_resources("orca")
        )
        script = api.render_batch_script(package)
        # Replace only the site Modules initializer; the module command itself is stubbed.
        script = script.replace(
            "source /public1/soft/modules/module.sh",
            "module() { :; }",
        )
        self.assertNotIn("source /public1/soft/modules/module.sh", script)

        slurm_tmpdir = root / "slurm-tmp"
        slurm_tmpdir.mkdir()
        env_capture = root / "orca-env.txt"
        env = os.environ.copy()
        env["PATH"] = str(fake_bin) + os.pathsep + env.get("PATH", "")
        env["ORCA_TMP_CAPTURE"] = str(env_capture)
        env["SLURM_JOB_ID"] = "987654"
        env["SLURM_JOB_NUM_NODES"] = str(node_count)
        env["SLURM_NNODES"] = str(node_count)
        env["SLURM_TMPDIR"] = str(slurm_tmpdir)

        completed = subprocess.run(
            [bash, "-c", script],
            cwd=workdir,
            env=env,
            text=True,
            capture_output=True,
            check=False,
        )
        return completed, workdir, input_dir, slurm_tmpdir, env_capture

    def test_orca_nonzero_exit_code_is_propagated_unchanged(self):
        with tempfile.TemporaryDirectory() as temp:
            completed, workdir, input_dir, slurm_tmpdir, env_capture = self._run_orca_template_offline(
                Path(temp),
                "printf 'ORCA TERMINATED NORMALLY\\n'\n"
                "printf 'preserve on failure\\n' > failed-output.gbw\n"
                "exit 37\n",
            )
            self.assertEqual(completed.returncode, 37, completed.stderr)
            self.assertTrue((input_dir / "failed-output.gbw").is_file())
            self.assertIn("ORCA TERMINATED NORMALLY", (workdir / "logs" / "orca.out").read_text(encoding="utf-8"))
            expected_scratch = slurm_tmpdir / "orca-run-987654"
            self.assertEqual(
                env_capture.read_text(encoding="utf-8").splitlines(),
                [str(expected_scratch), str(expected_scratch)],
            )
            self.assertFalse(expected_scratch.exists())

    def test_orca_zero_exit_without_normal_termination_marker_returns_12(self):
        with tempfile.TemporaryDirectory() as temp:
            completed, workdir, _, slurm_tmpdir, env_capture = self._run_orca_template_offline(
                Path(temp),
                "printf 'calculation ended without the normal marker\\n'\n"
                "exit 0\n",
            )
            self.assertEqual(completed.returncode, 12, completed.stderr)
            self.assertIn("ORCA TERMINATED NORMALLY", completed.stderr)
            expected_scratch = slurm_tmpdir / "orca-run-987654"
            self.assertEqual(
                env_capture.read_text(encoding="utf-8").splitlines(),
                [str(expected_scratch), str(expected_scratch)],
            )
            self.assertFalse(expected_scratch.exists())

    def test_orca_scratch_stages_only_sidecars_and_filters_temporary_artifacts(self):
        fake_body = (
            "for item in restart.gbw sidecar.xyz sidecar.hess sidecar.cmp sidecar.bas sidecar.pot sidecar.pc; do\n"
            "  [ -f \"$item\" ] || { echo \"missing staged sidecar: $item\" >&2; exit 91; }\n"
            "done\n"
            "[ ! -e ignored.tmp ] || exit 92\n"
            "[ ! -e ignored.SHARKINP.tmp ] || exit 93\n"
            "[ ! -e nested ] || exit 94\n"
            "printf 'ORCA TERMINATED NORMALLY\\n'\n"
            "printf 'keep this result\\n' > returned.gbw\n"
            "printf 'do not return\\n' > generated.tmp\n"
            "printf 'do not return\\n' > generated.SHARKINP.tmp\n"
            "printf 'do not return\\n' > generated.SHARKINP\n"
            "exit 0\n"
        )
        for node_count in (1, 2):
            with self.subTest(node_count=node_count), tempfile.TemporaryDirectory() as temp:
                completed, workdir, input_dir, slurm_tmpdir, env_capture = self._run_orca_template_offline(
                    Path(temp), fake_body, node_count=node_count
                )
                self.assertEqual(completed.returncode, 0, completed.stderr)
                self.assertTrue((input_dir / "returned.gbw").is_file())
                for forbidden in (
                    "generated.tmp",
                    "generated.SHARKINP.tmp",
                    "generated.SHARKINP",
                ):
                    self.assertFalse((input_dir / forbidden).exists())
                    self.assertFalse((workdir / forbidden).exists())

                if node_count == 1:
                    expected_scratch = slurm_tmpdir / "orca-run-987654"
                else:
                    expected_scratch = workdir / ".orca_run_987654"
                self.assertEqual(
                    env_capture.read_text(encoding="utf-8").splitlines(),
                    [str(expected_scratch), str(expected_scratch)],
                )
                self.assertFalse(expected_scratch.exists())
                self.assertIn(
                    "ORCA TERMINATED NORMALLY",
                    (workdir / "logs" / "orca.out").read_text(encoding="utf-8"),
                )

    def test_orca_cleanup_returns_modified_staged_restart_without_touching_unchanged_input_or_tmp(self):
        fake_body = (
            "printf 'MOREAD resumed restart data\\n' > restart.gbw\n"
            "printf 'modified temporary data\\n' > ignored.tmp\n"
            "printf 'new temporary data\\n' > generated.tmp\n"
            "printf 'ORCA TERMINATED NORMALLY\\n'\n"
            "exit 0\n"
        )
        with tempfile.TemporaryDirectory() as temp:
            completed, _, input_dir, slurm_tmpdir, _ = self._run_orca_template_offline(
                Path(temp), fake_body
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertEqual(
                (input_dir / "restart.gbw").read_text(encoding="utf-8"),
                "MOREAD resumed restart data\n",
            )
            self.assertEqual(
                (input_dir / "sample.inp").read_text(encoding="utf-8"),
                "! synthetic ORCA input\n",
            )
            self.assertEqual(
                (input_dir / "ignored.tmp").read_text(encoding="utf-8"),
                "must not be staged by ORCA template\n",
            )
            self.assertEqual(
                (input_dir / "ignored.SHARKINP.tmp").read_text(encoding="utf-8"),
                "must not be staged\n",
            )
            self.assertFalse((input_dir / "generated.tmp").exists())
            self.assertFalse((slurm_tmpdir / "orca-run-987654").exists())

    def test_lammps_slurm_template_renders_both_configured_mpi_launchers(self):
        for launcher, command in (
            ("srun", 'srun -n 8 "$LMP_EXE" -in in.lammps'),
            ("mpirun", 'mpirun -np 8 "$LMP_EXE" -in in.lammps'),
        ):
            with self.subTest(launcher=launcher):
                package = self._render_package(
                    "lammps", "lammps.nvt", "in.lammps",
                    self._slurm_resources("lammps", executable="lmp", mpi_launcher=launcher),
                )
                script = api.render_batch_script(package)
                self.assertIn('LMP_EXE="$(which lmp)"', script)
                self.assertIn('case "$LMP_EXE" in /*)', script)
                self.assertIn(command, script)
                self.assertIn("module load lammps-module-from-local-test-config", script)
                self.assertIn("#SBATCH --job-name=wcl", script)


    def test_orca_prerequisite_modules_render_before_orca_module(self):
        package = self._render_package(
            "orca", "orca.sp", "sample.inp",
            self._slurm_resources(
                "orca",
                module="orca/5.0.1",
                prerequisite_modules=["mpi/openmpi/4.1.1"],
            ),
        )
        script = api.render_batch_script(package)
        prerequisite_line = "module load mpi/openmpi/4.1.1"
        orca_line = "module load orca/5.0.1"
        self.assertIn(prerequisite_line, script)
        self.assertIn(orca_line, script)
        self.assertLess(script.index(prerequisite_line), script.index(orca_line))

    def test_orca_prerequisite_modules_reject_shell_injection(self):
        for unsafe in (
            "mpi/openmpi/4.1.1; touch /tmp/blocked",
            "mpi/openmpi/4.1.1\nmodule unload orca",
            "$(touch /tmp/blocked)",
            "mpi/openmpi/4.1.1 && echo injected",
        ):
            with self.subTest(unsafe=unsafe):
                package = self._render_package(
                    "orca", "orca.sp", "sample.inp",
                    self._slurm_resources("orca", prerequisite_modules=[unsafe]),
                )
                with self.assertRaises(api.InterfaceError) as caught:
                    api.render_batch_script(package)
                self.assertEqual(caught.exception.code, "ORCA_PREREQUISITE_MODULES_INVALID")
                self.assertEqual(caught.exception.exit_code, api.EXIT_BLOCKED)

    def test_lammps_2019_profile_fails_closed_for_uncompiled_packages(self):
        for unsupported in ("REAXFF", "ML-MACE"):
            with self.subTest(required_package=unsupported), tempfile.TemporaryDirectory() as temp:
                request = self._lammps_validation_request(
                    Path(temp), required_packages=[unsupported]
                )
                request["claimed_package_sha256"] = api.contract_package_digest(request["shared_package"])
                with self.assertRaises(api.InterfaceError) as caught:
                    api.validate_package(request)
                self.assertEqual(caught.exception.code, "LAMMPS_REQUIRED_PACKAGES_UNSUPPORTED")
                self.assertEqual(caught.exception.exit_code, api.EXIT_BLOCKED)
                self.assertIn(unsupported, caught.exception.details["unsupported_packages"])

    def test_lammps_2019_profile_allows_manybody_molecule_and_kspace(self):
        with tempfile.TemporaryDirectory() as temp:
            request = self._lammps_validation_request(
                Path(temp), required_packages=["MANYBODY", "MOLECULE", "KSPACE"]
            )
            request["claimed_package_sha256"] = api.contract_package_digest(request["shared_package"])
            package = api.validate_package(request)
        self.assertEqual(package["required_packages"], ["MANYBODY", "MOLECULE", "KSPACE"])
        self.assertEqual(package["resource_profile"]["module"], "lammps/openmpi/7Aug19-g++-Leicc")
        self.assertEqual(package["resource_profile"]["runtime_version"], "7 Aug 2019")
        self.assertEqual(package["resource_profile"]["executable"], "lmp_mpi")

    def test_lammps_package_gate_blocks_missing_request_or_profile_declaration(self):
        with tempfile.TemporaryDirectory() as temp:
            missing_request = self._lammps_validation_request(Path(temp))
            missing_request["package"].pop("required_packages")
            with self.assertRaises(api.InterfaceError) as caught_request:
                api.validate_package(missing_request)
        self.assertEqual(caught_request.exception.code, "LAMMPS_REQUIRED_PACKAGES_UNDECLARED")
        self.assertEqual(caught_request.exception.exit_code, api.EXIT_BLOCKED)

        with tempfile.TemporaryDirectory() as temp:
            missing_profile = self._lammps_validation_request(Path(temp))
            missing_profile["package"]["resource_profile"].pop("supported_packages")
            with self.assertRaises(api.InterfaceError) as caught_profile:
                api.validate_package(missing_profile)
        self.assertEqual(caught_profile.exception.code, "LAMMPS_PROFILE_PACKAGES_UNDECLARED")
        self.assertEqual(caught_profile.exception.exit_code, api.EXIT_BLOCKED)



if __name__ == "__main__":
    unittest.main()
