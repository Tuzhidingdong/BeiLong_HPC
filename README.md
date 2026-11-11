# BeiLong HPC Remote Workflow (BSCC-A)

A project-local Agent Skill for operating the Beijing Super Cloud Computing Center (BSCC) A partition from a Windows/PowerShell workstation. Its layered workflow follows [UCAS_hpc](https://github.com/Tuzhidingdong/UCAS_hpc), while keeping BeiLong connection, storage, module, Slurm, and resource facts cluster-specific.

The active local project remains authoritative. BSCC-A is the remote execution environment.

## Repository layout

~~~text
BeiLong_HPC/
├── .agents/skills/bscc-a-hpc-workflow/
│   ├── SKILL.md
│   ├── references/
│   │   ├── bscc-a-profile.md
│   │   ├── slurm-and-storage.md
│   │   ├── software-environment.md
│   │   └── advanced-operations.md
│   ├── scripts/
│   │   ├── bscc_a_probe.sh
│   │   ├── bscc_a_module_inventory.sh
│   │   ├── bscc_a_job_record.py
│   │   ├── bscc_a_resource_advisor.py
│   │   ├── bscc_a_job_diagnose.sh
│   │   ├── job_status.sh
│   │   ├── log_tail.sh
│   │   └── normalize_slurm.ps1
│   └── templates/
│       ├── project-config/hpc-project.example.json
│       └── slurm/bscc-a-smoke.slurm
├── tests/
│   ├── smoke/
│   ├── unit/
│   └── validation/
├── install.ps1
└── README.md
~~~

## Install into a local project

If the repository itself is the active workspace, the Skill is already located at .agents/skills/bscc-a-hpc-workflow.

To copy it into another local project:

~~~powershell
.\install.ps1 -WorkspacePath "F:\path\to\active-project"
~~~

To update an existing installed copy after pulling newer repository changes:

~~~powershell
git pull origin main
.\install.ps1 -WorkspacePath "F:\path\to\active-project" -Force
~~~

The installer copies the Skill directory only. It does not alter SSH configuration, contact BSCC, upload files, install software, or submit jobs. With -Force it overlays tracked Skill files but does not delete unrelated local files or the local .hpc job ledger.

## Verified connection

The validated workstation connection is:

| Setting | Value |
|---|---|
| SSH alias | bscc-a |
| Dedicated config | %USERPROFILE%\.ssh\config_bscc_a |
| Official entry point | ssh.cn-hongkong-1.paracloud.com |
| Port | 22 |
| SSH login | sc50837@BSCC-A |
| Linux identity | sc50837 |
| Dedicated known-hosts | %USERPROFILE%\.ssh\known_hosts_paracloud_hk |
| Authentication | Local Ed25519 key through Windows OpenSSH ssh-agent |

Always invoke SSH and SCP with the dedicated config explicitly:

~~~powershell
$Ssh = "$env:WINDIR\System32\OpenSSH\ssh.exe"
$Scp = "$env:WINDIR\System32\OpenSSH\scp.exe"
$SshConfig = "$env:USERPROFILE\.ssh\config_bscc_a"

& $Ssh -F $SshConfig bscc-a "whoami; hostname -f; pwd -P"
~~~

The official endpoint may assign a different login node for each connection. Do not hard-code ln23/ln24/ln25 or the resolved gateway IP. Do not use the old 36.103.203.5 endpoint, the old beilong-bscc-a alias, or the backup gateway from the failed initial setup.

The local key passphrase is handled by the Windows SSH Agent. After a Windows restart, the user may need to unlock the key locally once with ssh-add. Never store credentials in this repository. The Skill does not modify the user's global SSH config or UCAS connection.

## First baseline and normal use

For initial environment discovery, use the relevant read-only commands or the full read-only probe from the agreed remote project directory. Do not use the full probe for a narrow question.

~~~powershell
$Probe = (Resolve-Path ".\.agents\skills\bscc-a-hpc-workflow\scripts\bscc_a_probe.sh").Path
$Ssh = "$env:WINDIR\System32\OpenSSH\ssh.exe"
$SshConfig = "$env:USERPROFILE\.ssh\config_bscc_a"
$cmd = '"' + $Ssh + '" -F "' + $SshConfig + '" bscc-a bash -s < "' + $Probe + '"'
cmd.exe /d /c $cmd
~~~

The probe is read-only. It inspects identity, Slurm partitions/account association, queue, target filesystem/quota, the confirmed /public1 Modules initialization, and the supplied mpi/oneAPI/2022.1 candidate. It does not upload files or submit jobs.

## BSCC-A-specific operating facts

- Home observed after successful login: /public1/home/sc50837.
- Confirmed module initialization for /public1: /public1/soft/modules/module.sh.
- Partitions observed by the user: amd_256, amd_512, amd_1T, amd_2T, amd_test, amd_16core, amd_fast. Always recheck account access, resource policy, and current availability live.
- amd_test was observed with a 30-minute wall-time cap; this does not prove account access.
- The user-reported nominal/default quota is 500 GB; verify quota on the actual project filesystem.
- Never run scientific calculations on login nodes. Site guidance allows at most two parallel processes for login-node compilation.
- Compute nodes have no general external internet access in the user's observations.
- No default Slurm account, QoS, or default partition is assumed.
- mpi/oneAPI/2022.1 is a candidate module, not a validated application module.
- Do not infer GPU support from partition names or visible devices.

See the references for precise operational constraints and validation labels.

## Local job history and resource advice

After sbatch returns a Job ID, scripts/bscc_a_job_record.py creates a local record containing explicit input/script SHA-256 hashes, requested resources, the remote directory, scheduler observations, application marker status, and retrieved result hashes.

Records are stored in the active project's Skill directory under .hpc/job-records and are excluded from Git. The sync command queries Slurm using the same dedicated SSH config. scripts/bscc_a_resource_advisor.py uses only successful production records matching the exact software, module, and workload class. Smoke/benchmark runs are never used as production resource evidence. Multi-task MaxRSS is not misrepresented as whole-job memory.

The diagnosis helper reads one Job ID and explicitly named logs with a bounded scan. It never cancels, deletes, or retries work.

## Tests and validation

Run local helper unit tests from the repository root:

~~~powershell
python -m unittest discover -s tests/unit -v
~~~

The optional end-to-end transfer/Slurm test is documented in tests/smoke/README.md. It has not yet been submitted; do not run it unless the user explicitly authorizes it and live account/partition checks pass.

The successful SSH/login observations are recorded in [the 2026-11-11 validation report](tests/validation/2026-11-11-connection-and-discovery.md). The earlier acceptance-attempt report is historical and describes the pre-authentication failure; it is superseded for current connection status.

## Safety defaults

- Never run substantial calculations on a login node.
- Never submit a smoke test or benchmark just because the Skill was installed.
- Never guess a Slurm account, QoS, partition, software module, remote project root, or storage mount.
- Never upload an entire workspace by default.
- Never delete remote data, overwrite files, change permissions, or cancel jobs without explicit authorization.
- Never download entire trajectories/checkpoint trees by default.
- Never commit private keys, passphrases, passwords, tokens, or machine-specific SSH config.
- Never treat Slurm completion alone as proof of scientific success.
