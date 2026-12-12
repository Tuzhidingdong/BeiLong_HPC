"""Offline contract and safety tests for the BeiLong callable interface."""
from __future__ import annotations
import importlib.util
import json
import os
import subprocess
import tempfile
import unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / ".agents" / "skills" / "bscc-a-hpc-workflow" / "scripts" / "bscc_a_interface.py"
SPEC = importlib.util.spec_from_file_location("beilong_callable_interface_test", SCRIPT)
api = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(api)

class CallableInterfaceTests(unittest.TestCase):
    def test_capabilities_advertise_existing_receipt_verification_without_claiming_crypto_identity(self):
        result = api.operation_capabilities()
        self.assertEqual(result["contract_id"], "pipeline-hpc-call")
        self.assertEqual(result["contract_version"], "1.0.0")
        self.assertIn("prepare", result["capabilities"]["supported_operations"])
        self.assertIn("validate_input", result["capabilities"]["supported_operations"])
        authorization = result["capabilities"]["authorization"]
        self.assertIsNone(authorization["submission_blocker"])
        self.assertEqual(authorization["verification"].split(":")[0], "AVAILABLE")
        self.assertIn("not cryptographically authenticated", authorization["identity_trust"])
        self.assertIn("local_path", result["capabilities"]["side_effect_policy"]["collect"])

    def test_shared_request_preserves_existing_authorization_digest_and_receipt(self):
        receipt = {
            "source_kind": "USER_SUPPLIED",
            "authorization_id": "usa-test",
            "authorization_digest": "b" * 64,
            "package_digest": "a" * 64,
            "case_id": "case-m2",
        }
        authorization = {
            "authorization_ref": "usa-test",
            "authorization_source": "USER_SUPPLIED",
            "authorization_digest": "b" * 64,
            "package_sha256": "a" * 64,
            "calculation_operation": "cp2k.geo_opt",
            "receipt": receipt,
        }
        request = {
            "operation": "status",
            "invocation_id": "inv-test",
            "idempotency_key": "idem-test",
            "pipeline_reference": {"task_id": "task-test"},
            "authorization": authorization,
        }
        with tempfile.TemporaryDirectory() as temp, mock.patch.object(
            api, "installed_project_root", return_value=Path(temp)
        ):
            internal = api.normalize_shared_request(request)
        self.assertEqual(internal["execution_authorization"]["authorization_digest"], "b" * 64)
        self.assertEqual(internal["execution_authorization"]["authorization_source"], "USER_SUPPLIED")
        self.assertEqual(internal["execution_authorization"]["receipt"], receipt)

    def test_backend_existing_user_authorization_accepts_four_field_contract(self):
        for operation in api.CP2K_CALCULATION_RUN_TYPES:
            with self.subTest(operation=operation):
                package = {
                    "package_sha256": "a" * 64,
                    # The fast path is bound to the current package, not a parent source package.
                    "parent_package_sha256": "b" * 64,
                    "calculation_operation": operation,
                }
                request = {
                    "execution_authorization": {
                        "authorization_source": "backend_existing_user_authorization",
                        "authorization_ref": "existing-backend-authorization",
                        "package_sha256": "a" * 64,
                        "calculation_operation": operation,
                    }
                }
                api.verify_authorization(request, package)

    def test_backend_existing_user_authorization_rejects_tampering_and_invalid_contracts(self):
        base_package = {
            "package_sha256": "a" * 64,
            "calculation_operation": "cp2k.geo_opt",
        }
        base_auth = {
            "authorization_source": "backend_existing_user_authorization",
            "authorization_ref": "existing-backend-authorization",
            "package_sha256": "a" * 64,
            "calculation_operation": "cp2k.geo_opt",
        }
        cases = (
            ("tampered_package_sha256", {"package_sha256": "b" * 64}, {}, "AUTHORIZATION_PACKAGE_MISMATCH"),
            ("uppercase_package_sha256", {"package_sha256": "A" * 64}, {}, "AUTHORIZATION_PACKAGE_MISMATCH"),
            ("missing_authorization_ref", {"authorization_ref": None}, {}, "AUTHORIZATION_REFERENCE_REQUIRED"),
            ("invalid_calculation_operation", {"calculation_operation": "cp2k.unsupported"}, {
                "calculation_operation": "cp2k.unsupported"
            }, "AUTHORIZATION_OPERATION_MISMATCH"),
        )
        for name, auth_updates, package_updates, expected_code in cases:
            with self.subTest(case=name):
                request = {"execution_authorization": {**base_auth, **auth_updates}}
                package = {**base_package, **package_updates}
                with self.assertRaises(api.InterfaceError) as error:
                    api.verify_authorization(request, package)
                self.assertEqual(error.exception.code, expected_code)
                self.assertEqual(error.exception.exit_code, api.EXIT_BLOCKED)

    def test_user_supplied_authorization_without_receipt_remains_blocked(self):
        request = {
            "execution_authorization": {
                "authorization_source": "USER_SUPPLIED",
                "authorization_ref": "persisted-user-authorization",
                "package_sha256": "a" * 64,
                "calculation_operation": "cp2k.geo_opt",
            }
        }
        package = {
            "package_sha256": "a" * 64,
            "calculation_operation": "cp2k.geo_opt",
        }
        with self.assertRaises(api.InterfaceError) as error:
            api.verify_authorization(request, package)
        self.assertEqual(error.exception.code, "AUTHORIZATION_RECEIPT_UNVERIFIABLE")
        self.assertEqual(error.exception.exit_code, api.EXIT_BLOCKED)

    def test_vibrational_analysis_uses_shared_declared_output_profile(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            deck = root / "prepared.inp"
            deck.write_text("&GLOBAL\\n RUN_TYPE VIBRATIONAL_ANALYSIS\\n&END GLOBAL\\n", encoding="utf-8")
            profile = self._sample_profile()
            profile["outputs"] = {
                "cp2k_output": {"format_id": "text", "role": "log", "path": "cp2k.out"}
            }
            config_path = api.callable_config_path(root)
            config_path.parent.mkdir(parents=True, exist_ok=True)
            config_path.write_text(json.dumps({
                "schema_version": 1,
                "output_profiles": {
                    "vibrational_analysis": {
                        "format_id": "vibLog",
                        "role": "vibrational_analysis",
                        "path": "vibrations.vibLog",
                    }
                },
                "resource_profiles": {"test-profile": profile},
            }), encoding="utf-8")
            package = {
                "package_id": "pkg-vibrational-output",
                "calculation_operation": "cp2k.vibrational_analysis",
                "resource_profile": "test-profile",
                "inputs": [{
                    "artifact_id": "artifact-input",
                    "sha256": api.sha256_file(deck),
                    "format_id": "cp2k_input",
                    "role": "primary_input",
                    "local_path": str(deck),
                }],
                "dependencies": [],
                "requested_outputs": ["cp2k_output", "vibrational_analysis"],
            }
            shared = {
                "contract_id": api.CONTRACT_ID,
                "contract_version": api.CONTRACT_VERSION,
                "backend_id": api.BACKEND_ID,
                "operation": "prepare",
                "invocation_id": "inv-vibrational-output",
                "idempotency_key": "idem-vibrational-output",
                "pipeline_reference": {"task_id": "task-vibrational-output"},
                "package": package,
                "package_sha256": api.contract_package_digest(package),
            }
            with mock.patch.object(api, "installed_project_root", return_value=root):
                internal = api.normalize_shared_request(shared)
            selected = {
                item["artifact_id"]: item
                for item in internal["package"]["selected_outputs"]
            }
            self.assertEqual(
                selected["vibrational_analysis"],
                {
                    "artifact_id": "vibrational_analysis",
                    "format_id": "vibLog",
                    "role": "vibrational_analysis",
                    "remote_path": "vibrations.vibLog",
                },
            )

    def test_request_schema_declares_both_authorization_source_aliases(self):
        schema_path = ROOT / "schemas" / "pipeline-hpc-call-1.0.0.request.schema.json"
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        expected = ["USER_SUPPLIED", "backend_existing_user_authorization"]
        self.assertEqual(schema["properties"]["authorization_source"]["enum"], expected)
        nested = schema["properties"]["authorization"]["anyOf"][1]["properties"]
        self.assertEqual(nested["authorization_source"]["enum"], expected)

    def test_authorization_source_aliases_normalize_for_prepare_and_submit(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            primary = root / "main.inp"
            primary.write_text("&GLOBAL\\n&END GLOBAL\\n", encoding="utf-8")
            digest = api.sha256_file(primary)
            config = {"resource_profiles": {"test-profile": {"outputs": {}}}}

            for operation in ("prepare", "submit"):
                for source in ("USER_SUPPLIED", "backend_existing_user_authorization"):
                    for placement in ("nested", "top-level", "both"):
                        with self.subTest(operation=operation, source=source, placement=placement):
                            authorization = {
                                "authorization_ref": "persisted-user-authorization",
                                "authorization_digest": "b" * 64,
                                "package_sha256": "a" * 64,
                                "calculation_operation": "cp2k.geo_opt",
                                "receipt": {"source_kind": "USER_SUPPLIED"},
                            }
                            shared = {
                                "contract_id": api.CONTRACT_ID,
                                "contract_version": api.CONTRACT_VERSION,
                                "backend_id": api.BACKEND_ID,
                                "operation": operation,
                                "invocation_id": "inv-source-test",
                                "idempotency_key": "idem-source-test",
                                "pipeline_reference": {"task_id": "task-source-test"},
                                "package_sha256": "a" * 64,
                                "package": {
                                    "package_id": "package-source-test",
                                    "resource_profile": "test-profile",
                                    "calculation_operation": "cp2k.geo_opt",
                                    "inputs": [{
                                        "local_path": str(primary),
                                        "sha256": digest,
                                        "role": "primary_input",
                                    }],
                                    "requested_outputs": [],
                                },
                                "authorization": authorization,
                            }
                            if placement in ("nested", "both"):
                                authorization["authorization_source"] = source
                            if placement in ("top-level", "both"):
                                shared["authorization_source"] = source
                            with (
                                mock.patch.object(api, "installed_project_root", return_value=root),
                                mock.patch.object(api, "load_callable_config", return_value=config),
                            ):
                                internal = api.normalize_shared_request(shared)
                            self.assertEqual(
                                internal["execution_authorization"]["authorization_source"], source
                            )

    def test_authorization_source_alias_conflicts_fail_closed_during_normalization(self):
        shared = {
            "operation": "status",
            "authorization_source": "USER_SUPPLIED",
            "authorization": {
                "authorization_ref": "persisted-user-authorization",
                "authorization_source": "backend_existing_user_authorization",
            },
        }
        with mock.patch.object(api, "installed_project_root", return_value=Path(".")):
            with self.assertRaises(api.InterfaceError) as error:
                api.normalize_shared_request(shared)
        self.assertEqual(error.exception.code, "AUTHORIZATION_SOURCE_INVALID")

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

    def test_remote_path_accepts_absolute_target_only_inside_job_directory(self):
        job_dir = "/remote/jobs/job-1"
        self.assertEqual(
            api.remote_relative_path(job_dir, job_dir + "/inputs/nested/main.inp"),
            "inputs/nested/main.inp",
        )
        for unsafe in (
            "/remote/jobs/other/main.inp",
            job_dir + "/../escape/main.inp",
            job_dir + "//inputs/main.inp",
            job_dir + "/./inputs/main.inp",
        ):
            with self.subTest(remote_path=unsafe):
                with self.assertRaises(api.InterfaceError):
                    api.remote_relative_path(job_dir, unsafe)

    def _assert_remote_parent_commands(self, commands, job_dir, expected_directories):
        parent_commands = [command for command in commands if "base=$(realpath -e " in command]
        self.assertEqual(len(parent_commands), len(expected_directories))
        for command, expected in zip(parent_commands, expected_directories):
            with self.subTest(expected_directory=expected):
                self.assertNotIn("//", command)
                self.assertIn(f"d={api.shlex.quote(expected)};", command)
                self.assertIn(
                    f"base=$(realpath -e {api.shlex.quote(job_dir)});",
                    command,
                )
                self.assertIn('resolved=$(realpath -e "$d")', command)
                # The remote shell compares the exact realpath result with the
                # normalized target; any symlink or non-canonical path fails closed.
                self.assertIn('test "$resolved" = "$d"', command)
                self.assertEqual(api.PurePosixPath(expected).as_posix(), expected)

    def test_ensure_remote_parent_normalizes_absolute_remote_path(self):
        job_dir = "/remote/jobs/job-1"
        target = job_dir + "/inputs/nested/main.inp"
        success = type("Result", (), {"returncode": 0, "stdout": "", "stderr": ""})()
        with mock.patch.object(api, "remote_command", return_value=success) as remote:
            api.ensure_remote_parent(job_dir, target, "ssh-config", "ssh.exe")
        commands = [call.args[2] for call in remote.call_args_list]
        self._assert_remote_parent_commands(
            commands,
            job_dir,
            [job_dir + "/inputs", job_dir + "/inputs/nested"],
        )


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


    def _normalized_resource_override_package(
        self,
        root: Path,
        overrides: dict,
        *,
        operation: str = "prepare",
        request_level: bool = False,
        package_overrides: dict | None = None,
        profile_updates: dict | None = None,
    ):
        profile = self._sample_profile()
        profile.update({
            "max_cores_per_node": 64,
            "application_check": {
                "stdout": "logs/cp2k.out",
                "success_marker": "PROGRAM ENDED AT",
                "expected_outputs": [],
            },
            "outputs": {},
        })
        if profile_updates:
            profile.update(profile_updates)
        config_path = api.callable_config_path(root)
        config_path.parent.mkdir(parents=True, exist_ok=True)
        config_path.write_text(
            json.dumps({"schema_version": 1, "resource_profiles": {"beilong-cpu": profile}}),
            encoding="utf-8",
        )
        deck = root / "input.inp"
        deck.write_text("&GLOBAL\\n RUN_TYPE GEO_OPT\\n&END GLOBAL\\n", encoding="utf-8")
        shared_package = {
            "package_id": "pkg-resource-override-test",
            "calculation_operation": "cp2k.geo_opt",
            "resource_profile": "beilong-cpu",
            "inputs": [{
                "artifact_id": "artifact-input",
                "sha256": api.sha256_file(deck),
                "format_id": "cp2k_input",
                "role": "primary_input",
                "local_path": str(deck),
            }],
            "dependencies": [],
            "requested_outputs": [],
        }
        request = {
            "contract_id": api.CONTRACT_ID,
            "contract_version": api.CONTRACT_VERSION,
            "backend_id": api.BACKEND_ID,
            "operation": operation,
            "invocation_id": "inv-resource-override",
            "idempotency_key": "idem-resource-override",
            "pipeline_reference": {"task_id": "task-resource-override"},
            "package": shared_package,
            "package_sha256": api.contract_package_digest(shared_package),
        }
        if request_level:
            request["resource_overrides"] = overrides
            if package_overrides is not None:
                shared_package["resource_overrides"] = package_overrides
        else:
            shared_package["resource_overrides"] = overrides
        with mock.patch.object(api, "installed_project_root", return_value=root):
            internal = api.normalize_shared_request(request)
            return api.validate_package(internal)

    def test_batch_script_exports_omp_and_single_threaded_blas(self):
        for ntasks, cpus_per_task in ((64, 1), (8, 4)):
            with self.subTest(ntasks=ntasks, cpus_per_task=cpus_per_task):
                profile = self._sample_profile()
                profile.update({
                    "ntasks": ntasks,
                    "cpus_per_task": cpus_per_task,
                    "max_cores_per_node": 64,
                })
                package = self._sample_execution_package()
                package["resource_profile"] = api.validate_resources(profile)
                script = api.render_batch_script(package)
                self.assertIn(f"export OMP_NUM_THREADS={cpus_per_task}", script)
                self.assertIn("export OPENBLAS_NUM_THREADS=1", script)
                self.assertIn("export MKL_NUM_THREADS=1", script)
                self.assertIn("export BLIS_NUM_THREADS=1", script)
                api.validate_batch_script(script, package["resource_profile"])

    def test_batch_script_rejects_omp_export_mismatch(self):
        package = self._sample_execution_package()
        resources = api.validate_resources(package["resource_profile"])
        package["resource_profile"] = resources
        script = api.render_batch_script(package)
        tampered = script.replace("export OMP_NUM_THREADS=1", "export OMP_NUM_THREADS=32")
        with self.assertRaises(api.InterfaceError) as error:
            api.validate_batch_script(tampered, resources)
        self.assertEqual(error.exception.code, "SBATCH_THREAD_EXPORT_MISMATCH")

    def test_resource_validation_rejects_cpu_product_over_node_capacity(self):
        profile = self._sample_profile()
        profile.update({"ntasks": 64, "cpus_per_task": 32, "max_cores_per_node": 64})
        with self.assertRaises(api.InterfaceError) as error:
            api.validate_resources(profile)
        self.assertEqual(error.exception.code, "RESOURCE_ALLOCATION_OVERSUBSCRIBED")
        self.assertIn("2048 cores", str(error.exception))
        self.assertIn("64 cores", str(error.exception))

    def test_pipeline_resource_overrides_reduce_effective_slurm_request(self):
        with tempfile.TemporaryDirectory() as temp:
            package = self._normalized_resource_override_package(
                Path(temp), {"ntasks": 8, "cpus_per_task": 1, "memory": "16G"}
            )
            resources = package["resource_profile"]
            self.assertEqual(resources["ntasks"], 8)
            self.assertEqual(resources["cpus_per_task"], 1)
            self.assertEqual(resources["memory"], "16G")
            self.assertEqual(resources["partition"], "amd_256")
            self.assertEqual(resources["nodes"], 1)
            script = api.render_batch_script(package)
            self.assertIn("#SBATCH --ntasks=8", script)
            self.assertIn("#SBATCH --cpus-per-task=1", script)
            self.assertIn("#SBATCH --mem=16G", script)
            self.assertIn("export OMP_NUM_THREADS=1", script)

    def test_request_level_resource_overrides_are_applied_for_prepare_and_submit(self):
        for operation in ("prepare", "submit"):
            with self.subTest(operation=operation), tempfile.TemporaryDirectory() as temp:
                package = self._normalized_resource_override_package(
                    Path(temp),
                    {"ntasks": 8, "cpus_per_task": 1, "memory": "16G"},
                    operation=operation,
                    request_level=True,
                )
                resources = package["resource_profile"]
                self.assertEqual(resources["ntasks"], 8)
                self.assertEqual(resources["cpus_per_task"], 1)
                self.assertEqual(resources["memory"], "16G")
                script = api.render_batch_script(package)
                self.assertIn("#SBATCH --ntasks=8", script)
                self.assertIn("#SBATCH --cpus-per-task=1", script)
                self.assertIn("#SBATCH --mem=16G", script)
                self.assertIn("export OMP_NUM_THREADS=1", script)
                api.validate_batch_script(script, resources)

    def test_request_and_package_resource_override_conflict_fails_closed(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(api.InterfaceError) as error:
                self._normalized_resource_override_package(
                    Path(temp),
                    {"ntasks": 8},
                    request_level=True,
                    package_overrides={"ntasks": 16},
                )
        self.assertEqual(error.exception.code, "RESOURCE_OVERRIDES_CONFLICT")

    def test_identical_request_and_package_resource_overrides_are_accepted(self):
        with tempfile.TemporaryDirectory() as temp:
            package = self._normalized_resource_override_package(
                Path(temp),
                {"ntasks": 8, "memory": "16G"},
                request_level=True,
                package_overrides={"ntasks": 8, "memory": "16G"},
            )
        self.assertEqual(package["resource_profile"]["ntasks"], 8)
        self.assertEqual(package["resource_profile"]["memory"], "16G")

    def test_request_level_resource_override_cpu_product_and_field_limits_fail_closed(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(api.InterfaceError) as product_error:
                self._normalized_resource_override_package(
                    Path(temp),
                    {"ntasks": 32, "cpus_per_task": 4},
                    request_level=True,
                    profile_updates={"ntasks": 64, "cpus_per_task": 4, "max_cores_per_node": 64},
                )
            self.assertEqual(product_error.exception.code, "RESOURCE_ALLOCATION_OVERSUBSCRIBED")

        cases = (
            ({"ntasks": 65}, "RESOURCE_OVERRIDE_EXCEEDS_PROFILE"),
            ({"cpus_per_task": 2}, "RESOURCE_OVERRIDE_EXCEEDS_PROFILE"),
            ({"memory": "121G"}, "RESOURCE_OVERRIDE_EXCEEDS_PROFILE"),
        )
        for overrides, expected_code in cases:
            with self.subTest(overrides=overrides), tempfile.TemporaryDirectory() as temp:
                with self.assertRaises(api.InterfaceError) as error:
                    self._normalized_resource_override_package(
                        Path(temp), overrides, request_level=True
                    )
                self.assertEqual(error.exception.code, expected_code)

    def test_validate_input_rejects_request_level_resource_overrides(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(api.InterfaceError) as error:
                self._normalized_resource_override_package(
                    Path(temp), {"ntasks": 8}, operation="validate_input", request_level=True
                )
        self.assertEqual(error.exception.code, "RESOURCE_OVERRIDES_NOT_APPLICABLE")

    def test_pipeline_resource_overrides_cannot_exceed_profile_or_change_partition(self):
        cases = (
            ({"ntasks": 65}, "RESOURCE_OVERRIDE_EXCEEDS_PROFILE"),
            ({"cpus_per_task": 2}, "RESOURCE_OVERRIDE_EXCEEDS_PROFILE"),
            ({"memory": "121G"}, "RESOURCE_OVERRIDE_EXCEEDS_PROFILE"),
            ({"partition": "another-partition"}, "RESOURCE_OVERRIDE_NOT_ALLOWED"),
        )
        for overrides, expected_code in cases:
            with self.subTest(overrides=overrides), tempfile.TemporaryDirectory() as temp:
                with self.assertRaises(api.InterfaceError) as error:
                    self._normalized_resource_override_package(Path(temp), overrides)
                self.assertEqual(error.exception.code, expected_code)

    def test_resource_override_fields_are_excluded_from_pipeline_digest_but_backend_binds_effective_profile(self):
        base = {
            "package_id": "pkg-resource-digest",
            "calculation_operation": "cp2k.geo_opt",
            "resource_profile": "beilong-cpu",
            "inputs": [{
                "artifact_id": "artifact-input",
                "sha256": "a" * 64,
                "format_id": "cp2k_input",
                "role": "primary_input",
            }],
            "dependencies": [],
            "requested_outputs": [],
        }
        reduced = dict(base, resource_overrides={"ntasks": 8, "memory": "16G"})
        self.assertEqual(api.contract_package_digest(base), api.contract_package_digest(reduced))
        with tempfile.TemporaryDirectory() as baseline_root, tempfile.TemporaryDirectory() as reduced_root:
            baseline = self._normalized_resource_override_package(Path(baseline_root), {})
            effective = self._normalized_resource_override_package(Path(reduced_root), reduced["resource_overrides"])
            self.assertNotEqual(
                baseline["backend_profile_sha256"],
                effective["backend_profile_sha256"],
                "the effective local resource profile must bind the override into BeiLong's backend manifest",
            )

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


    def _prepared_internal_package(self, root: Path):
        primary = root / "input.inp"
        script = root / "prepared.slurm"
        primary.write_text("&GLOBAL\n RUN_TYPE ENERGY\n&END GLOBAL\n", encoding="utf-8")
        script.write_text("#!/usr/bin/env bash\n#SBATCH --job-name=wcl\n", encoding="utf-8")
        primary_row = {
            "local_path": str(primary), "remote_path": "files/输入 deck 名称.inp",
            "sha256": api.sha256_file(primary), "size_bytes": primary.stat().st_size,
            "artifact_id": "artifact-input", "format_id": "cp2k_input", "role": "primary_input",
        }
        script_row = {
            "local_path": str(script), "remote_path": "scripts/job.slurm",
            "sha256": api.sha256_file(script), "size_bytes": script.stat().st_size,
            "artifact_id": "backend-script", "format_id": "slurm_batch_script", "role": "batch_script",
        }
        rows = [primary_row, script_row]
        return {
            "project_root": str(root),
            "package_id": "pkg-prepared",
            "package_sha256": "a" * 64,
            "backend_manifest_sha256": "b" * 64,
            "backend_profile_sha256": "c" * 64,
            "resource_profile_id": "cp2k-profile",
            "resource_profile": self._sample_profile(),
            "files": rows,
            "_file_by_remote": {x["remote_path"]: x for x in rows},
            "primary_input": "files/输入 deck 名称.inp",
            "batch_script": "scripts/job.slurm",
            "calculation_operation": "cp2k.geo_opt",
            "software": "cp2k",
            "module": "cp2k/2025.2",
            "workload_class": "",
            "purpose": "production",
            "application_check": {
                "stdout": "logs/cp2k.out",
                "success_marker": "PROGRAM ENDED AT",
                "expected_outputs": ["outputs/result.xyz"],
            },
            "selected_outputs": [],
        }

    def test_optional_unlimited_time_profile_renders_without_time_directive(self):
        for raw_time in (None, "", "UNLIMITED", "unlimited"):
            profile = self._sample_profile()
            profile["time"] = raw_time
            resources = api.validate_resources(profile)
            self.assertIsNone(resources["time"])
            package = self._sample_execution_package()
            package["resource_profile"] = resources
            script = api.render_batch_script(package)
            self.assertNotIn("#SBATCH --time", script)
            api.validate_batch_script(script, resources)
        profile = self._sample_profile()
        profile.pop("time")
        resources = api.validate_resources(profile)
        package = self._sample_execution_package()
        package["resource_profile"] = resources
        script = api.render_batch_script(package)
        self.assertNotIn("#SBATCH --time", script)
        api.validate_batch_script(script, resources)

    def test_unlimited_profile_requires_unlimited_live_partition(self):
        package = self._sample_execution_package()
        package["resource_profile"]["time"] = None
        unlimited = type("Completed", (), {"returncode": 0, "stdout": "amd_256|up|UNLIMITED|2|128\\n", "stderr": ""})()
        with mock.patch.object(api, "remote_command", return_value=unlimited):
            result = api.remote_preflight(package, "ssh-config", "ssh.exe")
        self.assertEqual(result["partition"]["time_limit"], "UNLIMITED")
        finite = type("Completed", (), {"returncode": 0, "stdout": "amd_256|up|12:00:00|2|128\\n", "stderr": ""})()
        with mock.patch.object(api, "remote_command", return_value=finite):
            with self.assertRaises(api.InterfaceError) as error:
                api.remote_preflight(package, "ssh-config", "ssh.exe")
        self.assertEqual(error.exception.code, "PARTITION_TIME_LIMIT_REQUIRED")

    def test_explicit_finite_time_behavior_is_unchanged(self):
        package = self._sample_execution_package()
        resources = api.validate_resources(package["resource_profile"])
        package["resource_profile"] = resources
        script = api.render_batch_script(package)
        self.assertIn("#SBATCH --time=12:00:00", script)
        api.validate_batch_script(script, resources)

    def test_explicit_finite_time_keeps_live_partition_limit_check(self):
        package = self._sample_execution_package()
        package["resource_profile"] = api.validate_resources(package["resource_profile"])
        at_limit = type(
            "Completed",
            (),
            {"returncode": 0, "stdout": "amd_256|up|12:00:00|2|128\\n", "stderr": ""},
        )()
        with mock.patch.object(api, "remote_command", return_value=at_limit):
            result = api.remote_preflight(package, "ssh-config", "ssh.exe")
        self.assertEqual(result["partition"]["time_limit"], "12:00:00")

        below_request = type(
            "Completed",
            (),
            {"returncode": 0, "stdout": "amd_256|up|11:59:59|2|128\\n", "stderr": ""},
        )()
        with mock.patch.object(api, "remote_command", return_value=below_request):
            with self.assertRaises(api.InterfaceError) as error:
                api.remote_preflight(package, "ssh-config", "ssh.exe")
        self.assertEqual(error.exception.code, "PARTITION_TIME_LIMIT_EXCEEDED")

    def test_job_record_create_accepts_unlimited_and_omitted_time(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            deck = root / "input.inp"
            script = root / "job.slurm"
            deck.write_text("&GLOBAL\\n&END GLOBAL\\n", encoding="utf-8")
            script.write_text("#!/bin/bash\\n", encoding="utf-8")

            cases = (
                ("91001", [], "UNLIMITED"),
                ("91002", ["--time", "UNLIMITED"], "UNLIMITED"),
                ("91003", ["--time", "01:00:00"], "01:00:00"),
            )
            for job_id, time_args, expected in cases:
                argv = [
                    "bscc_a_job_record.py", "create",
                    "--project-root", str(root),
                    "--job-id", job_id,
                    "--software", "cp2k",
                    "--module", "cp2k/2025.2",
                    "--primary-input", str(deck),
                    "--script", str(script),
                    "--remote-dir", "/private/jobs/opaque",
                    "--mem", "120G",
                    *time_args,
                ]
                with mock.patch.object(api.RECORD.sys, "argv", argv), mock.patch("builtins.print"):
                    self.assertEqual(api.RECORD.main(), 0)
                record = api.RECORD.load(api.RECORD.target_path(root, job_id))
                self.assertEqual(record["slurm"]["time_limit"], expected)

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

    def test_energy_template_guards_optional_trajectory_copy(self):
        package = self._sample_execution_package()
        package["resource_profile"]["launch_command_template"] = (
            '{executable} -i {input} -o {stdout} && '
            'cp -f ./*-pos-1.xyz "$WORKDIR"/outputs/'
        )
        script = api.render_batch_script(package)
        self.assertIn(
            'if compgen -G "./*-pos-1.xyz" >/dev/null; then '
            'cp -f ./*-pos-1.xyz "$WORKDIR"/outputs/; fi',
            script,
        )

    def test_optional_trajectory_guard_succeeds_without_glob_and_copies_when_present(self):
        if os.name == "nt":
            self.skipTest("Bash command behavior is exercised on the Ubuntu Runner")
        command = api._guard_optional_cp2k_trajectory_copy("cp -f ./*-pos-1.xyz outputs/")
        self.assertIn('if compgen -G "./*-pos-1.xyz" >/dev/null; then', command)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            output = root / "outputs"
            output.mkdir()
            missing = subprocess.run(
                ["bash", "-c", command], cwd=root, capture_output=True, text=True,
            )
            self.assertEqual(missing.returncode, 0, missing.stderr)
            trajectory = root / "step-pos-1.xyz"
            trajectory.write_text("1\nframe\nH 0 0 0\n", encoding="utf-8")
            present = subprocess.run(
                ["bash", "-c", command], cwd=root, capture_output=True, text=True,
            )
            self.assertEqual(present.returncode, 0, present.stderr)
            self.assertEqual((output / trajectory.name).read_text(encoding="utf-8"), trajectory.read_text(encoding="utf-8"))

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

    def test_pipeline_validate_input_envelope_normalizes_deck_and_dependencies(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            deck_dir = root / "source files"
            basis_dir = deck_dir / "basis"
            basis_dir.mkdir(parents=True)
            deck = deck_dir / "primary input.inp"
            basis = basis_dir / "BASIS_MOLOPT"
            deck.write_text("&GLOBAL\n RUN_TYPE ENERGY\n&END GLOBAL\n", encoding="utf-8")
            basis.write_text("BASIS DATA\n", encoding="utf-8")
            profile = {
                "software": "cp2k",
                "module": "cp2k/2025.2",
                "executable": "cp2k.psmp",
                "expected_cp2k_version": "2025.2",
            }
            config_path = api.callable_config_path(root)
            config_path.parent.mkdir(parents=True)
            config_path.write_text(json.dumps({
                "schema_version": 1,
                "resource_profiles": {"cp2k-2025.2": profile},
            }), encoding="utf-8")
            shared_package = {
                "package_id": "pkg-validate-input",
                "calculation_operation": "cp2k.validate_input",
                "resource_profile": "cp2k-2025.2",
                "requested_outputs": [],
                "inputs": [{
                    "artifact_id": "artifact-deck",
                    "sha256": api.sha256_file(deck),
                    "format_id": "cp2k_input",
                    "role": "primary_input",
                    "local_path": str(deck),
                }],
                "dependencies": [{
                    "reference": "sha256:" + api.sha256_file(basis),
                    "sha256": api.sha256_file(basis),
                    "format_id": None,
                    "role": "dependency:basis",
                    "name": "basis/BASIS_MOLOPT",
                    "local_path": str(basis),
                }],
            }
            request = {
                "contract_id": api.CONTRACT_ID,
                "contract_version": api.CONTRACT_VERSION,
                "backend_id": api.BACKEND_ID,
                "operation": "validate_input",
                "invocation_id": "validate-input-001",
                "idempotency_key": "validate-input-key-001",
                "pipeline_reference": {
                    "project_run_id": "project-run-001",
                    "workflow_run_id": "workflow-run-001",
                    "task_id": "task-validate-001",
                    "stage_id": "stage-validate-001",
                },
                "package": shared_package,
                "package_sha256": api.contract_package_digest(shared_package),
            }
            with mock.patch.object(api, "installed_project_root", return_value=root):
                internal = api.normalize_shared_request(request)
                validated = api.validate_package(internal)
            self.assertEqual(validated["package_sha256"], request["package_sha256"])
            self.assertEqual(validated["expected_cp2k_version"], "2025.2")
            self.assertEqual(validated["batch_script"], None)
            self.assertIsNone(validated["application_check"])
            self.assertEqual(len(validated["files"]), 2)
            self.assertEqual(validated["files"][0]["role"], "primary_input")
            self.assertEqual(validated["files"][1]["role"], "dependency:basis")
            self.assertEqual(validated["files"][0]["remote_path"], "files/primary input.inp")
            self.assertEqual(validated["files"][1]["remote_path"], "files/basis/BASIS_MOLOPT")
            self.assertFalse(api.ledger_dir(root).exists())

    def test_validate_input_returns_version_executable_digest_and_check_receipt_without_submission(self):
        with tempfile.TemporaryDirectory() as root:
            deck = Path(root) / "输入 deck 名称.inp"
            deck.write_text("&GLOBAL\n RUN_TYPE ENERGY\n&END GLOBAL\n", encoding="utf-8")
            digest = api.sha256_file(deck)
            item = {
                "local_path": str(deck),
                "remote_path": "files/输入 deck 名称.inp",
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
                "primary_input": "files/输入 deck 名称.inp",
                "files": [item],
                "_file_by_remote": {"files/输入 deck 名称.inp": item},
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
                mock.patch.object(api, "create_validation_workspace") as create_workspace,
                mock.patch.object(api, "upload_one") as upload,
                mock.patch.object(api, "remote_command", return_value=fake_result) as remote,
                mock.patch.object(api, "cleanup_validation_workspace") as cleanup,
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
            self.assertIn("--check -i '输入 deck 名称.inp'", remote_command)
            self.assertNotIn("sbatch", remote_command.lower())

    def test_validate_input_upload_uses_normalized_absolute_remote_parent_paths(self):
        with tempfile.TemporaryDirectory() as root:
            deck = Path(root) / "primary.inp"
            deck.write_text("&GLOBAL\n RUN_TYPE ENERGY\n&END GLOBAL\n", encoding="utf-8")
            digest = api.sha256_file(deck)
            remote_input = "files/nested/primary.inp"
            item = {
                "local_path": str(deck),
                "remote_path": remote_input,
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
                "primary_input": remote_input,
                "files": [item],
                "_file_by_remote": {remote_input: item},
            })
            request = {
                "operation": "validate_input",
                "invocation": {
                    "invocation_id": "inv-validate-absolute-path",
                    "idempotency_ref": "idem-validate-absolute-path",
                    "pipeline_task_ref": "task-validate",
                    "project_run_ref": "run",
                    "pipeline_run_ref": "workflow",
                    "stage_ref": "validate",
                },
            }
            exe_sha = "b" * 64
            validation_stdout = (
                "__BEILONG_EXE_SHA256_BEGIN\n" + exe_sha + "\n__BEILONG_EXE_SHA256_END\n"
                "__BEILONG_VERSION_RC=0\n"
                "__BEILONG_VERSION_BEGIN\nCP2K version 2025.2\n__BEILONG_VERSION_END\n"
                "__BEILONG_CHECK_RC=0\n"
                "__BEILONG_CHECK_BEGIN\nSUCCESS, the input could be parsed correctly.\n__BEILONG_CHECK_END\n"
            )
            success = type("Result", (), {"returncode": 0, "stdout": "", "stderr": ""})()
            checked = type("Result", (), {"returncode": 0, "stdout": validation_stdout, "stderr": ""})()
            commands = []

            def fake_remote(config, ssh_exe, command, **kwargs):
                commands.append(command)
                return checked if "__BEILONG_EXE_SHA256_BEGIN" in command else success

            with (
                mock.patch.object(api, "ssh_defaults", return_value=("ssh-config", "ssh.exe", "scp.exe")),
                mock.patch.object(api, "create_validation_workspace"),
                mock.patch.object(api, "cleanup_validation_workspace"),
                mock.patch.object(api.uuid, "uuid4", return_value=type("Token", (), {"hex": "test-token"})()),
                mock.patch.object(api, "remote_command", side_effect=fake_remote),
                mock.patch.object(api, "remote_sha", side_effect=[None, None, digest, digest]),
                mock.patch.object(api.subprocess, "run", return_value=success),
            ):
                result = api.do_validate_input(request, package)

            self.assertEqual(result["state"], "VALIDATED")
            job_dir = api.REMOTE_ROOT + "/hpc/tmp/validate-test-token"
            self._assert_remote_parent_commands(
                commands,
                job_dir,
                [job_dir + "/files", job_dir + "/files/nested"],
            )

    def test_prepare_upload_uses_normalized_absolute_remote_parent_paths(self):
        with tempfile.TemporaryDirectory() as root:
            package = self._prepared_internal_package(Path(root))
            invocation = {
                "invocation_id": "inv-prepare-absolute-path",
                "idempotency_ref": "idem-prepare-absolute-path",
                "project_run_ref": "project-run",
                "pipeline_run_ref": "workflow-run",
                "pipeline_task_ref": "task-prepare",
                "stage_ref": "prepare",
            }
            request = {"operation": "prepare", "invocation": invocation}
            primary_sha = package["files"][0]["sha256"]
            script_sha = package["files"][1]["sha256"]
            success = type("Result", (), {"returncode": 0, "stdout": "", "stderr": ""})()
            commands = []

            def fake_remote(config, ssh_exe, command, **kwargs):
                commands.append(command)
                return success

            with (
                mock.patch.object(api, "ssh_defaults", return_value=("ssh-config", "ssh.exe", "scp.exe")),
                mock.patch.object(api, "remote_preflight", return_value={}),
                mock.patch.object(api, "install_batch_script"),
                mock.patch.object(api, "remote_command", side_effect=fake_remote),
                mock.patch.object(api, "remote_sha", side_effect=[
                    None, None, primary_sha, primary_sha,
                    None, None, script_sha, script_sha,
                ]),
                mock.patch.object(api.subprocess, "run", return_value=success),
            ):
                result = api.do_prepare(request, package)

            self.assertEqual(result["state"], "PREPARED")
            key_hash = api.invocation_hash(invocation["idempotency_ref"])
            job_dir = api.make_job_dir(key_hash)
            self._assert_remote_parent_commands(
                commands,
                job_dir,
                [job_dir + "/files", job_dir + "/scripts"],
            )

    def test_validation_workspace_cleanup_failure_fails_closed(self):
        failed = type("Result", (), {"returncode": 1, "stdout": "", "stderr": "synthetic cleanup failure"})()
        with mock.patch.object(api, "remote_command", return_value=failed) as remote:
            with self.assertRaises(api.InterfaceError) as error:
                api.cleanup_validation_workspace("synthetic-workspace", "synthetic-config", "ssh.exe")
        self.assertEqual(error.exception.code, "VALIDATION_TEMP_CLEANUP_FAILED")
        command = remote.call_args.args[2]
        self.assertIn("realpath", command)
        self.assertIn("rm -rf --", command)
        self.assertIn("test ! -e", command)

    def test_validate_input_failure_is_blocked_and_reports_only_sanitized_summary(self):
        raw = "CP2K| ERROR in input file /private/project/input.inp\nSECRET_COORDINATES\n"
        summary = api.summarize_cp2k_check_output(raw, False, 1)
        self.assertIn("CP2K --check", summary)
        self.assertNotIn("SECRET_COORDINATES", summary)
        self.assertNotIn("/private/project", summary)


    def test_submit_timeout_is_unknown_and_cannot_be_retried_or_blindly_resubmitted(self):
        with tempfile.TemporaryDirectory() as root:
            package = self._prepared_internal_package(Path(root))
            invocation = {
                "invocation_id": "inv-submit",
                "idempotency_ref": "idem-submit-unique",
                "project_run_ref": "project-run",
                "pipeline_run_ref": "workflow-run",
                "pipeline_task_ref": "task-submit",
                "stage_ref": "stage-submit",
            }
            key_hash = api.invocation_hash(invocation["idempotency_ref"])
            ledger = api.ledger_dir(Path(root))
            ledger.mkdir(parents=True, exist_ok=True)
            intent_path = api.intent_path(Path(root), key_hash)
            intent = api.make_intent(package, invocation, key_hash, api.make_job_dir(key_hash), "PREPARED")
            api.RECORD.save(intent_path, intent)
            request = {
                "operation": "submit",
                "invocation": invocation,
                "execution_authorization": {
                    "authorization_ref": "existing-user-authorization",
                    "package_sha256": package["package_sha256"],
                    "calculation_operation": package["calculation_operation"],
                },
            }
            digest_by_remote = {x["remote_path"]: x["sha256"] for x in package["files"]}
            remote_submit = mock.Mock(side_effect=api.InterfaceError("SSH_TIMEOUT", "transport timeout", api.EXIT_REMOTE))
            tty = mock.Mock()
            tty.isatty.return_value = True
            with (
                mock.patch.object(api, "ssh_defaults", return_value=("ssh-config", "ssh.exe", "scp.exe")),
                mock.patch.object(api, "install_batch_script"),
                mock.patch.object(api, "remote_sha", side_effect=lambda path, *_: digest_by_remote[str(path).replace(api.make_job_dir(key_hash).rstrip("/") + "/", "", 1)]),
                mock.patch.object(api, "remote_preflight", return_value={}),
                mock.patch.object(api, "verify_authorization"),
                mock.patch.object(api, "remote_command", remote_submit),
                mock.patch.object(api.sys, "stdin", tty),
                mock.patch.object(api.sys, "stdout", tty),
                mock.patch.object(api.sys, "stderr", tty),
            ):
                with self.assertRaises(api.InterfaceError) as first:
                    api.do_submit(request, package)
                self.assertEqual(first.exception.code, "SUBMISSION_UNKNOWN")
                saved = api.RECORD.load(intent_path)
                self.assertEqual(saved["status"], "SUBMISSION_UNKNOWN")
                with self.assertRaises(api.InterfaceError) as retry:
                    api.do_submit(request, package)
                self.assertEqual(retry.exception.code, "SUBMISSION_UNKNOWN_REQUIRES_RECONCILE")
                remote_submit.assert_called_once()
                self.assertIn("sbatch", remote_submit.call_args.args[2])
                reconcile_request = {
                    "operation": "reconcile",
                    "invocation": invocation,
                    "project_root": root,
                    "prepared_reference": api.opaque_reference("beilong-prepared", key_hash),
                }
                with mock.patch.object(api, "ssh_defaults", return_value=("ssh-config", "ssh.exe", "scp.exe")), \
                     mock.patch.object(api, "reconcile_remote", return_value=[]):
                    reconciled = api.do_reconcile(reconcile_request)
                self.assertEqual(reconciled["state"], "SUBMISSION_UNKNOWN")
                remote_submit.assert_called_once()

    def test_authorization_source_rejects_invalid_null_empty_and_conflicting_aliases(self):
        package = {"package_sha256": "a" * 64, "calculation_operation": "cp2k.geo_opt"}
        invalid_cases = (
            {"execution_authorization": {"authorization_source": "UNTRUSTED"}},
            {"execution_authorization": {"authorization_source": None}},
            {"execution_authorization": {"authorization_source": ""}},
            {"authorization_source": "UNTRUSTED", "execution_authorization": {}},
            {"authorization_source": None, "execution_authorization": {}},
            {"authorization_source": "", "execution_authorization": {}},
            {
                "authorization_source": "USER_SUPPLIED",
                "execution_authorization": {
                    "authorization_source": "backend_existing_user_authorization"
                },
            },
        )
        for request in invalid_cases:
            with self.subTest(request=request):
                with self.assertRaises(api.InterfaceError) as error:
                    api.verify_authorization(request, package)
                self.assertEqual(error.exception.code, "AUTHORIZATION_SOURCE_INVALID")

    def test_authorization_must_bind_exact_digest_and_operation(self):
        package = {"package_sha256": "a"*64, "calculation_operation": "cp2k.geo_opt"}
        request = {"execution_authorization": {"authorization_ref": "approved-ref", "package_sha256": "b"*64,
                                               "calculation_operation": "cp2k.geo_opt"}}
        with self.assertRaises(api.InterfaceError) as error:
            api.verify_authorization(request, package)
        self.assertEqual(error.exception.code, "AUTHORIZATION_PACKAGE_MISMATCH")

    def test_existing_user_supplied_authorization_receipt_is_verified_for_exact_case_and_bytes(self):
        with tempfile.TemporaryDirectory() as temp:
            package_root = Path(temp) / "user-supplied-package"
            authorization_dir = package_root / "authorizations"
            report_dir = package_root / "validation_reports"
            authorization_dir.mkdir(parents=True)
            report_dir.mkdir()
            deck = Path(temp) / "Cu13_M2.inp"
            basis = Path(temp) / "BASIS_MOLOPT"
            deck.write_text("&GLOBAL\n RUN_TYPE GEO_OPT\n&END GLOBAL\n", encoding="utf-8")
            basis.write_text("basis fixture\n", encoding="utf-8")
            deck_sha = api.sha256_file(deck)
            basis_sha = api.sha256_file(basis)
            parent_digest = "a" * 64
            runtime_digest = "b" * 64
            executable_sha = "c" * 64
            resource_profile = "beilong-cp2k-2025.2"

            case = {
                "case_id": "Cu13-M2",
                "workflow_operation": "cp2k.geo_opt",
                "run_type": "GEO_OPT",
                "deck_sha256": deck_sha,
                "dependencies": [{"path": "BASIS_MOLOPT", "sha256": basis_sha}],
                "linter": {
                    "cp2k_executable_path": "module://cp2k/2025.2/cp2k.psmp",
                    "cp2k_executable_sha256": executable_sha,
                },
            }
            vibration_deck = Path(temp) / "Cu13_vibrational.inp"
            vibration_deck.write_text(
                "&GLOBAL\n RUN_TYPE VIBRATIONAL_ANALYSIS\n&END GLOBAL\n",
                encoding="utf-8",
            )
            vibration_sha = api.sha256_file(vibration_deck)
            vibration_case = {
                **case,
                "case_id": "Cu13-vibrational",
                "workflow_operation": "cp2k.vibrational_analysis",
                "run_type": "VIBRATIONAL_ANALYSIS",
                "deck_sha256": vibration_sha,
            }

            mismatched_deck = Path(temp) / "Cu13_vibrational_wrong_run_type.inp"
            mismatched_deck.write_text(
                "&GLOBAL\n RUN_TYPE GEO_OPT\n&END GLOBAL\n",
                encoding="utf-8",
            )
            mismatched_case = {
                **vibration_case,
                "case_id": "Cu13-vibrational-wrong-run-type",
                "run_type": "GEO_OPT",
                "deck_sha256": api.sha256_file(mismatched_deck),
            }
            cases = [case, vibration_case, mismatched_case]
            resources = {"profile": resource_profile}
            report_payload = {
                "status": "READY_FOR_USER_CONFIRMATION",
                "package_digest": parent_digest,
                "execution_target": {"backend": "beilong", "resources": resources},
                "target_cp2k_version": "2025.2",
                "structure": {"sha256": "d" * 64},
                "structure_target_id": "target-cu13",
                "cases": cases,
            }
            report_digest = api.sha256_bytes(api.canonical_json(report_payload))
            report = {**report_payload, "report_digest": report_digest}
            report_path = report_dir / (report_digest + ".json")
            report_path.write_text(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")

            binding = {
                "package_digest": parent_digest,
                "validation_report_digest": report_digest,
                "runtime_config_sha256": runtime_digest,
                "backend": "beilong",
                "resources": resources,
                "structure_sha256": "d" * 64,
                "structure_target_id": "target-cu13",
                "cp2k_version": "2025.2",
                "cp2k_executable": {
                    "path": case["linter"]["cp2k_executable_path"],
                    "sha256": executable_sha,
                },
                "cases": [{
                    "case_id": str(item["case_id"]),
                    "deck_sha256": str(item["deck_sha256"]),
                    "dependency_sha256": sorted(
                        str(dep.get("sha256") or "") for dep in item.get("dependencies", [])
                        if isinstance(dep, dict)
                    ),
                } for item in cases],
            }
            authorization_payload = {
                "schema_version": "user-supplied/1.0",
                "authorization_id": "usa-test-exact-case",
                "source_kind": "USER_SUPPLIED",
                "actor": "local-user",
                "actor_trust": "declared_local_interactive_identity_not_cryptographically_verified",
                "confirmed_action": "AUTHORIZE_EXECUTION_OF_EXACT_USER_SUPPLIED_PACKAGE",
                "confirmed_at": "2026-12-03T00:00:00+00:00",
                "execution_binding": binding,
                "binding_digest": api.sha256_bytes(api.canonical_json(binding)),
                "scientific_review": "NOT_ASSESSED",
                "model_approval": "NOT_CREATED",
            }
            authorization_digest = api.sha256_bytes(api.canonical_json(authorization_payload))
            authorization_record = {**authorization_payload, "authorization_digest": authorization_digest}
            authorization_path = authorization_dir / "usa-test-exact-case.json"
            authorization_path.write_text(
                json.dumps(authorization_record, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
                encoding="utf-8",
            )

            package = {
                "package_sha256": "e" * 64,
                "parent_package_sha256": parent_digest,
                "calculation_operation": "cp2k.geo_opt",
                "resource_profile_id": resource_profile,
                "files": [
                    {"role": "primary_input", "sha256": deck_sha, "local_path": str(deck)},
                    {"role": "BASIS_MOLOPT", "sha256": basis_sha, "local_path": str(basis)},
                ],
            }
            request = {
                "execution_authorization": {
                    "authorization_ref": "usa-test-exact-case",
                    "authorization_source": "USER_SUPPLIED",
                    "authorization_digest": authorization_digest,
                    "package_sha256": parent_digest,
                    "calculation_operation": "cp2k.geo_opt",
                    "receipt": {
                        "source_kind": "USER_SUPPLIED",
                        "package_path": str(package_root),
                        "authorization_path": str(authorization_path),
                        "validation_report_path": str(report_path),
                        "authorization_id": "usa-test-exact-case",
                        "authorization_digest": authorization_digest,
                        "validation_report_digest": report_digest,
                        "package_digest": parent_digest,
                        "runtime_config_sha256": runtime_digest,
                        "case_id": "Cu13-M2",
                        "deck_sha256": deck_sha,
                        "dependencies": [{"path": "BASIS_MOLOPT", "sha256": basis_sha}],
                        "backend_id": "beilong",
                        "resource_profile": resource_profile,
                    },
                },
            }
            def vibrational_authorization(case_entry, deck_path):
                vibrational_package = {
                    "package_sha256": "e" * 64,
                    "parent_package_sha256": parent_digest,
                    "calculation_operation": "cp2k.vibrational_analysis",
                    "resource_profile_id": resource_profile,
                    "files": [
                        {
                            "role": "primary_input",
                            "sha256": case_entry["deck_sha256"],
                            "local_path": str(deck_path),
                        },
                        {
                            "role": "BASIS_MOLOPT",
                            "sha256": basis_sha,
                            "local_path": str(basis),
                        },
                    ],
                }
                vibration_auth = dict(request["execution_authorization"])
                vibration_auth["authorization_source"] = "USER_SUPPLIED"
                vibration_auth["calculation_operation"] = "cp2k.vibrational_analysis"
                vibration_auth["receipt"] = dict(vibration_auth["receipt"])
                vibration_auth["receipt"].update({
                    "case_id": case_entry["case_id"],
                    "deck_sha256": case_entry["deck_sha256"],
                })
                return {"execution_authorization": vibration_auth}, vibrational_package

            # A fully digest-bound VIBRATIONAL_ANALYSIS case is accepted.
            valid_vibration_request, valid_vibration_package = vibrational_authorization(
                vibration_case, vibration_deck
            )
            with mock.patch.object(api.sys, "stdin", None):
                api.verify_authorization(valid_vibration_request, valid_vibration_package)

            # The same operation with a GEO_OPT deck fails closed at the strict
            # operation-to-RUN_TYPE binding; all receipt and dependency evidence is valid.
            mismatched_vibration_request, mismatched_vibration_package = vibrational_authorization(
                mismatched_case, mismatched_deck
            )
            with mock.patch.object(api.sys, "stdin", None):
                with self.assertRaises(api.InterfaceError) as run_type_error:
                    api.verify_authorization(mismatched_vibration_request, mismatched_vibration_package)
            self.assertEqual(run_type_error.exception.code, "AUTHORIZATION_RUN_TYPE_MISMATCH")

            # USER_SUPPLIED retains the full persisted receipt verification path.
            # backend_existing_user_authorization is intentionally tested separately
            # as the exact four-field, current-package authorization contract.
            with mock.patch.object(api.sys, "stdin", None):
                request["execution_authorization"]["authorization_source"] = "USER_SUPPLIED"
                api.verify_authorization(request, package)

            # Editing the persisted authorization record invalidates its self-digest.
            original_authorization = authorization_path.read_text(encoding="utf-8")
            tampered_authorization = json.loads(original_authorization)
            tampered_authorization["actor"] = "different-local-actor"
            authorization_path.write_text(json.dumps(tampered_authorization), encoding="utf-8")
            with self.assertRaises(api.InterfaceError) as tampered:
                api.verify_authorization(request, package)
            self.assertEqual(tampered.exception.code, "AUTHORIZATION_RECORD_INVALID")
            authorization_path.write_text(original_authorization, encoding="utf-8")

            # Changing the approved deck bytes after preparation must fail closed.
            deck.write_text("&GLOBAL\n RUN_TYPE ENERGY\n&END GLOBAL\n", encoding="utf-8")
            with self.assertRaises(api.InterfaceError) as changed:
                api.verify_authorization(request, package)
            self.assertEqual(changed.exception.code, "AUTHORIZATION_DECK_BYTES_MISMATCH")

    def test_submit_fails_before_script_mutation_or_any_remote_access_without_receipt(self):
        with tempfile.TemporaryDirectory() as root:
            project = Path(root)
            package = self._prepared_internal_package(project)
            invocation = {
                "invocation_id": "inv-auth-before-remote",
                "idempotency_ref": "idem-auth-before-remote",
                "project_run_ref": "project-run",
                "pipeline_run_ref": "workflow-run",
                "pipeline_task_ref": "task",
                "stage_ref": "submit",
            }
            key_hash = api.invocation_hash(invocation["idempotency_ref"])
            folder = api.ledger_dir(project)
            folder.mkdir(parents=True, exist_ok=True)
            intent_path = api.intent_path(project, key_hash)
            intent = api.make_intent(package, invocation, key_hash, api.make_job_dir(key_hash), "PREPARED")
            api.RECORD.save(intent_path, intent)
            request = {
                "operation": "submit",
                "invocation": invocation,
                "execution_authorization": {
                    "authorization_ref": "unverified-reference",
                    "package_sha256": package["package_sha256"],
                    "calculation_operation": package["calculation_operation"],
                },
            }
            with (
                mock.patch.object(api, "install_batch_script") as install_script,
                mock.patch.object(api, "remote_sha") as remote_sha,
                mock.patch.object(api, "remote_preflight") as remote_preflight,
                mock.patch.object(api, "remote_command") as remote_command,
                mock.patch.object(api.subprocess, "run") as subprocess_run,
            ):
                with self.assertRaises(api.InterfaceError) as error:
                    api.do_submit(request, package)
            self.assertEqual(error.exception.code, "AUTHORIZATION_RECEIPT_UNVERIFIABLE")
            install_script.assert_not_called()
            remote_sha.assert_not_called()
            remote_preflight.assert_not_called()
            remote_command.assert_not_called()
            subprocess_run.assert_not_called()

    def test_submit_fails_closed_without_existing_verifiable_authorization_receipt(self):
        package = {"package_sha256": "a" * 64, "calculation_operation": "cp2k.geo_opt"}
        request = {"execution_authorization": {
            "authorization_ref": "unverified-reference",
            "package_sha256": "a" * 64,
            "calculation_operation": "cp2k.geo_opt",
        }}
        with self.assertRaises(api.InterfaceError) as error:
            api.verify_authorization(request, package)
        self.assertEqual(error.exception.code, "AUTHORIZATION_RECEIPT_UNVERIFIABLE")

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

    def test_remote_user_and_workspace_are_resolved_from_dedicated_ssh_alias(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp)
            ssh_dir = home / ".ssh"
            ssh_dir.mkdir()
            config = ssh_dir / "config_bscc_a"
            config.write_text("Host bscc-a\\n  HostName gateway.example.invalid\\n  User synthetic-user\\n", encoding="utf-8")
            previous = (api.REMOTE_USER, api.REMOTE_ROOT, api.REMOTE_JOBS, api.REMOTE_LOGS)
            completed = subprocess.CompletedProcess(
                args=["ssh"], returncode=0, stdout="user synthetic-user\\nhostname gateway.example.invalid\\n", stderr=""
            )
            try:
                with mock.patch.object(api.Path, "home", return_value=home), mock.patch.object(
                    api.subprocess, "run", return_value=completed
                ) as run:
                    resolved = api.ssh_defaults({"connection": {"alias": "bscc-a"}})
                self.assertEqual(resolved[0], str(config))
                self.assertEqual(api.REMOTE_USER, "synthetic-user")
                self.assertEqual(api.REMOTE_ROOT, "/public1/home/synthetic-user/wcl")
                self.assertEqual(api.REMOTE_JOBS, "/public1/home/synthetic-user/wcl/hpc/jobs")
                self.assertEqual(api.REMOTE_LOGS, "/public1/home/synthetic-user/wcl/hpc/logs")
                self.assertEqual(run.call_args.args[0][-4:], ["-G", "-F", str(config), "bscc-a"])
            finally:
                api.configure_remote_identity(previous[0])

    def test_response_normalizes_mapping_diagnostics_to_schema_objects(self):
        payload = api.response(
            "BLOCKED", code="INPUT_DIGEST_MISMATCH", message="Input digest mismatch",
            diagnostics={"expected": "a" * 64, "actual": "b" * 64, "local_path": "/public1/home/test-user/wcl/private/file"},
        )
        self.assertTrue(payload["diagnostics"])
        for item in payload["diagnostics"]:
            self.assertIsInstance(item, dict)
            self.assertIn("code", item)
            self.assertIn("message", item)
        serialized = json.dumps(payload)
        self.assertNotIn("/public1/home", serialized)
        self.assertNotIn("local_path", serialized)

    def test_response_normalizes_record_diagnostics_without_message(self):
        payload = api.response(
            "BLOCKED", diagnostics=[{"code": "MULTIPLE_MATCHES", "matches": ["123", "456"]}]
        )
        self.assertEqual(payload["diagnostics"][0]["code"], "MULTIPLE_MATCHES")
        self.assertIn("message", payload["diagnostics"][0])

    def test_collect_response_keeps_opaque_reference_and_returns_rehashed_local_path(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "downloaded-result.xyz"
            output.write_bytes(b"synthetic result bytes\n")
            digest = api.sha256_file(output)
            payload = api.response("COMPLETED", outputs=[{
                "artifact_id": "artifact-result", "sha256": digest, "format_id": "xyz",
                "role": "optimized_structure", "uri": "beilong-output:opaque-reference",
                "size_bytes": output.stat().st_size, "local_path": str(output),
            }])
            item = payload["outputs"][0]
            self.assertEqual(item["uri"], "beilong-output:opaque-reference")
            self.assertEqual(item["local_path"], str(output.resolve()))
            self.assertEqual(item["sha256"], digest)

    def test_collect_response_rejects_output_digest_mismatch_and_symlink(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "downloaded-result.xyz"
            output.write_bytes(b"synthetic result bytes\n")
            descriptor = {
                "artifact_id": "artifact-result", "sha256": "0" * 64, "format_id": "xyz",
                "role": "optimized_structure", "uri": "beilong-output:opaque-reference",
                "size_bytes": output.stat().st_size, "local_path": str(output),
            }
            with self.assertRaises(api.InterfaceError) as mismatch:
                api.response("COMPLETED", outputs=[descriptor])
            self.assertEqual(mismatch.exception.code, "OUTPUT_LOCAL_DIGEST_MISMATCH")
            descriptor["sha256"] = api.sha256_file(output)
            with mock.patch.object(Path, "is_symlink", return_value=True):
                with self.assertRaises(api.InterfaceError) as symlink:
                    api.response("COMPLETED", outputs=[descriptor])
            self.assertEqual(symlink.exception.code, "OUTPUT_LOCAL_PATH_INVALID")

    def test_response_for_record_preserves_collected_local_path_after_restart(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "downloaded-result.xyz"
            output.write_bytes(b"persisted result bytes\n")
            digest = api.sha256_file(output)
            record = {
                "status": "PASS", "job_id": "123",
                "slurm": {"state": "COMPLETED", "exit_code": "0:0"},
                "application": {"normal_termination": True},
                "diagnostics": [],
                "interface": {"idempotency_sha256": "a" * 64, "collected_outputs": [{
                    "artifact_id": "artifact-result", "sha256": digest, "format_id": "xyz",
                    "role": "optimized_structure", "uri": "beilong-output:opaque-reference",
                    "size_bytes": output.stat().st_size, "local_relative_path": output.name,
                    "local_path": str(output),
                }]},
            }
            payload = api.response_for_record(record)
            self.assertEqual(payload["outputs"][0]["local_path"], str(output.resolve()))
            self.assertEqual(payload["outputs"][0]["uri"], "beilong-output:opaque-reference")

    def test_do_collect_uses_primary_deck_parent_when_configured_output_is_missing(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            deck_dir = root / "files" / "decks"
            deck_dir.mkdir(parents=True)
            primary = deck_dir / "main.inp"
            primary.write_text("&GLOBAL\\n&END GLOBAL\\n", encoding="utf-8")
            output_bytes = b"synthetic optimized structure\\n"
            digest = api.sha256_bytes(output_bytes)
            record = {
                "status": "PASS",
                "job_id": "123",
                "remote": {"directory": "/remote/jobs/job-123"},
                "primary_input": {"path": str(primary)},
                "interface": {
                    "files": [{"role": "primary_input", "remote_path": "files/decks/main.inp"}],
                    "selected_outputs": [{
                        "artifact_id": "artifact-optimized",
                        "format_id": "xyz",
                        "role": "optimized_structure",
                        "remote_path": "optimized_structure.xyz",
                    }],
                },
            }

            def fake_scp(argv, **kwargs):
                Path(argv[-1]).write_bytes(output_bytes)
                return type("Completed", (), {"returncode": 0, "stdout": "", "stderr": ""})()

            with (
                mock.patch.object(api, "lookup_invocation", return_value=(root / "record.json", record, root)),
                mock.patch.object(api, "ssh_defaults", return_value=("ssh-config", "ssh.exe", "scp.exe")),
                mock.patch.object(
                    api, "remote_output_digest",
                    return_value=(digest, "files/decks/optimized_structure.xyz"),
                ) as verify_remote,
                mock.patch.object(api.subprocess, "run", side_effect=fake_scp),
                mock.patch.object(api.RECORD, "update"),
                mock.patch.object(api.RECORD, "load", return_value=record),
                mock.patch.object(api.RECORD, "save"),
                mock.patch.object(api, "response_for_record", side_effect=lambda latest, _path: {
                    "outputs": latest["interface"]["collected_outputs"]
                }),
            ):
                result = api.do_collect({"operation": "collect"})

            verify_remote.assert_called_once_with(
                "/remote/jobs/job-123", "optimized_structure.xyz",
                "ssh-config", "ssh.exe",
                fallback_relative="files/decks/optimized_structure.xyz",
            )
            self.assertEqual(Path(result["outputs"][0]["local_path"]).read_bytes(), output_bytes)
            self.assertEqual(result["outputs"][0]["sha256"], digest)

    def test_remote_output_digest_rejects_escape_and_symlink_candidates(self):
        with mock.patch.object(api, "remote_command") as remote:
            with self.assertRaises(api.InterfaceError):
                api.remote_output_digest(
                    "/remote/jobs/job-1", "optimized_structure.xyz",
                    "ssh-config", "ssh.exe", fallback_relative="../outside/result.xyz",
                )
            remote.assert_not_called()

        failed = type("RemoteFailure", (), {
            "returncode": 45, "stdout": "", "stderr": "selected output traverses a symlink"
        })()
        with mock.patch.object(api, "remote_command", return_value=failed) as remote:
            with self.assertRaises(api.InterfaceError):
                api.remote_output_digest(
                    "/remote/jobs/job-1", "optimized_structure.xyz",
                    "ssh-config", "ssh.exe", fallback_relative="files/decks/optimized_structure.xyz",
                )
        command = remote.call_args.args[2]
        self.assertIn('test "$resolved" = "$candidate"', command)
        self.assertIn('case "$resolved" in "$root/"*)', command)
        self.assertIn("files/decks/optimized_structure.xyz", command)

    def test_public_response_redacts_private_paths_and_backend_username(self):
        safe = api.response("FAILED", code="TEST", message="failed at /public1/home/test-user/wcl/private/file")
        serialized = json.dumps(safe)
        self.assertNotIn("/public1/home", serialized)
        self.assertNotIn("test-user", serialized)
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
