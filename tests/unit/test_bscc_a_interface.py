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

    def test_authorization_must_bind_exact_digest_and_operation(self):
        package = {"package_sha256": "a"*64, "calculation_operation": "cp2k.geo_opt"}
        request = {"execution_authorization": {"authorization_ref": "approved-ref", "package_sha256": "b"*64,
                                               "calculation_operation": "cp2k.geo_opt"}}
        with self.assertRaises(api.InterfaceError) as error:
            api.verify_authorization(request, package)
        self.assertEqual(error.exception.code, "AUTHORIZATION_PACKAGE_MISMATCH")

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
