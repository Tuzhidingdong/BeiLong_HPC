# BSCC-A SSH connection validation — 2026-11-11

## Result

**PASS — workstation SSH public-key authentication through the dedicated ParaCloud gateway alias.**

This validation was performed from the owner's Windows workstation using Windows OpenSSH. It validates the workstation-to-login-gateway connection only. It does not validate SCP transfer, Slurm submission, software modules, or a scientific application.

## Verified endpoint and host identity

| Item | Observed value |
|---|---|
| Dedicated local alias | bscc-a |
| Dedicated SSH config | %USERPROFILE%\.ssh\config_bscc_a |
| Endpoint | ssh.cn-hongkong-1.paracloud.com |
| Port | 22 |
| SSH login name | sc50837@BSCC-A |
| Linux identity | sc50837 |
| Host-key fingerprint | SHA256:UsQxLMhhInxyp2gEfcYBUMBiJP2Pcfp+4LliI03orZ0 |
| Host-key algorithm/size | RSA, 3072 bit |
| Local Ed25519 public-key fingerprint | SHA256:4K7mFKtsjD0fNO3pfMUW4mr9KdBzydESphwSTBHAnzI |
| Dedicated known-hosts file | %USERPROFILE%\.ssh\known_hosts_paracloud_hk |

The host key was checked against the expected fingerprint and stored in the dedicated known-hosts file. Strict host-key checking is enabled. The local private key is passphrase-protected and remains on the Windows workstation.

## Successful identity observations

A successful SSH session reported:

~~~text
whoami: sc50837
hostname -f: ln23
~~~

A later connection through the alias reported:

~~~text
whoami: sc50837
hostname -f: ln25
~~~

The login node changes between sessions because the gateway assigns one dynamically. Do not hard-code an ln23/ln24/ln25 hostname.

## SSH-agent

The owner enabled the Windows OpenSSH ssh-agent service for automatic startup, removed the agent-disabling option from the dedicated config, enabled AddKeysToAgent, and added the local Ed25519 key to the agent. The key can then be reused by processes running in the same Windows user/session context. After a Windows restart it may need to be re-added. Other execution contexts (WSL, containers, another Windows user, isolated Agent runtime) must be checked separately.

## Isolation and credentials

- The dedicated config is config_bscc_a.
- The dedicated known-hosts file is known_hosts_paracloud_hk.
- All BSCC operations must invoke Windows OpenSSH with -F config_bscc_a.
- The original default ~/.ssh/config and UCAS key/configuration were not modified by this setup.
- No private key contents, passphrase, or password are stored in this repository.

## BSCC-A facts observed in the same configuration session

- Linux home: /public1/home/sc50837.
- Working mount: /public1.
- Modules initialization used: /public1/soft/modules/module.sh.
- The owner observed login nodes ln23, ln24, and ln25 in separate sessions.
- The owner reported a nominal 500 GB storage quota; the effective quota on a specific filesystem still requires lfs quota verification.
- The owner reported that the login node has an internet proxy and compute nodes do not have direct internet access.
- Partition names and capacities observed by the owner are summarized in references/slurm-and-storage.md; account ACLs and availability still require fresh discovery.

## Not yet validated

| Capability | Status |
|---|---|
| SSH public-key authentication through dedicated alias | PASS |
| Host-key fingerprint verification | PASS |
| Local key-pair fingerprint match | PASS |
| Windows ssh-agent reuse | Configured by owner; validate from each Agent execution context |
| SCP upload/download and SHA-256 round trip | NOT TESTED |
| Slurm account/QoS association | NOT RECORDED |
| Current partition ACLs and limits | NOT FULLY VERIFIED |
| Effective quota on selected project filesystem | NOT RECORDED |
| Scientific software modules and executables | NOT VALIDATED |
| Slurm smoke job | NOT SUBMITTED |
| Production scientific calculation | NOT SUBMITTED |

No remote job was submitted as part of this SSH validation.
