# Acceptance attempt — 2026-11-11

## Result

**Status: BLOCKED before remote login. No BSCC-A cluster capability is marked as verified by this attempt.**

This record is based on the PowerShell console output supplied by the workstation user on 2026-11-11. It records observed results, not inferred cluster configuration.

## Local workstation observations

| Check | Observed result |
|---|---|
| Target directory | `F:\\cp2k practical\\Beilong_HPC` exists |
| Local OpenSSH / Git commands | `ssh`, `scp`, `ssh-keyscan`, `ssh-keygen`, and `git` are available |
| Expected repository files | All eight checked Skill files are absent from the target directory |
| Project JSON | Not testable; expected file is absent |
| PowerShell syntax checks | Not testable; `install.ps1` and `normalize_slurm.ps1` are absent |
| LF normalizer execution | Not testable; normalizer is absent |
| Installer self-target | Not testable; installer is absent |
| Git metadata | Not present at the target path; branch and working-tree state cannot be checked |

The evidence indicates that the target directory was not yet a populated Git checkout of this repository when the test ran. The directory must be populated from the GitHub repository before repository-level tests can be meaningful. No existing local files should be overwritten to do so.

## SSH observations

| Check | Observed result |
|---|---|
| SSH config file | Present at the user's `%USERPROFILE%\\.ssh\\config` |
| Alias hostname | Effective value did not match `36.103.203.5` |
| Alias username | Effective value did not match `sc50837` |
| Alias port | Effective value was `22` |
| RSA key scan | The scan output contained only the SSH identification/banner line `# 36.103.203.5:22 SSH-2.0-ParaCloud`; no RSA public host key/fingerprint was obtained |
| Supplied RSA fingerprint | **Not verified** |

Because the expected RSA fingerprint was not obtained and the SSH alias did not resolve to the user-supplied endpoint and username, the acceptance script correctly stopped before SSH login. It did not connect to the account, execute remote commands, or inspect BSCC-A.

The banner identifies an SSH-speaking endpoint but is not a cryptographic host-key identity. It must not be treated as proof that the endpoint is the expected BSCC-A gateway.

## Not tested

The following remain unknown and must not be represented as passed:

- Remote hostname, OS, login identity, and actual project working directory
- Slurm version, commands, partitions, node state, account association, QoS, and resource limits
- Visibility and quota of `/public1`, `/public3`, and `/public4`
- Module initialization, module catalogue, and `mpi/oneAPI/2022.1`
- CP2K, MPI, plane-wave DFT, LAMMPS, ORCA, and Python executable availability
- Remote Bash syntax validation
- SCP transfer in either direction
- Any Slurm job submission or scientific application run

## Corrective actions before the next acceptance run

1. Populate the local target directory with this Git repository. Clone into it only if it is empty; if it contains files, inspect and preserve them rather than cloning over them.
2. Inspect and correct the effective `beilong-bscc-a` SSH alias so that `ssh -G beilong-bscc-a` reports `hostname 36.103.203.5`, `user sc50837`, and `port 22`.
3. Repeat host-key discovery for the available host-key algorithms. Compare any returned RSA key with the supplied fingerprint. If no matching key is obtained, stop and obtain the current fingerprint/endpoint confirmation from the BSCC administrator. Do not disable host-key checking or accept an unverified key.
4. Rerun local syntax, JSON, installer, and normalizer tests after the repository is present.
5. Only after endpoint identity is verified, rerun read-only remote discovery. Job submission and real file-transfer tests remain separate, explicitly gated tests.

## Integrity and safety

No files were uploaded to or deleted from BSCC-A. No remote configuration was changed. No Slurm job was submitted. No credentials or private keys were recorded in this repository.
