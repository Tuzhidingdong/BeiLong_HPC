> **Historical note — superseded on 2026-11-11.** This was the initial password-based connection attempt, before the dedicated Ed25519 key and ParaCloud gateway alias were configured. The owner later completed public-key login successfully through the verified alias bscc-a; see [the latest SSH validation record](../validation/2026-11-11-ssh-connection.md). Do not interpret the failed password attempt below as the current connection state.

# Acceptance attempt — 2026-11-11

## Current result

**Status: Local repository cloned; endpoint RSA host key fingerprint verified and stored in a dedicated local known-hosts file; direct SSH reached the server but account login was rejected by the server's password-strength policy. BSCC-A remote discovery has not yet run.**

This record summarizes workstation console output supplied by the user on 2026-11-11. It distinguishes confirmed local observations from untested cluster capabilities.

## Stage 1 — initial acceptance attempt

The initial test targeted `F:\\cp2k practical\\Beilong_HPC`, which existed but contained no checked-out repository files and no `.git` metadata. All eight expected Skill files were absent. JSON parsing, PowerShell syntax checks, installer execution, and line-ending normalizer execution therefore could not be performed. Git branch/status commands failed because the directory was not a Git repository.

The initial SSH alias resolution did not match the intended endpoint/user. The first RSA scan returned only SSH banner lines and no public key, so the first script correctly stopped before remote login.

## Stage 2 — repository clone and host-key verification

### Local repository

The user successfully cloned the official `main` branch into the previously empty target directory:

`F:\\cp2k practical\\Beilong_HPC`

Observed HEAD at clone time:

`07e5c375d2f4c71b8821844457e14b91ee64700e`

All ten requested files were reported present. `git status --short` returned no changes (clean working tree).

The repository files were present after cloning, but the local PowerShell parser, JSON, installer, and normalizer tests have not yet been successfully rerun.

### Effective SSH alias

The command `ssh -G beilong-bscc-a` returned:

```text
user wangchunli
hostname beilong-bscc-a
port 22
stricthostkeychecking ask
```

Expected values are `user sc50837`, `hostname 36.103.203.5`, and `port 22`. Only the port matched. The SSH alias is still misconfigured and should be corrected carefully after inspecting relevant SSH configuration rules and includes.

### RSA host-key identity and local trust

A key scan of `36.103.203.5:22` returned a 3072-bit RSA public key. `ssh-keygen -lf ... -E sha256` reported:

```text
3072 SHA256:UsQxLMhhInxyp2gEfcYBUMBiJP2Pcfp+4LliI03orZ0 36.103.203.5 (RSA)
```

This exactly matches the fingerprint supplied by the user.

On the subsequent direct-login attempt, the scan was repeated and the fingerprint matched again. The user created the dedicated local file:

`%USERPROFILE%\\.ssh\\known_hosts_beilong_bscc_a`

The verified RSA key was written to that file. SSH was invoked with strict host-key checking enabled and the dedicated file explicitly selected. The original SSH config and default `known_hosts` file were not modified by the supplied command.

## Stage 3 — direct SSH authentication attempt

The user bypassed the incorrect SSH alias and connected directly to:

`sc50837@36.103.203.5:22`

The server displayed a password prompt, then disconnected with this policy message:

```text
Received disconnect from 36.103.203.5 port 22:11:
Password too weak, please use a strong level password that has at least one lowercase letter, one uppercase letter, one digit or special character, and at least eight characters long to login.
Disconnected from 36.103.203.5 port 22
```

Observed facts:

- TCP/SSH communication reached the intended IP and port.
- SSH accepted the dedicated known-hosts entry under strict checking; no host-key mismatch was reported.
- The server received the login attempt for username `sc50837`.
- Authentication did **not** succeed; the server rejected the password under its stated strength policy.
- The message specifies a minimum of eight characters and a mix containing lowercase, uppercase, and at least one digit or special character.
- No password value was recorded in this repository.

This is an account-password policy/authentication blocker, not evidence of a network, port, or host-fingerprint failure. The user should change/reset the account password through the official BSCC account-management channel or ask the cluster administrator for the approved procedure. Do not share the password in chat, repository files, terminal logs, or scripts.

## Current status table

| Check | Status | Evidence / limitation |
|---|---|---|
| Local OpenSSH and Git commands | PASS | All five commands found in Windows OpenSSH/Git installation |
| Repository clone | PASS | Cloned into the empty target directory |
| Required repository files | PASS | All ten checks reported present |
| Git working tree after clone | PASS | `git status --short` was empty |
| Effective SSH alias port | PASS | Port 22 |
| Effective SSH alias hostname | FAIL | Resolves to alias string, not `36.103.203.5` |
| Effective SSH alias username | FAIL | Resolves to `wangchunli`, not `sc50837` |
| RSA fingerprint | PASS | Repeated 3072-bit RSA SHA-256 exact match |
| Dedicated known-hosts file | PASS | Verified RSA key written to `known_hosts_beilong_bscc_a` |
| Strict host-key verification on direct SSH attempt | PASS | No host-key mismatch; dedicated file used |
| SSH account authentication | BLOCKED | Server rejected password as too weak |
| Remote identity command | NOT COMPLETED | Server disconnected before command execution |
| Slurm / storage / Modules / software discovery | NOT TESTED | No authenticated remote shell |
| Remote Bash syntax checks | NOT TESTED | No authenticated remote shell |
| SCP transfer | NOT TESTED | No files transferred |
| Slurm submission / scientific workload | NOT TESTED | No job submitted |

## Next actions

1. Change/reset the account password using the official BSCC account portal or administrator-provided procedure. The server's error indicates the password must be at least eight characters and meet its stated character-class policy. Do not transmit the password to the assistant.
2. Retry the direct SSH connection with the dedicated `known_hosts_beilong_bscc_a` file and strict host-key checking. Do not disable host-key checking.
3. After login succeeds, verify `whoami` returns `sc50837`, and record the actual remote hostname and home directory.
4. Inspect and correct the SSH alias separately so `ssh -G beilong-bscc-a` resolves to the expected endpoint and username. Preserve unrelated SSH entries and includes.
5. Run local PowerShell parser, JSON, installer self-target, and line-ending normalizer tests; these were not completed in the first acceptance run.
6. Once authenticated, run read-only remote discovery from the intended remote project directory. Do not treat the login home path as the project mount without evidence.
7. Only after live discovery and explicit user authorization, consider a bounded SCP round-trip or Slurm smoke job.

## Integrity and safety

No files were uploaded to or deleted from BSCC-A. No remote configuration was changed. No Slurm job was submitted. Only the verified RSA host key was written to a dedicated local known-hosts file. No password, private key, or token was captured in this report.
