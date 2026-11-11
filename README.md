# BeiLong HPC Remote Workflow (BSCC-A)

A project-local Agent Skill for operating Beijing Super Cloud Computing Center (BSCC-A) from a Windows/PowerShell workstation. It follows the layered design of [UCAS_hpc](https://github.com/Tuzhidingdong/UCAS_hpc), while keeping BSCC-specific connection, storage, software and Slurm facts separate.

The active local scientific project remains authoritative. BSCC-A is the remote execution target, not the development workspace.

## Repository layout

~~~text
BeiLong_HPC/
├── .agents/skills/bscc-a-hpc-workflow/
│   ├── SKILL.md
│   ├── references/
│   ├── scripts/
│   └── templates/
├── tests/
│   ├── smoke/
│   │   └── cp2k-2025.2-h2/
│   ├── batch/
│   │   ├── README.md
│   │   └── run-batch-smoke.slurm
│   └── unit/
├── .gitattributes
├── .gitignore
├── install.ps1
└── README.md
~~~

## Install into a local project

~~~powershell
git clone https://github.com/Tuzhidingdong/BeiLong_HPC.git
Set-Location .\BeiLong_HPC
.\install.ps1 -WorkspacePath "F:\path\to\your\scientific-project"
~~~

The installer copies the Skill into `<workspace>/.agents/skills/bscc-a-hpc-workflow/`. To update an existing installed copy after pulling repository changes:

~~~powershell
git pull origin main
.\install.ps1 -WorkspacePath "F:\path\to\your\scientific-project" -Force
~~~

The installer preserves unrelated local files, including the local job ledger. It does not alter SSH configuration, connect to BSCC, upload data, install software, or submit jobs. When this repository itself is the active workspace, the Skill is already in the correct location.

## Verified workstation connection

The project owner's successful connection uses the dedicated Windows OpenSSH config:

- Alias: `bscc-a`
- Config: `%USERPROFILE%\.ssh\config_bscc_a`
- Gateway: `ssh.cn-hongkong-1.paracloud.com:22`
- Login: `sc50837@BSCC-A`
- Linux account: `sc50837`

Always pass the dedicated config explicitly:

~~~powershell
$SshExe = "$env:WINDIR\System32\OpenSSH\ssh.exe"
$SshConfig = Join-Path $env:USERPROFILE ".ssh\config_bscc_a"
& $SshExe -F $SshConfig bscc-a "whoami; hostname -f; pwd -P"
~~~

The gateway assigns login nodes dynamically. Never hard-code ln23/ln24/ln25 or an internal login-node address. The dedicated config keeps this connection isolated from other SSH services such as UCAS.

## Mandatory remote workspace boundary

All BSCC-A files managed by this project must remain under `/public1/home/sc50837/wcl`. This includes staged inputs, scratch, logs, results, temporary files, and metadata. Do not place project files directly under `/public1/home/sc50837` or outside `wcl`.

## Live environment evidence (2026-11-11)

- Slurm: 23.11.8.
- Account association: `newbscc-a`; QoS: `normal`.
- Inspected partitions `amd_test`, `amd_256`, `MS1`, and `MS2`: state UP; ACL fields allow ALL accounts and ALL QoS; all reported `Default=NO`.
- `amd_test`: 30-minute maximum wall time; current availability must be checked before submission.
- Modules initialization observed: `/public1/soft/modules/module.sh`.
- CP2K modules 2025.2, 2025.1 and 9.1 all load successfully; their `cp2k.psmp --version` commands return exit code 0, and `ldd` reports no missing shared libraries.
- CP2K 2025.2 is the first single-node smoke-test candidate: GCC 12.2.0, Open MPI 4.1.5, PLUMED2 compile flag.

This is not yet a Slurm application PASS. A one-submission software smoke matrix is now prepared in `tests/batch/`. It follows the owner's previously successful `amd_256`, one-node, 64-task launch pattern and tests CP2K 2025.1/2025.2, ORCA, LAMMPS, GROMACS, Quantum ESPRESSO runtime, DeePMD import, PLUMED CLI, and Gaussian 16 when available. It creates all run data below `wcl/.hpc/validation/`. The test has not yet been submitted.

## Workflow and safety defaults

- Resolve the active local project root; do not hard-code a previous project's path.
- Do not invent a remote project directory or scheduler account.
- Use SSH/SCP only through the dedicated config; upload only inventoried inputs and verify SHA-256 on both sides.
- Run calculations through Slurm, never directly on login nodes.
- A scientific application PASS requires scheduler COMPLETED/0:0, its normal-termination marker, and expected output artifacts.
- Module load, version-banner execution, compute-node execution and production validation are separate evidence levels.
- Use only matching successful production runs for resource advice; smoke tests are excluded.
- Retrieve selected results beside the primary local application input. Do not create a new local results folder or overwrite an existing file silently.
- Never delete remote data, cancel jobs, change SSH settings, or submit work without authorization.

## Local helper tests

Run local-only unit tests from the repository root:

~~~powershell
python -m unittest discover -s tests/unit -v
~~~

These do not connect to BSCC or submit Slurm jobs. Their presence is not a claim that they have passed on the owner's workstation or on a hosted CI runner.

## Validation status

SSH public-key login, live account/QoS association, inspected partition policy, and CP2K module/version checks were confirmed from owner-supplied output on 2026-11-11.

SCP round-trip and CP2K execution in a Slurm compute allocation are still pending. GitHub Actions workflow availability is separate from cluster validation. See the detailed references under `.agents/skills/bscc-a-hpc-workflow/references/`.

## Scope

This repository provides a BSCC-A-specific Agent Skill, dedicated SSH operating instructions, read-only discovery, storage-aware Modules guidance, Slurm templates, local job ledger, conservative resource advisor, bounded diagnosis helpers, and reproducible validation procedures. It does not install software, invent production resource requests, guarantee application performance, or make scientific-validity decisions.
