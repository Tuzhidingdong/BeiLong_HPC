# Acceptance attempt — 2026-11-11

## Current result

**Status: Local repository restored; RSA host-key fingerprint matched; SSH alias configuration still blocks login. BSCC-A remote discovery has not yet run.**

This record combines the first and second workstation test outputs supplied on 2026-11-11. It distinguishes observed facts from untested cluster details.

## Stage 1 — initial acceptance attempt

The initial test targeted `F:\\cp2k practical\\Beilong_HPC`, which existed but contained no checked-out repository files and no `.git` metadata. All eight expected Skill files were absent. JSON parsing, PowerShell syntax checks, installer execution, and line-ending normalizer execution therefore could not be performed. Git branch/status commands failed because the directory was not a Git repository.

The SSH configuration file existed, but the effective alias did not match the required endpoint/user. The first RSA scan returned only SSH banner lines and no public key, so the script correctly stopped before remote login.

## Stage 2 — repository clone and host-key scan

### Local repository

The user successfully cloned the official `main` branch into the previously empty target directory:

`F:\\cp2k practical\\Beilong_HPC`

Observed HEAD:

`07e5c375d2f4c71b8821844457e14b91ee64700e`

All ten requested files, including the acceptance record, were reported present. `git status --short` returned no changes (clean working tree).

The following were directly observed as present:

- `install.ps1`
- Skill entrypoint and three reference files
- Bash probe and PowerShell normalizer
- Project JSON and Slurm smoke template
- This acceptance report

The clone itself is not a test of the scripts' runtime behavior; local syntax/functional tests still need to be run after the clone.

### Effective SSH alias

The command `ssh -G beilong-bscc-a` returned:

```text
user wangchunli
hostname beilong-bscc-a
port 22
stricthostkeychecking ask
```

Expected values are `user sc50837`, `hostname 36.103.203.5`, and `port 22`. Only the port matched. The current alias cannot be used for the intended login until the SSH config is inspected and corrected without disturbing other host entries.

### RSA host-key identity

The second `ssh-keyscan -T 10 -p 22 -t rsa,ecdsa,ed25519 36.103.203.5` run returned an RSA public key. `ssh-keygen -lf ... -E sha256` reported:

```text
3072 SHA256:UsQxLMhhInxyp2gEfcYBUMBiJP2Pcfp+4LliI03orZ0 36.103.203.5 (RSA)
```

This exactly matches the fingerprint supplied by the user. **The endpoint's scanned RSA key fingerprint is now verified against the user-supplied fingerprint.**

The test script did not add the key to `known_hosts`, and no SSH login or remote command was executed. The scan confirms the key match, not successful account authentication or server authorization.

## Current status table

| Check | Status | Evidence / limitation |
|---|---|---|
| Local OpenSSH and Git commands | PASS | All five commands found in Windows OpenSSH/Git installation |
| Repository clone | PASS | Cloned into empty target directory |
| Required repository files | PASS | All ten checks reported present |
| Git working tree after clone | PASS | `git status --short` empty |
| Effective SSH alias port | PASS | Port 22 |
| Effective SSH alias hostname | FAIL | Resolves to alias string, not `36.103.203.5` |
| Effective SSH alias username | FAIL | Resolves to `wangchunli`, not `sc50837` |
| RSA fingerprint | PASS | 3072-bit RSA SHA-256 exact match |
| Host key installed in known_hosts | NOT DONE | Deliberately not added by the scan command |
| SSH login | NOT TESTED | Alias mismatch; direct login not attempted |
| Remote discovery / Slurm / storage / Modules / software | NOT TESTED | No remote command executed |
| Bash syntax checks on remote | NOT TESTED | No remote command executed |
| SCP transfer | NOT TESTED | No files transferred |
| Slurm submission / scientific workload | NOT TESTED | No job submitted |

## Next actions

1. Inspect the user's SSH config rules and any included config files. The current effective alias is not configured for the target endpoint and account.
2. Correct only the intended `beilong-bscc-a` entry. Ensure the resulting `ssh -G beilong-bscc-a` reports the exact expected hostname, username, and port.
3. Add the RSA key to `known_hosts` only after the exact fingerprint match already recorded above. Use strict host-key checking for the subsequent login.
4. Run local PowerShell parser checks, project JSON validation, installer self-target, and normalizer test now that the repository is present.
5. Once SSH login returns `whoami=sc50837`, run read-only remote discovery from the intended remote project directory. The login home path alone must not be treated as the project mount.
6. Only after live discovery and explicit confirmation, consider a minimal SCP round-trip or Slurm smoke job. Neither has been authorized or tested yet.

## Integrity and safety

No server files were uploaded, overwritten, or deleted. No remote configuration was changed. No Slurm job was submitted. The RSA key was scanned and fingerprint-compared but not added to `known_hosts` by the test command. No passwords, private keys, or tokens were captured.
