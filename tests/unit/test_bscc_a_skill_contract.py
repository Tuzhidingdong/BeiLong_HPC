import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SKILL = ROOT / ".agents" / "skills" / "bscc-a-hpc-workflow"


class SkillContractTests(unittest.TestCase):
    def test_connection_profile_uses_verified_gateway_alias(self):
        skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        profile = (SKILL / "references" / "bscc-a-profile.md").read_text(encoding="utf-8")
        self.assertIn("ssh.cn-zhongwei-1.paracloud.com", skill)
        self.assertIn("config_bscc_a", skill)
        self.assertIn("sc50837@BSCC-A", profile)
        self.assertNotIn("36.103.203.5", skill + profile)
        self.assertNotIn("beilong-bscc-a", skill + profile)

    def test_slurm_policy_does_not_hardcode_account_or_default_partition(self):
        rules = (SKILL / "references" / "slurm-and-storage.md").read_text(encoding="utf-8")
        self.assertIn("Submission preflight", rules)
        self.assertIn("specify the partition explicitly rather than relying on a default", rules)
        self.assertIn("Do not import UCAS account", rules)

    def test_project_example_is_valid_and_has_no_secret_values(self):
        config_path = SKILL / "templates" / "project-config" / "hpc-project.example.json"
        config = json.loads(config_path.read_text(encoding="utf-8"))
        self.assertEqual(config["connection_alias"], "bscc-a")
        self.assertEqual(config["ssh"]["host"], "ssh.cn-zhongwei-1.paracloud.com")
        self.assertEqual(config["ssh"]["expected_linux_user"], "sc50837")
        self.assertIsNone(config["slurm"]["account"])
        encoded = json.dumps(config).lower()
        self.assertNotIn("private_key_pem", encoded)
        self.assertNotIn("passphrase_value", encoded)

    def test_job_record_sync_requires_explicit_windows_ssh_and_config(self):
        source = (SKILL / "scripts" / "bscc_a_job_record.py").read_text(encoding="utf-8")
        self.assertIn('"--ssh-config"', source)
        self.assertIn('"--ssh-executable"', source)
        self.assertIn('"-F", str(Path(ssh_config).expanduser())', source)
        self.assertIn('default="bscc-a"', source)


if __name__ == "__main__":
    unittest.main()
