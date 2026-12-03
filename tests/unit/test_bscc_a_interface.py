"""Offline contract and safety tests for the BeiLong callable interface."""
from __future__ import annotations
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / ".agents" / "skills" / "bscc-a-hpc-workflow" / "scripts" / "bscc_a_interface.py"
SPEC = importlib.util.spec_from_file_location("beilong_callable_interface_test", SCRIPT)
api = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(api)

class CallableInterfaceTests(unittest.TestCase):
    def test_capabilities_are_local_and_fail_closed_for_noninteractive_submit(self):
        result = api.operation_capabilities()
        self.assertEqual(result["contract_id"], "pipeline-hpc-call")
        self.assertEqual(result["contract_version"], "1.0.0")
        self.assertIn("prepare", result["capabilities"]["supported_operations"])
        self.assertIn("validate_input", result["capabilities"]["supported_operations"])
        self.assertEqual(result["capabilities"]["authorization"]["noninteractive_submission"], "DENIED")

    def test_request_rejects_wrong_backend_and_contract_version(self):
        for field, value in (("backend_id", "ucas"), ("contract_version", "9.9")):
            payload = {"contract_id": api.CONTRACT_ID, "contract_version": api.CONTRACT_VERSION,
                       "backend_id": api.BACKEND_ID, "operation": "capabilities"}
            payload[field] = value
            with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".json", delete=False) as stream:
                json.dump(payload, stream)
                filename = stream.name
            try:
                with self.assertRaises(api.InterfaceError):
                    api.load_request(filename)
            finally:
                Path(filename).unlink(missing_ok=True)

    def test_remote_path_rejects_traversal_and_windows_separators(self):
        for value in ("../escape", "/absolute", "a/../../b", r"a\b", "a//b", "."):
            with self.subTest(value=value):
                with self.assertRaises(api.InterfaceError):
                    api.validate_relpath(value, "test")

    def test_remote_path_accepts_nested_relative_path(self):
        self.assertEqual(api.validate_relpath("inputs/main.inp", "test"), "inputs/main.inp")

    def test_short_sbatch_job_name_alias_does_not_pass_privacy_gate(self):
        script = "#!/bin/bash\n#SBATCH -J wcl\n#SBATCH --partition=amd_256\n"
        with self.assertRaises(api.InterfaceError) as error:
            api.validate_batch_script(script, {
                "partition": "amd_256", "nodes": 1, "ntasks": 1, "cpus_per_task": 1,
                "memory": "8G", "time": "01:00:00", "account": "", "qos": "", "gres": "",
                "module": "cp2k/2025.2",
            })
        self.assertEqual(error.exception.code, "SBATCH_JOB_NAME_PRIVACY")

    def test_partition_time_limit_parser_is_conservative(self):
        self.assertEqual(api.parse_slurm_duration("30:00"), 1800)
        self.assertEqual(api.parse_slurm_duration("01:30:00"), 5400)
        self.assertEqual(api.parse_slurm_duration("2-00:00:00"), 172800)
        self.assertIsNone(api.parse_slurm_duration("not-a-limit"))
        self.assertIsNone(api.parse_slurm_duration("UNLIMITED"))

    def test_contract_digest_matches_pipeline_identity_and_preserves_manifest_order(self):
        first = {"package_id": "pkg-a", "calculation_operation": "cp2k.geo_opt", "resource_profile": "approved",
                 "inputs": [
                     {"artifact_id": "B", "sha256": "b"*64, "format_id": "inp", "role": "dependency"},
                     {"artifact_id": "A", "sha256": "a"*64, "format_id": "inp", "role": "primary_input"}],
                 "dependencies": [{"reference": "sha256:c", "sha256": "c"*64, "format_id": None, "role": "basis", "name": "BASIS"}],
                 "requested_outputs": ["cp2k_output", "optimized_structure"]}
        identity = {
            "calculation_operation": first["calculation_operation"],
            "resource_profile": first["resource_profile"],
            "requested_outputs": sorted(first["requested_outputs"]),
            "inputs": [{k: item.get(k) for k in ("artifact_id", "sha256", "format_id", "role")} for item in first["inputs"]],
            "dependencies": [{k: item.get(k) for k in ("reference", "sha256", "format_id", "role", "name")} for item in first["dependencies"]],
        }
        expected = api.sha256_bytes(api.canonical_json(identity))
        self.assertEqual(api.contract_package_digest(first), expected)
        second = dict(first, inputs=list(reversed(first["inputs"])))
        self.assertNotEqual(api.contract_package_digest(first), api.contract_package_digest(second))


    def _sample_profile(self):
        return {
            "partition": "amd_256",
            "nodes": 1,
            "ntasks": 64,
            "cpus_per_task": 1,
            "memory": "120G",
            "time": "12:00:00",
            "account": "",
            "qos": "",
            "gres": "",
            "software": "cp2k",
            "module": "cp2k/2025.2",
            "executable": "cp2k.psmp",
            "expected_cp2k_version": "2025.2",
            "launch_command_template": "{executable} -i {input} -o {stdout}",
        }

    def _sample_execution_package(self):
        return {
            "resource_profile": self._sample_profile(),
            "executable": "cp2k.psmp",
            "primary_input": "files/input.inp",
            "application_check": {
                "stdout": "logs/cp2k.out",
                "success_marker": "PROGRAM ENDED AT",
                "expected_outputs": ["outputs/result.xyz"],
            },
            "selected_outputs": [{"remote_path": "outputs/result.xyz"}],
        }

    def test_backend_renders_privacy_safe_slurm_script_from_local_profile(self):
        script = api.render_batch_script(self._sample_execution_package())
        self.assertIn("#SBATCH --job-name=wcl", script)
        self.assertNotIn("#SBATCH -J", script)
        self.assertIn("#SBATCH --partition=amd_256", script)
        self.assertIn("#SBATCH --nodes=1", script)
        self.assertIn("#SBATCH --ntasks=64", script)
        self.assertIn("#SBATCH --mem=120G", script)
        self.assertIn("#SBATCH --time=12:00:00", script)
        self.assertIn("#SBATCH --output=" + api.REMOTE_LOGS + "/wcl-%j.out", script)
        self.assertIn("#SBATCH --error=" + api.REMOTE_LOGS + "/wcl-%j.err", script)
        self.assertIn("source /public1/soft/modules/module.sh", script)
        self.assertIn("module load cp2k/2025.2", script)
        self.assertIn("umask 077", script)
        self.assertIn("cp2k.psmp -i input.inp -o ", script)
        self.assertNotIn("set -u", script)

    def test_backend_rejects_unsafe_launch_template(self):
        package = self._sample_execution_package()
        package["resource_profile"]["launch_command_template"] = "{executable} -i {input}\nrm -rf /"
        with self.assertRaises(api.InterfaceError) as error:
            api.render_batch_script(package)
        self.assertEqual(error.exception.code, "LAUNCH_TEMPLATE_INVALID")

    def test_generated_script_is_private_idempotent_and_not_overwritten(self):
        with tempfile.TemporaryDirectory() as root:
            package = self._sample_execution_package()
            package["project_root"] = root
            package["files"] = []
            package["_file_by_remote"] = {}
            api.install_batch_script(package, "a" * 64)
            script = package["files"][0]
            target = Path(script["local_path"])
            first = target.read_bytes()
            api.install_batch_script(package, "a" * 64)
            self.assertEqual(target.read_bytes(), first)
            self.assertEqual(script["role"], "batch_script")
            self.assertEqual(script["remote_path"], "scripts/job.slurm")
            self.assertEqual(script["sha256"], api.sha256_bytes(first))
            self.assertEqual(package["batch_script"], "scripts/job.slurm")

    def test_cp2k_check_output_summary_does_not_echo_private_input_or_paths(self):
        raw = """CP2K| ERROR in input file /private/project/input.inp
The offending line contained confidential coordinates
"""
        summary = api.summarize_cp2k_check_output(raw, False, 1)
        self.assertIn("CP2K --check", summary)
        self.assertNotIn("/private/project", summary)
        self.assertNotIn("confidential coordinates", summary)

    def test_validate_input_returns_version_executable_digest_and_check_receipt_without_submission(self):
        with tempfile.TemporaryDirectory() as root:
            deck = Path(root) / "input.inp"
            deck.write_text("&GLOBAL\n RUN_TYPE ENERGY\n&END GLOBAL\n", encoding="utf-8")
            digest = api.sha256_file(deck)
            item = {
                "local_path": str(deck),
                "remote_path": "files/input.inp",
                "sha256": digest,
                "size_bytes": deck.stat().st_size,
                "artifact_id": "artifact-input",
                "format_id": "cp2k_input",
                "role": "primary_input",
            }
            package = self._sample_execution_package()
            package.update({
                "project_root": root,
                "package_sha256": "a" * 64,
                "calculation_operation": "cp2k.validate_input",
                "expected_cp2k_version": "2025.2",
                "primary_input": "files/input.inp",
                "files": [item],
                "_file_by_remote": {"files/input.inp": item},
            })
            request = {
                "operation": "validate_input",
                "invocation": {
                    "invocation_id": "inv-validate",
                    "idempotency_ref": "idem-validate",
                    "pipeline_task_ref": "task-validate",
                    "project_run_ref": "run",
                    "pipeline_run_ref": "workflow",
                    "stage_ref": "validate",
                },
            }
            exe_sha = "b" * 64
            stdout = (
                "__BEILONG_EXE_SHA256_BEGIN\n" + exe_sha + "\n__BEILONG_EXE_SHA256_END\n"
                "__BEILONG_VERSION_RC=0\n"
                "__BEILONG_VERSION_BEGIN\nCP2K version 2025.2\n__BEILONG_VERSION_END\n"
                "__BEILONG_CHECK_RC=0\n"
                "__BEILONG_CHECK_BEGIN\nSUCCESS, the input could be parsed correctly.\n__BEILONG_CHECK_END\n"
            )
            fake_result = type("Result", (), {"returncode": 0, "stdout": stdout, "stderr": ""})()
            with (
                mock.patch.object(api, "ssh_defaults", return_value=("ssh-config", "ssh.exe", "scp.exe")),
                unittest.mock.patch.object(api, "create_validation_workspace") as create_workspace,
                unittest.mock.patch.object(api, "upload_one") as upload,
                unittest.mock.patch.object(api, "remote_command", return_value=fake_result) as remote,
                unittest.mock.patch.object(api, "cleanup_validation_workspace") as cleanup,
            ):
                result = api.do_validate_input(request, package)
            self.assertEqual(result["state"], "VALIDATED")
            validation = result["validation"]
            self.assertEqual(validation["cp2k_version"], "2025.2")
            self.assertEqual(validation["cp2k_executable_sha256"], exe_sha)
            self.assertEqual(validation["cp2k_check_status"], "passed")
            self.assertTrue(validation["cp2k_executable_path"].startswith("module://"))
            self.assertEqual(result["package_sha256"], "a" * 64)
            self.assertFalse(api.ledger_dir(Path(root)).exists(), "read-only validation must not create job records")
            create_workspace.assert_called_once()
            upload.assert_called_once()
            cleanup.assert_called_once()
            remote_command = remote.call_args.args[2]
            self.assertIn("--version", remote_command)
            self.assertIn("--check -i input.inp", remote_command)
            self.assertNotIn("sbatch", remote_command.lower())

    def test_validate_input_failure_is_blocked_and_reports_only_sanitized_summary(self):
        raw = "CP2K| ERROR in input file /private/project/input.inp\nSECRET_COORDINATES\n"
        summary = api.summarize_cp2k_check_output(raw, False, 1)
        self.assertIn("CP2K --check", summary)
        self.assertNotIn("SECRET_COORDINATES", summary)
        self.assertNotIn("/private/project", summary)

    def test_authorization_must_bind_exact_digest_and_operation(self):
        package = {"package_sha256": "a"*64, "calculation_operation": "cp2k.geo_opt"}
        request = {"execution_authorization": {"authorization_ref": "approved-ref", "package_sha256": "b"*64,
                                               "calculation_operation": "cp2k.geo_opt"}}
        with self.assertRaises(api.InterfaceError) as error:
            api.verify_authorization(request, package)
        self.assertEqual(error.exception.code, "AUTHORIZATION_PACKAGE_MISMATCH")

    def test_authorization_requires_all_three_streams_to_be_tty(self):
        package = {"package_sha256": "a" * 64, "calculation_operation": "cp2k.geo_opt"}
        request = {"execution_authorization": {
            "authorization_ref": "approved-ref",
            "package_sha256": "a" * 64,
            "calculation_operation": "cp2k.geo_opt",
        }}
        stdin = mock.Mock()
        stdin.isatty.return_value = True
        stdout = mock.Mock()
        stdout.isatty.return_value = False
        stderr = mock.Mock()
        stderr.isatty.return_value = True
        with mock.patch.object(api.sys, "stdin", stdin), \
             mock.patch.object(api.sys, "stdout", stdout), \
             mock.patch.object(api.sys, "stderr", stderr):
            with self.assertRaises(api.InterfaceError) as error:
                api.verify_authorization(request, package)
        self.assertEqual(error.exception.code, "INTERACTIVE_AUTHORIZATION_REQUIRED")

    def test_request_file_path_with_spaces_and_unicode_is_supported(self):
        with tempfile.TemporaryDirectory() as root:
            folder = Path(root) / "目录 with spaces"
            folder.mkdir()
            request_path = folder / "请求 file.json"
            request_path.write_text(json.dumps({
                "contract_id": api.CONTRACT_ID,
                "contract_version": api.CONTRACT_VERSION,
                "backend_id": api.BACKEND_ID,
                "operation": "capabilities",
            }), encoding="utf-8")
            parsed = api.load_request(str(request_path))
        self.assertEqual(parsed["operation"], "capabilities")

    def test_private_connection_fields_are_rejected_from_request(self):
        with self.assertRaises(api.InterfaceError) as error:
            api.ssh_defaults({"connection": {"alias": "bscc-a", "ssh_config": "no"}})
        self.assertEqual(error.exception.code, "CONNECTION_OVERRIDE_DENIED")

    def test_public_response_redacts_private_paths_and_backend_username(self):
        safe = api.response("FAILED", code="TEST", message="failed at /public1/home/sc50837/wcl/private/file")
        serialized = json.dumps(safe)
        self.assertNotIn("/public1/home", serialized)
        self.assertNotIn("sc50837", serialized)
        self.assertIn("[backend-private-path]", serialized)

    def test_status_requires_opaque_backend_job_reference(self):
        with tempfile.TemporaryDirectory() as root:
            request = {"operation": "status", "project_root": root, "invocation": {"invocation_id": "i1", "idempotency_ref": "id1",
                       "project_run_ref": "p1", "pipeline_run_ref": "r1", "pipeline_task_ref": "t1", "stage_ref": "s1"}}
            with self.assertRaises(api.InterfaceError) as error:
                api.lookup_invocation(request)
        self.assertEqual(error.exception.code, "BACKEND_JOB_REFERENCE_REQUIRED")

if __name__ == "__main__":
    unittest.main()
