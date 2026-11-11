# BSCC-A connection profile

This profile separates **user-supplied values** from details that must be confirmed on the live cluster. It was prepared from the project owner's configuration notes; this file is not evidence of a successful SSH login.

## Client

| Item | Value | Status |
|---|---|---|
| Operating system | Windows | User supplied |
| Shell | PowerShell | User supplied |
| Local workspace | `F:\cp2k practical\Beilong_HPC` | User supplied |
| Local analysis tools | Python (ASE, pymatgen, NumPy, SciPy, pandas, Matplotlib), Multiwfn, VESTA | User supplied |

## BSCC-A connection

| Item | Value | Status |
|---|---|---|
| Platform/partition context | Beijing Super Cloud Computing Center, BSCC-A | User supplied |
| Login-node label | `ln24%bscc-a` | User supplied; confirm literal hostname/partition representation after login |
| Internal login IP | `172.20.3.5` | User supplied; likely reachable only within the site's network |
| Primary workstation endpoint | `36.103.203.5` | User supplied |
| Backup gateway | `47.94.16.87` | User supplied; independent host-key verification required |
| SSH port | `22` | User supplied |
| Linux username | `sc50837` | User supplied |
| RSA host-key fingerprint | `SHA256:UsQxLMhhInxyp2gEfcYBUMBiJP2Pcfp+4LliI03orZ0` | Exact 3072-bit RSA fingerprint match observed on 2026-11-11; written to dedicated local file `~/.ssh/known_hosts_beilong_bscc_a`; login was attempted but server rejected the supplied account password as too weak |
| Authentication method/private-key path | Not recorded | Discover locally; never commit credentials |

The public endpoint is the primary connection target for the workstation configuration. Do not replace it with `172.20.3.5` unless the workstation is demonstrably on a network that can route to that private address.

## Windows OpenSSH configuration

Append the following host entry to `$env:USERPROFILE\.ssh\config` (create the directory/file if needed). Do not put a private-key path here unless the user has identified the correct local key.

```sshconfig
Host beilong-bscc-a
    HostName 36.103.203.5
    User sc50837
    Port 22
    ServerAliveInterval 30
    ServerAliveCountMax 3
    StrictHostKeyChecking yes
```

If the existing SSH configuration already defines this alias, inspect it and avoid adding a duplicate entry. The backup gateway must use a separate alias and its own host-key fingerprint; do not assume it presents the same key.

## Verify the RSA fingerprint before accepting the host

In PowerShell:

```powershell
ssh-keyscan -T 5 -p 22 -t rsa 36.103.203.5 2>$null |
    ssh-keygen -lf - -E sha256
```

The output must contain the exact fingerprint. On 2026-11-11, the workstation returned a 3072-bit RSA key whose SHA-256 fingerprint exactly matched the value below. This confirms the scanned key matches the user-supplied fingerprint; it does not by itself confirm successful account login. The key had not yet been added to `known_hosts` at the time of that test:

```text
SHA256:UsQxLMhhInxyp2gEfcYBUMBiJP2Pcfp+4LliI03orZ0
```

If it does not match, returns no key, or returns multiple unexpected identities, stop and confirm the fingerprint/endpoint with the cluster administrator. Do not bypass the mismatch with `StrictHostKeyChecking=no`.

Only after a successful comparison, add the verified key to the user's known-hosts file:

```powershell
$sshDir = Join-Path $env:USERPROFILE ".ssh"
New-Item -ItemType Directory -Path $sshDir -Force | Out-Null
ssh-keyscan -H -T 5 -p 22 -t rsa 36.103.203.5 |
    Add-Content -LiteralPath (Join-Path $sshDir "known_hosts") -Encoding ascii
```

Then test:

```powershell
ssh beilong-bscc-a "hostname; hostname -f; whoami; pwd"
```

Expected username: `sc50837`. Record the actual `hostname`, `hostname -f`, and default `pwd`; do not infer them from the supplied label alone.

## Connection troubleshooting

1. Check local OpenSSH availability: `Get-Command ssh,scp,ssh-keyscan,ssh-keygen`.
2. Check the alias resolution: `ssh -G beilong-bscc-a`.
3. Test the primary endpoint once. Use `ssh -vv beilong-bscc-a` only when the concise failure does not identify DNS, routing, key, or authentication.
4. Do not repeatedly retry credentials. Authentication should use the key or method authorized by BSCC.
5. Use `47.94.16.87` only as an explicitly configured fallback after its own host key has been confirmed independently.
6. Never copy the private key to the cluster, repository, logs, or agent context.

## Storage facts

The user's notes identify `/public1`, `/public3`, and `/public4` as possible working storage prefixes. The selected `module.sh` is determined by the actual remote working directory. The user also reported a default storage quota of **500 GB**; treat this as a supplied nominal value, not proof of the current quota on every filesystem or project directory. Confirm the effective quota and the user's home path with live commands.

The supplied storage quota command is:

```bash
lfs quota -uh "$USER" ~
```

For a project directory on another mount, query that actual path as well; do not assume the home directory and project directory are on the same filesystem.
