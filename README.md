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
├── docs/
│   └── callable-interface.md
├── schemas/
│   ├── pipeline-hpc-call-1.0.0.request.schema.json
│   └── pipeline-hpc-call-1.0.0.response.schema.json
├── tests/
│   ├── smoke/
│   │   └── cp2k-2025.2-h2/
│   ├── batch/
│   │   ├── README.md
│   │   └── software-batch-v2/
│   │       ├── submit-all.sh
│   │       ├── collect-results.sh
│   │       └── one sub.sh per application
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

## Direct callable interface

This repository exposes the BeiLong workflow through the local Python entry point `.agents/skills/bscc-a-hpc-workflow/scripts/bscc_a_interface.py`. Pipeline invokes that executable directly; it does not call OpenCode/Agent runtime and does not reproduce SSH/SCP/Slurm/job-record logic.

```powershell
$Python = (Get-Command python -ErrorAction Stop).Source
$Interface = Join-Path (Get-Location) ".agents\skills\bscc-a-hpc-workflow\scripts\bscc_a_interface.py"
& $Python $Interface capabilities
& $Python $Interface preflight --request "$RequestFile"
& $Python $Interface validate_input --request "$RequestFile"
```

The shared contract is `pipeline-hpc-call/1.0.0`; request/response schemas and the complete CLI, digest, state, exit-code, authorization, idempotency and recovery contract are in [docs/callable-interface.md](docs/callable-interface.md). Supported operations are `capabilities`, `preflight`, `validate_input`, `prepare`, `submit`, `status`, `reconcile` and `collect`. The interface reuses the existing Skill workflow and `bscc_a_job_record.py` job-record machinery.

The read-only `validate_input` operation stages only the selected CP2K deck/dependencies into a temporary private directory, runs CP2K `--version` and `--check -i`, captures the executable SHA-256, and removes only that temporary directory. It does not write a job record or submit a calculation. `prepare` creates the batch script inside BeiLong from a local `launch_command_template` and owner-approved resource profile; Pipeline never renders or sends a Slurm script.

Copy `templates/project-config/callable-config.example.json` to the ignored active-project path `<project>/.agents/skills/bscc-a-hpc-workflow/.hpc/callable-config.json` and add only owner-approved local profiles. The example intentionally defines no guessed defaults. The ignored `.hpc/callable-scripts/` directory stores the deterministic local generated script.

**Authorization:** callable `submit` verifies the pre-existing USER_SUPPLIED authorization record and validation report stored locally. It checks their canonical SHA-256 digests and exact package, operation, case, deck/dependency, CP2K executable, backend and resource bindings before any remote submit action. It works in a headless child process and fails closed for missing, stale or mismatched receipt files. The source record explicitly labels its actor as a declared local identity, not a cryptographically authenticated person; this mechanism verifies persisted approval evidence and bindings, not a digital signature.

**Output handoff:** `collect` retains the opaque `beilong-output:` reference and now also returns a same-workstation `local_path` for each downloaded regular non-symlink output, together with its exact SHA-256. The response builder rechecks the file bytes before exposing the locator; Pipeline must independently recompute the digest before registering a Data_analysis Artifact. Treat local paths as private process data and never log or publish them.

The tests and CI use synthetic files and mocked remote commands only. CI never connects to BSCC-A or submits a Slurm job.

## Verified workstation connection

The project owner's successful connection uses the dedicated Windows OpenSSH config:

- Alias: `bscc-a`
- Config: `%USERPROFILE%\.ssh\config_bscc_a`
- Last verified active gateway: `<configured-gateway>:22`
- Gateway rotation list: `<workspace>\route.txt` (read on the Windows workstation whenever the current gateway fails)
- Login: `<resolved-ssh-user>@BSCC-A`
- Linux account: `<resolved-ssh-user>`

Always pass the dedicated config explicitly:

~~~powershell
$SshExe = "$env:WINDIR\System32\OpenSSH\ssh.exe"
$SshConfig = Join-Path $env:USERPROFILE ".ssh\config_bscc_a"
& $SshExe -F $SshConfig bscc-a "whoami; hostname -f; pwd -P"
~~~

The gateway assigns login nodes dynamically. Never hard-code ln23/ln24/ln25/ln27 or an internal login-node address. If the configured gateway fails, do not stop at “cannot connect”: read the local route list at `<workspace>\route.txt`, fast-screen only its listed host/port pairs with a 3-second TCP timeout, then try OPEN entries with the existing key and verify the trusted host-key fingerprint. Keep SSPNET and the current network state unchanged. The dedicated config keeps this connection isolated from other SSH services such as UCAS.

## Mandatory remote workspace boundary and privacy defaults

All BSCC-A files managed by this project must remain under `/public1/home/<resolved-ssh-user>/wcl`. This includes staged inputs, scratch, logs, results, temporary files, and metadata. Do not place project files directly under `/public1/home/<resolved-ssh-user>` or outside `wcl`.

New operational files use visible (non-dot-prefixed) directories:

~~~text
/public1/home/<resolved-ssh-user>/wcl/
└── hpc/
    ├── jobs/
    │   └── <opaque-run-id>/
    ├── logs/
    ├── records/
    ├── inputs/
    ├── outputs/
    ├── cache/
    └── tmp/
~~~

Do not create new hidden directories under `wcl`. The existing `.hpc` tree contains historical files and is not a temporary directory; preserve it until its contents and active-job references have been checked and a separate migration is approved. Do not move or delete it as part of installing this Skill update.

Every new Slurm batch script must use exactly `#SBATCH --job-name=wcl`. Do not include a software, project, chemical/system, method, or workload identifier in the Slurm job name or scheduler-visible log paths. Use generic log names such as `wcl-%j.out` and `wcl-%j.err` under `wcl/hpc/logs/`. Use an opaque, non-descriptive run-ID directory for the Slurm working directory because scheduler details may expose it. Set `umask 077` in the submitting shell before `sbatch` and again in the batch script; ensure `hpc/logs/` exists with mode 700 before submission. New private directories should be mode 700 and ordinary files mode 600. Do not recursively chmod existing trees. A generic job name does not hide the account, partition, resource request, elapsed time, or other scheduler metadata.

## Live environment and smoke-test evidence (2026-11-12)

- Slurm 23.11.8; verified account association `<account-from-live-association>` / QoS `normal`.
- Inspected `amd_test`, `amd_256`, `MS1`, and `MS2`; their reported ACLs allowed all accounts/QoS and each reported `Default=NO`. These are timestamped observations, not a permanent service guarantee.
- Modules initialization for the verified `/public1` workspace: `/public1/soft/modules/module.sh`.
- CP2K 2025.1 and 2025.2 each completed a minimal H2 PBE calculation in a one-node, 64-task Slurm allocation (Jobs 12476272 and 12476273).
- Gaussian 16 (Job 12476275), LAMMPS (Job 12476277), and ORCA 5.0.1 (Job 12476278) passed minimal Slurm calculations.
- Quantum ESPRESSO (Job 12476280) passed a runtime/help check only; no pseudopotential or SCF calculation was supplied.
- GROMACS 2022.2 subsequently passed module, executable, version, and shared-library checks; full MD smoke remains untested.
- Standalone PLUMED 2.5.4 uses `plumed info --version`; the corrected Slurm smoke remains untested.
- DeePMD's public r0.11 module did not provide a usable Python 3 path for the attempted import. Private account-level setup is deferred until needed.

The v1 Job 12475257 failures were caused by the smoke-test harness (`set -u` vs. unset Modules `PAMENV`, plus Gaussian `g16root` setup), not nine proven application failures. The corrected v2 suite was uploaded, SHA-256 verified, syntax-checked, and submitted once. Its complete job matrix is in `tests/batch/software-batch-v2/README.md`. Do not rerun its dispatcher or overwrite its remote records.

## Workflow and safety defaults

- Resolve the active local project root; do not hard-code a previous project's path.
- Keep every created/uploaded/executed/retained BSCC-A project artifact under `/public1/home/<resolved-ssh-user>/wcl`.
- Use SSH/SCP only through the dedicated `config_bscc_a`; upload only inventoried inputs and verify SHA-256 on both sides.
- Run calculations through Slurm, never directly on login nodes.
- A scientific application PASS requires scheduler COMPLETED/0:0, its normal-termination marker, and expected output artifacts.
- Module load, version-banner execution, compute-node execution, single-node smoke, and production validation are distinct evidence levels.
- **Repeat submissions use a fast preflight:** validate the `wcl` target, check only the requested partition's live state/time limit, verify the current input and resource/script, and reuse the recorded software profile. Evaluate `amd_256` first; use `amd_test` only when the task fits its 30-minute limit and the preferred partition is unsuitable/unavailable or explicitly requested. Do not repeat full-node inventory, `sacctmgr`, quota scans, broad `module avail/show`, or `ldd` for unchanged configurations.
- **SSH lifecycle:** direct Windows OpenSSH sessions need no VS Code Server cleanup after normal exit. If VS Code Remote-SSH was used, run `Remote-SSH: Kill VS Code Server on Host...` after finishing; this does not cancel Slurm jobs. Never use broad process-kill commands for cleanup.
- Run deeper checks only when a new cluster/account/partition/software version is introduced or the relevant step fails.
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

- SSH public-key login, live account/QoS association, inspected partition policy, and version/module checks are confirmed.
- The v2 bundle upload was verified with SHA-256 on the cluster, and all 11 shell scripts passed remote `bash -n`.
- CP2K 2025.1/2025.2, Gaussian 16, LAMMPS, and ORCA 5.0.1 passed minimal Slurm calculation tests. QE passed runtime-only validation.
- SCP upload is verified; a separate SCP download round-trip has not yet been recorded.
- Multi-node MPI, production-scale performance, PLUMED-enabled CP2K behavior, GROMACS MD smoke, corrected PLUMED Slurm smoke, and DeePMD account environment remain unvalidated/deferred.
- GitHub has not reported a successful hosted test run for the closeout changes. The earlier Actions attempt (run 43149927072) failed at the workflow-structure stage with an empty `jobs.steps` definition and did not execute repository tests. Run any local helper unit tests available in the checkout during deployment; do not treat the absent hosted status as a pass.

## Scope

This repository provides a BSCC-A-specific Agent Skill, dedicated SSH operating instructions, read-only discovery, storage-aware Modules guidance, Slurm templates, local job ledger, conservative resource advisor, bounded diagnosis helpers, and reproducible validation procedures. It does not install software, invent production resource requests, guarantee application performance, or make scientific-validity decisions.
