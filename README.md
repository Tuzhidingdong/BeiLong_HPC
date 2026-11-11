# BeiLong HPC Remote Workflow (BSCC-A)

A project-local Agent Skill for operating the Beijing Super Cloud Computing Center (BSCC-A) from a Windows/PowerShell workstation. It follows the layered design of [UCAS_hpc](https://github.com/Tuzhidingdong/UCAS_hpc), while keeping BSCC-specific connection, storage, software, and Slurm facts separate.

The active local scientific project remains authoritative. BSCC-A is the remote execution target, not the development workspace.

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
│   │   ├── bscc_a_job_record.py
│   │   ├── bscc_a_resource_advisor.py
│   │   ├── bscc_a_job_diagnose.sh
│   │   ├── bscc_a_log_tail.sh
│   │   └── normalize_slurm.ps1
│   ├── .hpc/.gitignore
│   └── templates/
│       ├── project-config/hpc-project.example.json
│       └── slurm/bscc-a-smoke.slurm
├── tests/
│   ├── smoke/
│   └── unit/
├── .gitattributes
├── .gitignore
├── install.ps1
└── README.md
~~~

## Install into a local project

In Windows PowerShell:

~~~powershell
git clone https://github.com/Tuzhidingdong/BeiLong_HPC.git
Set-Location .\BeiLong_HPC
.\install.ps1 -WorkspacePath "F:\path\to\your\scientific-project"
~~~

The installer copies the Skill into:

~~~text
<workspace>/.agents/skills/bscc-a-hpc-workflow/
~~~

To update an existing installed copy after pulling repository changes:

~~~powershell
git pull origin main
.\install.ps1 -WorkspacePath "F:\path\to\your\scientific-project" -Force
~~~

The installer copies tracked Skill files and preserves unrelated local files, including the local job ledger. It does not alter SSH configuration, connect to BSCC, upload data, install software, or submit jobs. When this repository itself is the active workspace, the Skill is already at its project-local location and no installation step is needed.

## Verified workstation connection

The project owner's successful connection uses the dedicated Windows OpenSSH config:

- Alias: bscc-a
- Dedicated config: %USERPROFILE%\.ssh\config_bscc_a
- Gateway: ssh.cn-hongkong-1.paracloud.com:22
- Login name: sc50837@BSCC-A
- Expected Linux account: sc50837
- Dedicated known-hosts file: %USERPROFILE%\.ssh\known_hosts_paracloud_hk

Always pass the dedicated config explicitly:

~~~powershell
$SshExe = "$env:WINDIR\System32\OpenSSH\ssh.exe"
$SshConfig = Join-Path $env:USERPROFILE ".ssh\config_bscc_a"
& $SshExe -F $SshConfig bscc-a "whoami; hostname -f; pwd -P"
~~~

The gateway assigns login nodes dynamically. Never hard-code ln23, ln24, ln25, or an internal login-node address. The dedicated config and Windows ssh-agent isolate this connection from other SSH services such as UCAS. Never commit a private key or passphrase. See the [connection profile](.agents/skills/bscc-a-hpc-workflow/references/bscc-a-profile.md).

## First discovery and operating model

Run the compact read-only probe from the intended remote project directory only when first discovering the environment or when the site configuration changes. Routine questions should use one targeted command rather than repeating a broad diagnostic.

- Login home observed: /public1/home/sc50837.
- Modules initialization observed for /public1: /public1/soft/modules/module.sh.
- The user reported a nominal default quota of 500 GB; confirm the effective quota on the selected filesystem.
- User-observed partitions include amd_256, amd_512, amd_1T, amd_2T, amd_test, amd_16core, and amd_fast. Query live account permissions, partition policy, limits, and availability before every resource choice.
- Substantial calculations must use Slurm. Do not run production calculations on login nodes; login-node compilation is limited to at most two processes.
- The login node has an internet proxy according to user observation; compute nodes do not have direct internet access.

## Workflow and safety defaults

- Resolve the active local project root; do not hard-code a previous project's path.
- Read the project-local hpc-project.json if present. Do not invent a remote project directory or scheduler account.
- Use SSH for commands/status and SCP for explicitly selected files, always through the dedicated config.
- Upload only inventoried inputs and dependencies; verify SHA-256 on both sides.
- Prepare and inspect Slurm scripts before submission. Do not run calculations directly on login nodes.
- Track each submitted Job ID locally with input/script hashes and synchronize Slurm state read-only.
- A PASS requires both scheduler COMPLETED/0:0 and an application-specific normal-termination marker.
- Use only matching successful production runs for resource advice; smoke tests are excluded.
- Retrieve selected output files beside the primary local application input. Do not create a new local results folder or overwrite an existing file silently.
- Never delete remote data, cancel jobs, change SSH settings, or submit a smoke/production job without the applicable user authorization.
- Never infer GPU support from a partition name or device listing.

## Local helper tests

Run the local-only unit tests from the repository root with:

~~~powershell
python -m unittest discover -s tests/unit -v
~~~

These tests do not connect to BSCC or submit a Slurm job. Their presence is not a claim that they have already passed on the owner's workstation.

## Validation status

The workstation-to-BSCC SSH public-key connection through the dedicated alias has been confirmed by the project owner on 2026-11-11. The host-key fingerprint and Ed25519 public-key fingerprint are recorded in the connection profile.

SCP round-trip, Slurm account/QoS association, current partition ACL/limits, effective project-filesystem quota, available scientific modules, application runtime, and a Slurm smoke job are not yet claimed as validated. The smoke procedure is gated on live discovery and explicit authorization. See [the latest connection validation record](tests/validation/2026-11-11-ssh-connection.md).

## Scope

This repository provides the BSCC-A-specific Agent Skill, SSH profile, read-only discovery, storage-aware Modules guidance, Slurm templates, local job ledger, conservative resource advisor, bounded diagnosis helpers, and validation procedures. It does not install software, invent production resource requests, guarantee application performance, or make scientific-validity decisions.
