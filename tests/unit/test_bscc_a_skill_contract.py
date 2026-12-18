import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SKILL = ROOT / ".agents" / "skills" / "bscc-a-hpc-workflow"


class SkillContractTests(unittest.TestCase):
    def test_connection_profile_uses_local_alias_without_committed_identity_material(self):
        skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        profile = (SKILL / "references" / "bscc-a-profile.md").read_text(encoding="utf-8")
        combined = skill + "\n" + profile
        self.assertIn("config_bscc_a", skill)
        self.assertIn("effective SSH", skill)
        self.assertIn("host-key", profile)
        self.assertNotRegex(combined, r"\b[a-z]{2}\d{5}\b")
        self.assertNotRegex(combined, r"SHA256:[A-Za-z0-9+/=]{20,}")
        self.assertNotIn("private key filename", combined.lower())
        self.assertNotIn("ssh.cn-", combined)

    def test_slurm_policy_does_not_hardcode_account_or_default_partition(self):
        rules = (SKILL / "references" / "slurm-and-storage.md").read_text(encoding="utf-8")
        self.assertIn("Submission preflight", rules)
        self.assertIn("specify the partition explicitly rather than relying on a default", rules)
        self.assertIn("query live with the scheduler", rules)

    def test_project_example_is_valid_and_has_no_secret_values(self):
        config_path = SKILL / "templates" / "project-config" / "hpc-project.example.json"
        config = json.loads(config_path.read_text(encoding="utf-8"))
        self.assertEqual(config["connection_alias"], "bscc-a")
        self.assertEqual(config["ssh"]["host"], "<resolved-by-local-ssh-alias>")
        self.assertEqual(config["ssh"]["expected_linux_user"], "<resolved-ssh-user>")
        self.assertIsNone(config["ssh"]["host_key_fingerprint_sha256"])
        self.assertIsNone(config["ssh"]["local_key_filename"])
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
