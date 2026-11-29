# BSCC-A connection profile

This file separates verified workstation/connection facts from cluster facts that still require live discovery. Never place passwords, private key contents, or passphrases here.

## Workstation and SSH identity

| Item | Verified value | Evidence/status |
|---|---|---|
| Operating system | Windows | User workstation |
| Shell | PowerShell | User workstation |
| Current repository/workspace example | F:\cp2k practical\Beilong_HPC | User-provided checkout; not a universal project root |
| Windows OpenSSH executable | C:\Windows\System32\OpenSSH\ssh.exe | Successfully used |
| Dedicated SSH config | %USERPROFILE%\.ssh\config_bscc_a | Alias resolution and login verified |
| SSH alias | bscc-a | Successfully connected with -F config_bscc_a |
| SSH-agent | Windows OpenSSH ssh-agent | User enabled automatic startup and loaded the key |
| Local private key filename | id_ed25519_bscc_a | Local only; never commit or copy to the cluster |
| Local Ed25519 public-key fingerprint | SHA256:4K7mFKtsjD0fNO3pfMUW4mr9KdBzydESphwSTBHAnzI | Matched local private/public key pair and accepted by server |
| Dedicated known-hosts file | %USERPROFILE%\.ssh\known_hosts_paracloud_hk | Local host identity store |
| Server host-key fingerprint | SHA256:UsQxLMhhInxyp2gEfcYBUMBiJP2Pcfp+4LliI03orZ0 | 3072-bit RSA fingerprint was scanned and verified; strict host-key checking used |

The repository contains no credentials. The path and filenames above describe the local workstation setup; they do not authorize an Agent to read or print private key material.

## Verified BSCC-A endpoint and mandatory gateway rotation

| Item | Current verified value |
|---|---|
| Platform | Beijing Super Cloud Computing Center |
| Partition context | BSCC-A |
| Current local SSH alias | bscc-a |
| Current verified gateway | `ssh.cn-zhongwei-1.paracloud.com:22` |
| SSH login name | `sc50837@BSCC-A` |
| Login account reported by `whoami` | `sc50837` |
| Home directory observed | `/public1/home/sc50837` |
| Successful remote login node | `ln25` (direct endpoint test), `ln27` (alias retest); gateway assigns this dynamically |
| Trusted server RSA fingerprint | `SHA256:UsQxLMhhInxyp2gEfcYBUMBiJP2Pcfp+4LliI03orZ0` |

The last known successful endpoint is **the Zhongwei gateway**, not the previously failing Hong Kong gateway. On 2026-11-29, the Hong Kong endpoint `ssh.cn-hongkong-1.paracloud.com:22` timed out at TCP connection, while `ssh.cn-zhongwei-1.paracloud.com:22` completed public-key authentication with the existing key. The SSH alias was changed to Zhongwei and later retested successfully.

The ParaCloud gateway dynamically allocates a login node. Treat `ln23`, `ln25`, and `ln27` as historical observations, not fixed endpoint names. Always query `hostname -f` after connecting. Never connect directly to an old internal login-node address.

### Local endpoint list (authoritative at runtime)

On the user's domestic Windows workstation, the live list of available endpoint commands is:

`F:\cp2k practical\Beilong_HPC\route.txt`

This is a workstation-local file, not a repository file and not a remote HPC path. On any DNS/TCP/SSH transport failure, read this file before reporting failure. Re-parse it every time because the endpoint list or availability can change. Parse each `ssh` command's final destination token as the hostname and `-p PORT` as the port (default 22); the login token may contain multiple `@` symbols. Probe only the entries present in the file.

The following is the **2026-11-29 snapshot** of the ten entries, extracted from that file. It is a fallback reference if the workstation file cannot be read; it is not a guarantee that an endpoint still exists or is reachable.

| File line | Endpoint | 2026-11-29 observed result (SSPNET core off) |
|---:|---|---|
| 1 | `ssh.cn-zhongwei-1.paracloud.com:8443` | TCP OPEN; SSH connection reset before remote version/banner |
| 3 | `ssh.cn-hongkong-1.paracloud.com:22` | TCP timeout |
| 5 | `ssh.cn-zhongwei-1.paracloud.com:22` | TCP OPEN; existing-key public-key login PASS; `whoami=sc50837`, `hostname=ln25` |
| 7 | `ssh.cn-zhongwei-1-v6.paracloud.com:22` | Local IPv6 protocol unavailable |
| 9 | `ssh.cn-zhongwei-1.paracloud.com:2222` | TCP OPEN; SSH login not tested after earlier candidate succeeded |
| 11 | `ssh.cn-zhongwei-1-v6.paracloud.com:2222` | Local IPv6 protocol unavailable |
| 13 | `ssh.cn-zhongwei-cstnet.paracloud.com:22` | TCP timeout |
| 15 | `ssh.cn-zhongwei-cstnet-v6.paracloud.com:22` | Local IPv6 protocol unavailable |
| 17 | `ssh.cn-beijing.paracloud.com:22` | DNS error |
| 19 | `ssh.paracloud.com:2222` | TCP OPEN; SSH login not tested after earlier candidate succeeded |

The historical result above was gathered with SSPNET core/TUN not running. It must not be assumed to predict results when SSPNET is active. A separate 2026-11-29 test confirmed that the current Zhongwei alias also logged in successfully while SSPNET and its Meta Tunnel were running, with DNS returning a Fake-IP routed through TUN. **Do not turn SSPNET off to make SSH work.** Always test using the network state the user has chosen.

Do not use the unverified literal IP `47.94.16.87`; it is not one of the currently verified hostnames and must not be substituted for the route-file list. Never infer an endpoint IP from an old, masked report.

## Required invocation

Always use the dedicated config file so unrelated SSH configuration (including UCAS entries) is isolated:

~~~powershell
$SshExe = "$env:WINDIR\System32\OpenSSH\ssh.exe"
$ScpExe = "$env:WINDIR\System32\OpenSSH\scp.exe"
$SshConfig = Join-Path $env:USERPROFILE ".ssh\config_bscc_a"

& $SshExe -F $SshConfig -G bscc-a
& $SshExe -F $SshConfig bscc-a "whoami; hostname -f; pwd -P"
~~~

Expected username is sc50837. Hostname is dynamic.

For file transfer:

~~~powershell
& $ScpExe -F $SshConfig "$LocalFile" "bscc-a:$RemoteDirectory/"
~~~

Do not invoke the alias without -F config_bscc_a in automated workflows. Do not append a BSCC entry to the default ~/.ssh/config, rewrite existing entries, or alter another service's key.

## SSH-agent behavior

The local config allows the Windows OpenSSH agent to provide the unlocked Ed25519 key. The user has configured ssh-agent to start automatically and AddKeysToAgent is enabled in the dedicated config.

A helper may verify the loaded key with:

~~~powershell
ssh-add -l
~~~

If the key is absent, ask the user to unlock it locally using ssh-add with the local key path. Never ask the user to send a passphrase in chat, never store it, and never write it to a file. A Windows restart may require the key to be added to the agent again. Non-interactive helpers should use BatchMode=yes and report the missing agent key rather than block on an interactive prompt.

If Antigravity is running under a different Windows account, WSL, container, or isolated execution environment, it may not see the same Windows agent or SSH config. Verify the executable, user context, config path, and a read-only identity command before assuming agent reuse.

## Host-key and authentication troubleshooting

The expected server RSA fingerprint is:

~~~text
SHA256:UsQxLMhhInxyp2gEfcYBUMBiJP2Pcfp+4LliI03orZ0
~~~

The fingerprint was checked against the gateway endpoint and stored in the dedicated known-hosts file. StrictHostKeyChecking is enabled. Do not disable it to bypass a changed or missing host key.

The local Ed25519 key pair fingerprint is:

~~~text
SHA256:4K7mFKtsjD0fNO3pfMUW4mr9KdBzydESphwSTBHAnzI
~~~

This fingerprint is not a password or secret. Never print the private key itself.

If login fails:
1. If the failure is DNS, TCP timeout/refusal/reset, or SSH transport/banner failure, immediately perform the mandatory endpoint rotation using `F:\cp2k practical\Beilong_HPC\route.txt`; do not stop after one failed gateway.
2. Check the exact dedicated config with ssh -G -F config_bscc_a bscc-a.
3. Check ssh-agent state with ssh-add -l; never request the passphrase in chat.
4. Check the gateway and host-key error. Stop on a host-key mismatch; never disable host-key checking.
5. Use -vv only when the concise error does not identify DNS, routing, key selection, host identity, or authentication.
6. Do not repeatedly retry credentials or modify the server's authentication configuration. Do not regenerate the key merely because one gateway failed.

## Verified remote identity

A successful session returned:

~~~text
whoami: sc50837
hostname -f: ln25 or ln27 in the 2026-11-29 verified sessions, depending on the session
SSH endpoint: ssh.cn-zhongwei-1.paracloud.com:22 (last verified active gateway; use route-file rotation on failure)
~~~

The gateway can allocate different login nodes. This is expected.

## Storage and connectivity notes

- The user's HOME was observed as /public1/home/sc50837.
- The user reported a nominal default storage quota of 500 GB. Confirm the effective quota on the actual project filesystem with lfs quota; do not treat 500 GB as a verified current quota.
- The verified Modules initialization path for the observed /public1 mount is /public1/soft/modules/module.sh.
- /public3 and /public4 module paths were previously supplied as possible mounts; verify the actual working-directory prefix and readability before using them.
- The login node has an internet proxy available according to the user's observation. Compute nodes do not have direct internet access. Do not assume a login-node proxy is inherited by batch jobs or embed proxy credentials in scripts.
