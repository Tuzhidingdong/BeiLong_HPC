# BeiLong HPC Remote Workflow (BSCC-A)

A project-local Agent Skill for operating the Beijing Super Cloud Computing Center (BSCC), A partition, from a Windows/PowerShell workstation. It follows the layered design of [UCAS_hpc](https://github.com/Tuzhidingdong/UCAS_hpc), but keeps BSCC-specific connection, storage, module, and Slurm facts separate.

The local Windows project remains authoritative. BSCC is the remote execution environment.

## Repository layout

```text
BeiLong_HPC/
├── .agents/skills/bscc-a-hpc-workflow/
│   ├── SKILL.md
│   ├── references/
│   │   ├── bscc-a-profile.md
│   │   ├── slurm-and-storage.md
│   │   └── software-environment.md
│   ├── scripts/
│   │   ├── bscc_a_probe.sh
│   │   └── normalize_slurm.ps1
│   └── templates/
│       ├── project-config/hpc-project.example.json
│       └── slurm/bscc-a-smoke.slurm
├── tests/smoke/README.md
├── .gitattributes
├── .gitignore
├── install.ps1
└── README.md
```

## Local workspace

The initial workstation path supplied for this project is:

```text
F:\cp2k practical\Beilong_HPC
```

When this repository itself is that workspace, the Skill is already in its project-local location and no installation step is needed. To copy the Skill into a different workspace:

```powershell
.\install.ps1 -WorkspacePath "F:\path\to\another-project"
```

Use `-Force` only when intentionally updating an existing installed copy:

```powershell
.\install.ps1 -WorkspacePath "F:\path\to\another-project" -Force
```

The installer only copies local Skill files. It does not alter SSH configuration, connect to BSCC, upload files, install software, or submit jobs. Updating an installed copy preserves unrelated local files in the Skill directory.

## Connection

The Skill uses the local OpenSSH alias `beilong-bscc-a`, targeting the user-supplied primary public endpoint `36.103.203.5:22` as `sc50837`. See [the BSCC-A profile](.agents/skills/bscc-a-hpc-workflow/references/bscc-a-profile.md) for the exact SSH configuration and host-key verification procedure.

The supplied RSA SHA-256 fingerprint must be checked before adding the host key to `known_hosts`. The backup gateway `47.94.16.87` is not silently substituted: verify its host key independently before using it. Never store passwords, private keys, or access tokens in this repository.

## First connection and environment discovery

After configuring the local SSH alias and verifying the host key, run the read-only probe from the intended remote project directory. Windows PowerShell does not support Bash-style `< file` redirection, so use `cmd.exe` for the input redirection:

```powershell
Set-Location "F:\cp2k practical\Beilong_HPC"
$probe = (Resolve-Path ".\.agents\skills\bscc-a-hpc-workflow\scripts\bscc_a_probe.sh").Path
$cmd = 'ssh beilong-bscc-a bash -s < "' + $probe + '"'
cmd.exe /d /c $cmd
```

The probe reports identity, the current storage mount, quota output, Slurm partitions/account associations, and the module environment. It does not submit jobs or modify project files. If the remote project has not yet been assigned to a storage mount, first inspect the available locations and agree on the project root; do not create one by guess.

## Operating defaults

- Use SSH for commands and status; SCP for explicitly selected files.
- Initialize Modules from the storage mount containing the actual working directory: `/public1/soft/modules/module.sh`, `/public3/soft/modules/module.sh`, or `/public4/soft/modules/module.sh`.
- Treat `mpi/oneAPI/2022.1` as a user-supplied candidate module until `module avail`, `module show`, and an application runtime probe confirm it.
- Discover Slurm account, partitions, QoS, limits, and current availability before choosing resources. No account, partition, QoS, or resource default is hard-coded.
- Run substantial calculations through Slurm, never directly on the login node.
- Verify transfers with SHA-256. Do not recursively upload or download by default.
- Download selected outputs directly beside the primary local application input, not into a newly invented results directory. Never overwrite an existing file silently.
- A successful `sbatch` response is not evidence of a successful scientific calculation. Check Slurm accounting and the application's normal-termination evidence.

## Initial validation status

The connection, login-node label, storage/module initialization pattern, username, public endpoint, SSH port, and supplied RSA fingerprint are recorded as **user-supplied configuration**. They have not been live-tested by this repository build.

The user-reported default storage quota is 500 GB; the effective quota for the selected filesystem must still be confirmed. The BSCC Slurm account, valid partitions, QoS, storage mount details, available module catalogue, application builds, and batch launch conventions remain **to be discovered on the live cluster**. The smoke-test procedure is deliberately gated on that discovery and explicit authorization to submit a test job.

## Scope

This first implementation establishes a cluster-specific Skill, read-only discovery helper, Windows line-ending normalizer, project configuration template, and safe minimal Slurm smoke template. It does not claim that any application module or production resource profile has been validated. Extend the software catalogue and application-specific templates only from live evidence.
