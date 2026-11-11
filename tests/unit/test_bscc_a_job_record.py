import importlib.util
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / ".agents" / "skills" / "bscc-a-hpc-workflow" / "scripts" / "bscc_a_job_record.py"
spec = importlib.util.spec_from_file_location("bscc_a_job_record", SCRIPT)
record = importlib.util.module_from_spec(spec)
spec.loader.exec_module(record)


class JobRecordTests(unittest.TestCase):
    def make_record(self, state, exit_code, app_ok):
        return {
            "slurm": {"state": state, "exit_code": exit_code},
            "application": {"normal_termination": app_ok},
        }

    def test_pass_requires_scheduler_and_application_success(self):
        item = self.make_record("COMPLETED", "0:0", True)
        record.refresh_status(item)
        self.assertEqual(item["status"], "PASS")

    def test_scheduler_success_without_application_marker_is_not_pass(self):
        item = self.make_record("COMPLETED", "0:0", None)
        record.refresh_status(item)
        self.assertEqual(item["status"], "AWAITING_APPLICATION_CHECK")

    def test_failed_scheduler_state_is_fail(self):
        item = self.make_record("OUT_OF_MEMORY", "0:125", None)
        record.refresh_status(item)
        self.assertEqual(item["status"], "FAIL")

    def test_sacct_rows_and_memory_order(self):
        rows = record.parse_parsable_rows("777|COMPLETED|00:00:10|0:0|node07|\n", 5)
        self.assertEqual(rows[0][0], "777")
        self.assertEqual(rows[0][4], "node07")
        pending = record.parse_parsable_rows("778|PENDING|00:00:00|||\n", 5)
        self.assertEqual(pending[0][4], "")
        self.assertGreater(record.memory_sort_key("1G"), record.memory_sort_key("900M"))
        self.assertEqual(record.memory_sort_key("Unknown"), -1.0)

    def test_record_path_uses_bscc_skill_directory(self):
        with tempfile.TemporaryDirectory() as temp:
            path = record.target_path(Path(temp), "778")
            self.assertIn("bscc-a-hpc-workflow", path.parts)
            self.assertTrue(str(path).endswith("778.json"))

    def test_create_hashes_only_named_files_and_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "input.inp").write_text("input", encoding="utf-8")
            (root / "job.slurm").write_text("#!/bin/bash\n", encoding="utf-8")
            args = SimpleNamespace(
                project_root=temp, job_id="779", software="CP2K", module="candidate",
                primary_input="input.inp", script="job.slurm", input=[],
                purpose="smoke", workload_class="", connection_alias="bscc-a",
                remote_dir="/public1/home/sc50837/jobs/779", account="", partition="amd_test",
                qos="", nodes=1, ntasks=1, cpus_per_task=1, mem="1G",
                time="00:02:00", gres="", success_marker="SMOKE_OK",
            )
            record.create(args)
            saved = record.load(record.target_path(root, "779"))
            self.assertEqual(saved["remote"]["connection_alias"], "bscc-a")
            self.assertEqual(saved["primary_input"]["sha256"], record.file_info("input.inp", root)["sha256"])
            with self.assertRaises(FileExistsError):
                record.create(args)

    def test_sync_updates_scheduler_but_does_not_mark_application_success(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            path = record.target_path(root, "780")
            record.save(path, {
                "schema_version": 1, "job_id": "780",
                "slurm": {"state": "SUBMITTED", "exit_code": None},
                "application": {"normal_termination": None},
            })
            outputs = [
                ("780|COMPLETED|00:00:10|0:0|node09|\n", 5),
                ("780.batch|COMPLETED|20M|\n780.0|COMPLETED|120M|\n780.extern|COMPLETED|0|\n", 3),
            ]
            with patch.object(record, "ssh_sacct", side_effect=outputs):
                with redirect_stdout(StringIO()):
                    record.sync_record(SimpleNamespace(
                        project_root=temp, job_id="780"
                    ))
            saved = record.load(path)
            self.assertEqual(saved["slurm"]["state"], "COMPLETED")
            self.assertEqual(saved["slurm"]["node_list"], "node09")
            self.assertEqual(saved["slurm"]["max_rss"], "120M")
            self.assertEqual(saved["status"], "AWAITING_APPLICATION_CHECK")
            self.assertIsNone(saved["application"]["normal_termination"])


if __name__ == "__main__":
    unittest.main()
