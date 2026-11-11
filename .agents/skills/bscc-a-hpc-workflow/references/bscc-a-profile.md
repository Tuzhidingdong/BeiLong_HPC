# BSCC-A connection profile

This file records the connection validated on 2026-11-11 and separates confirmed workstation/login facts from values that still require live discovery.

## Verified Windows client

| Item | Value | Status |
|---|---|---|
| OS / shell | Windows / PowerShell | User supplied and used |
| SSH executable | %WINDIR%\System32\OpenSSH\ssh.exe | Located and used successfully |
| Dedicated SSH config | %USERPROFILE%\.ssh\config_bscc_a | Created and tested |
| Local alias | bscc-a | Successful connection |
| Private key file | %USERPROFILE%\.ssh\id_ed25519_bscc_a | Local-only; never copy to repository or cluster |
| Known-hosts file | %USERPROFILE%\.ssh\known_hosts_paracloud_hk | Dedicated file; strict host-key check passed |
| Host-key fingerprint | SHA256:UsQxLMhhInxyp2gEfcYBUMBiJP2Pcfp+4LliI03orZ0 | Verified against official ParaCloud SSH endpoint |
| User public-key fingerprint | SHA256:4K7mFKtsjD0fNO3pfMUW4mr9KdBzydESphwSTBHAnzI | Local key-pair match and server-side authorized-key match verified |
| SSH Agent | Windows ssh-agent, Automatic and Running | Configured; key can be added with ssh-add after restart |

No private key or passphrase is stored in this repository. Public fingerprints are identifiers, not key material.

## Official connection endpoint

| Item | Value | Status |
|---|---|---|
| Provider entry point | ssh.cn-hongkong-1.paracloud.com | Official endpoint supplied by BSCC/ParaCloud console |
| Port | 22 | Validated |
| SSH login name | sc50837@BSCC-A | Validated |
| Linux identity | sc50837 | whoami verified |
| Endpoint host key | SHA256:UsQxLMhhInxyp2gEfcYBUMBiJP2Pcfp+4LliI03orZ0 | Strict checking succeeded |
| DNS result observed | 198.18.0.251 | Routing detail; do not hard-code |
| Login node | ln23 and ln25 observed | Dynamic; never hard-code |

The SSH endpoint is a gateway. A connection may land on a different login node. Always use the DNS name and alias, not a previously observed node name or resolved IP.

The older endpoint 36.103.203.5, alias beilong-bscc-a, and backup gateway 47.94.16.87 belong to the initial unsuccessful setup attempt. They are not the current route. Do not fall back to them.

## Dedicated SSH configuration

The tested configuration is stored outside the repository at:

**%USERPROFILE%\.ssh\config_bscc_a**

Use it explicitly for every connection:

~~~powershell
$Ssh = "$env:WINDIR\System32\OpenSSH\ssh.exe"
$Scp = "$env:WINDIR\System32\OpenSSH\scp.exe"
$SshConfig = "$env:USERPROFILE\.ssh\config_bscc_a"

& $Ssh -F $SshConfig -G bscc-a |
    Select-String '^(hostname|user|port|identityfile|identitiesonly|stricthostkeychecking|userknownhostsfile) '

& $Ssh -F $SshConfig bscc-a "whoami; hostname -f; pwd -P"
~~~

The effective configuration should keep:
- HostName: ssh.cn-hongkong-1.paracloud.com
- Port: 22
- User: sc50837@BSCC-A
- IdentityFile: %USERPROFILE%\.ssh\id_ed25519_bscc_a
- IdentitiesOnly: yes
- AddKeysToAgent: yes
- no IdentityAgent none
- StrictHostKeyChecking: yes
- UserKnownHostsFile: %USERPROFILE%\.ssh\known_hosts_paracloud_hk

Do not copy this workstation config into the repository.

## Agent and passphrase behavior

The private key is encrypted with a local passphrase. Windows ssh-agent is configured to start automatically. After a restart or when the expected key is absent, the user can unlock it locally:

~~~powershell
& "$env:WINDIR\System32\OpenSSH\ssh-add.exe" "$env:USERPROFILE\.ssh\id_ed25519_bscc_a"
& "$env:WINDIR\System32\OpenSSH\ssh-add.exe" -l
~~~

Enter the passphrase only in the local prompt. Do not send it to an Agent or store it in files. With the key loaded, SSH should not prompt for the key passphrase in that Windows user session.

Antigravity must use the same Windows account and Windows OpenSSH Agent. A WSL/Linux process, another Windows account, or isolated execution environment may not see this Agent; validate separately rather than assuming passphrase-free access.

## Credential and configuration isolation

- Do not read or modify %USERPROFILE%\.ssh\config for routine BSCC operations.
- Do not edit the UCAS SSH alias, its key, or its known-hosts entries.
- Always pass -F config_bscc_a; do not use the global SSH config implicitly.
- Never print private-key contents, passphrases, passwords, or Agent internals.
- Never put credentials, private-key files, or machine-specific SSH config files in Git.
