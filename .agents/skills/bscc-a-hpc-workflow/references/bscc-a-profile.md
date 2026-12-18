# BSCC-A connection profile

This file records general connection and operating rules only. It deliberately excludes account names, gateway hostnames/IP addresses, key filenames, public-key fingerprints, host-key fingerprints, passwords, private-key material, and local workstation paths.

## Local workstation connection

- Workstation: Windows with PowerShell and Windows OpenSSH.
- Dedicated SSH configuration: `%USERPROFILE%\\.ssh\\config_bscc_a`.
- Dedicated alias: `bscc-a`.
- The alias configuration and key material remain on the workstation; do not copy them into the repository.
- The callable resolves the effective SSH `User` with `ssh -G -F config_bscc_a bscc-a` at runtime. The resolved identity is used to construct the remote home path and to verify `whoami`.
- Use the Windows OpenSSH agent in the same Windows user/session context. If the key is unavailable, report the local agent/configuration issue; never request or record a passphrase.

## Gateway and host identity

The active gateway is intentionally not recorded here. Resolve the current destination from the dedicated local SSH config and the workstation-local route list at `<workspace>\\route.txt`.

On a DNS, TCP, banner, or SSH transport failure:

1. Read the local route list from the workstation.
2. Parse only the host/port candidates actually present in that file, preserving their order.
3. Try reachable candidates with a bounded timeout and the existing local key.
4. Stop on the first successful read-only identity check.
5. Do not disable strict host-key checking or accept a changed host key automatically.

The gateway may allocate a different login node on each session. Query `hostname -f` after a successful connection; never hard-code a login-node name or an old address.

Host-key and local public-key fingerprints are verified locally and are not published in this repository. The private key must remain on the workstation and must never be uploaded, pasted into chat, or committed.

## Remote workspace boundary

The only permitted project workspace is derived from the effective SSH user:

`/public1/home/<resolved-ssh-user>/wcl`

The callable constructs this path at runtime from the local SSH alias. All uploaded files, generated inputs, Slurm scripts, stdout/stderr, scratch, result files, caches, and records must stay below this root.

Use the visible `wcl/hpc/` tree for new Skill-managed files:

- `jobs/<opaque-run-id>/`
- `logs/`
- `records/`
- `inputs/`
- `outputs/`
- `cache/`
- `tmp/`

Before writes, resolve the physical path and reject traversal or symlink escapes. Use `umask 077`, mode 700 for new private directories, and mode 600 for ordinary private files. Do not recursively change permissions on existing trees.

The historical `wcl/.hpc/` tree is immutable. Do not rename, move, delete, bulk-copy, or rerun its historical submissions without a separately approved migration.

## Slurm, storage, and Modules

- Query the current account/QoS association and partition ACLs live. Do not put account identifiers in public configuration or documentation.
- Query partition state, current limits, and capacity before each submission; historical values are not a reservation.
- The observed Modules initialization file for the `/public1` mount is `/public1/soft/modules/module.sh`. Verify the active mount before sourcing it.
- The effective storage quota must be checked on the actual project filesystem; historical quota snapshots are not current guarantees.
- Do not run production calculations or broad filesystem scans on login nodes.
- Do not assume compute nodes have direct internet access.
- Every newly generated Slurm script uses the generic job name `wcl` and generic log names. Slurm log paths use Slurm's `%u` substitution rather than a hard-coded login name.

## Required invocation

Always use the dedicated configuration:

```powershell
$SshExe = "$env:WINDIR\\System32\\OpenSSH\\ssh.exe"
$ScpExe = "$env:WINDIR\\System32\\OpenSSH\\scp.exe"
$SshConfig = Join-Path $env:USERPROFILE ".ssh\\config_bscc_a"

& $SshExe -F $SshConfig -G bscc-a
& $SshExe -F $SshConfig bscc-a "whoami; hostname -f; pwd -P"
```

For file transfer, use `scp -F config_bscc_a`. Do not append BSCC entries to the default SSH configuration or alter another service's keys/configuration.
