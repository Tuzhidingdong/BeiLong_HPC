import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / ".agents" / "skills" / "bscc-a-hpc-workflow" / "scripts" / "bscc_a_resource_advisor.py"
spec = importlib.util.spec_from_file_location("bscc_a_resource_advisor", SCRIPT)
advisor = importlib.util.module_from_spec(spec)
spec.loader.exec_module(advisor)


class ResourceAdvisorTests(unittest.TestCase):
    def test_duration_parser(self):
        self.assertEqual(advisor.duration_seconds("01:02:03"), 3723)
        self.assertEqual(advisor.duration_seconds("2-01:00:05"), 176405)
        self.assertIsNone(advisor.duration_seconds("bad-value"))

    def test_memory_parser(self):
        self.assertAlmostEqual(advisor.memory_gib("1024M"), 1.0)
        self.assertAlmostEqual(advisor.memory_gib("2G"), 2.0)
        self.assertIsNone(advisor.memory_gib("unknown"))

    def test_only_matching_successful_production_records_are_used(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            folder = root / ".agents" / "skills" / "bscc-a-hpc-workflow" / ".hpc" / "job-records"
            folder.mkdir(parents=True)
            common = {
                "schema_version": 1, "software": "CP2K", "module": "cp2k/candidate",
                "workload_class": "water-64-aimd", "status": "PASS",
                "slurm": {"state": "COMPLETED", "exit_code": "0:0"},
                "application": {"normal_termination": True},
            }
            for job_id, purpose in (("1", "smoke"), ("2", "production"), ("3", "production")):
                item = dict(common, job_id=job_id, purpose=purpose)
                (folder / f"{job_id}.json").write_text(json.dumps(item), encoding="utf-8")
            rows = advisor.matching_records(root, "CP2K", "cp2k/candidate", "water-64-aimd")
            self.assertEqual({item["job_id"] for item in rows}, {"2", "3"})

    def test_wrong_module_or_workload_never_matches(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            folder = root / ".agents" / "skills" / "bscc-a-hpc-workflow" / ".hpc" / "job-records"
            folder.mkdir(parents=True)
            item = {
                "schema_version": 1, "job_id": "9", "purpose": "production",
                "software": "CP2K", "module": "mpi/version-a",
                "workload_class": "water-64", "status": "PASS",
                "slurm": {"state": "COMPLETED", "exit_code": "0:0"},
                "application": {"normal_termination": True},
            }
            (folder / "9.json").write_text(json.dumps(item), encoding="utf-8")
            self.assertEqual(advisor.matching_records(root, "CP2K", "mpi/version-b", "water-64"), [])
            self.assertEqual(advisor.matching_records(root, "CP2K", "mpi/version-a", "water-32"), [])


if __name__ == "__main__":
    unittest.main()
