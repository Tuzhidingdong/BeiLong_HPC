# BSCC-A SSH connection validation — sanitized record

## Result

**PASS — workstation SSH public-key authentication through the dedicated local alias.**

This validation established that the workstation could authenticate to the BSCC-A login gateway using the user's locally managed key via the dedicated Windows OpenSSH configuration. The gateway assigns login nodes dynamically.

## Information intentionally not published

The following values are kept only in the local workstation SSH configuration and local known-hosts store, not in this public repository:

- HPC account/login name.
- Gateway hostname, IP address, and port routing details.
- Local private-key filename and key fingerprints.
- Server host-key fingerprint.
- Workstation-specific known-hosts path.

No private-key contents, passphrase, password, or access token were stored in this validation record or committed to the repository.

## Validation scope

| Capability | Status |
|---|---|
| SSH public-key authentication through dedicated alias | PASS |
| Strict host-key verification using local known-hosts data | PASS |
| Windows ssh-agent reuse | Configured locally; validate from each execution context |
| SCP upload/download and SHA-256 round trip | NOT TESTED by this record |
| Slurm account/QoS association | Requires live discovery |
| Current partition ACLs and limits | Requires live discovery |
| Effective quota on selected project filesystem | Requires live discovery |
| Scientific software modules and executables | Requires live discovery |
| Slurm smoke job | NOT SUBMITTED by this record |
| Production scientific calculation | NOT SUBMITTED by this record |

No remote job was submitted as part of this SSH validation. Keep the SSH config, private key, agent state, known-hosts store, and endpoint rotation list on the workstation.
