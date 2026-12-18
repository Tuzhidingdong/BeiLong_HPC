---
name: bscc-a-hpc-workflow
description: Operate BSCC-A from the active local Windows scientific project using the verified dedicated OpenSSH configuration, storage-aware Environment Modules, Slurm, checksum-verified selective SCP, job records, bounded diagnosis, and selective result retrieval. Use for BSCC-A connection, cluster discovery, software inspection, calculation preparation/submission, job monitoring, and result retrieval.
---

# BSCC-A HPC Remote Workflow

## Mission and operating model

The active local Windows project is authoritative. BSCC-A is a remote compute target, not a remote desktop, mounted drive, or replacement development workspace.

- Local Windows workspace: inspect and prepare scientific inputs, scripts, Python analysis, visualization, and manuscript work.
- Remote BSCC-A: execute approved calculations through Slurm; retain large trajectories, restart files, checkpoints, and bulky outputs on the cluster by default.
- Transport: Windows OpenSSH for commands/status and SCP for explicitly selected files. Use rsync only after confirming it exists at both ends.
- Resolve the active project root from the current Antigravity workspace. Never hard-code this repository path or a previous project's path as the active project.
- Do not move the development workspace to a login node or mount the remote filesystem as a Windows drive.

Read the reference relevant to the task:
- Verified workstation identity, host key, dedicated SSH config, endpoint-rotation list, and failover procedure: [references/bscc-a-profile.md](references/bscc-a-profile.md)
- Slurm partitions, account discovery, storage, submission, monitoring, and transfer: [references/slurm-and-storage.md](references/slurm-and-storage.md)
- Modules initialization and application validation levels: [references/software-environment.md](references/software-environment.md)
- Local job ledger, evidence-based resource advice, and failure triage: [references/advanced-operations.md](references/advanced-operations.md)

## Mandatory remote workspace boundary

The only permitted BSCC-A workspace for this user is `/public1/home/sc50837/wcl`. This is a hard boundary, not a suggested default. Every persistent file or directory created, uploaded, generated, executed, cached, logged, staged, or retrieved by this Skill must be below that path. The sole transient execution-scratch exception is the per-job ORCA scratch created and removed by the checked-in ORCA template: use `${SLURM_TMPDIR}/orca-run-${JOB_TAG}` only for a single-node job when that directory is writable, otherwise use `${WORKDIR}/.orca_run_${JOB_TAG}`. This includes temporary inputs, non-ORCA application scratch, Slurm stdout/stderr, result files, Python caches, and Job records. Never create project files directly under `/public1/home/sc50837` or in sibling directories. Use the visible `/public1/home/sc50837/wcl/hpc/` tree for new Skill-managed remote files. Standard layout: `hpc/jobs/<opaque-run-id>/`, `hpc/logs/`, `hpc/records/`, `hpc/inputs/`, `hpc/outputs/`, `hpc/cache/`, and `hpc/tmp/`. A Slurm job's working directory must use an opaque run ID, never a descriptive project, chemical formula, software, or workload name, because the working directory may be visible in scheduler job details. Do not create new hidden (dot-prefixed) directories under `wcl`, except the private, transient `.orca_run_${JOB_TAG}` fallback created and removed by the checked-in ORCA template. Before any write, resolve the physical path and verify it remains under the allowed root; refuse path traversal and symlink escapes. Existing software installations outside `wcl` may be invoked read-only only when already installed and needed, but do not create or modify their files. Apply `umask 077` before creating project files; create new private directories with mode 700 and ordinary files with mode 600. Do not recursively chmod existing trees. The old `.hpc` tree is historical and must not be renamed, moved, deleted, or rewritten until its contents and active-job references have been inspected and a separate migration is explicitly approved.

## Verified workstation connection

The verified local OpenSSH alias is **bscc-a**. Always invoke it with the dedicated config file:

- SSH config: %USERPROFILE%\.ssh\config_bscc_a
- Last verified active gateway (2026-11-29): ssh.cn-zhongwei-1.paracloud.com:22
- Alternate gateways: read the live workstation list at `F:\cp2k practical\Beilong_HPC\route.txt`; do not treat any gateway as permanently available.
- SSH login name: sc50837@BSCC-A
- Dedicated known-hosts file: %USERPROFILE%\.ssh\known_hosts_paracloud_hk
- Verified server RSA host-key fingerprint: SHA256:UsQxLMhhInxyp2gEfcYBUMBiJP2Pcfp+4LliI03orZ0
- Local Ed25519 public-key fingerprint: SHA256:4K7mFKtsjD0fNO3pfMUW4mr9KdBzydESphwSTBHAnzI

The current login node is assigned dynamically by the gateway. Observed examples include ln23, ln24, and ln25. Never hard-code a login-node hostname or internal address.

### Mandatory endpoint failover and gateway rotation

**A failure at the currently configured gateway is not proof that BSCC-A is unreachable.** Before reporting a connection failure, use the endpoint list maintained on the user's Windows workstation:

`F:\cp2k practical\Beilong_HPC\route.txt`

This file is outside the Skill repository and is the user's local source of truth for the available ParaCloud SSH gateways. Read it on the Windows workstation whenever the configured gateway fails at DNS resolution, TCP connection, timeout, refusal, or SSH transport/banner stage. Never assume the currently configured `HostName` is the only BSCC-A entry, and never stop after one endpoint fails.

Required rotation procedure:

1. **Preserve the current network state.** First record whether SSPNET/TUN, Tailscale, and other VPN/proxy components are running. Do not stop, restart, bypass, or reconfigure them. DNS resolution and TCP tests must use the current system route. A Fake-IP result under SSPNET is not a reason to turn SSPNET off.
2. **Read and parse the current route file.** Enumerate every actual `ssh` command in `route.txt`. Extract the destination hostname from the final destination token and the port from `-p PORT` (default 22). The login token may contain more than one `@` (for example, `sc50837@BSCC-A@hostname`); do not parse the hostname by taking the text after the first `@`. Preserve the file order and do not probe hosts or ports absent from the file.
3. **Fast TCP screening.** Test each listed host/port with a 3-second connect timeout, recording DNS result/address family, status, and elapsed time. Mark each as OPEN, TIMEOUT, DNS_ERROR, REFUSED/RESET, or LOCAL_ADDRESS_FAMILY_ERROR as appropriate. Do not equate TCP OPEN with a working SSH service.
4. **Try reachable candidates in file order.** For each OPEN candidate, use the same dedicated identity and the existing SSH login `sc50837@BSCC-A`; do not create or replace keys. Use a bounded connection timeout and one attempt. A TCP-open endpoint that resets before the SSH banner is a failed candidate; continue to the next OPEN candidate. An authentication failure is not a reason to recreate keys: record the exact stage and continue to other listed candidates where safe.
5. **Verify host identity before trusting a new hostname/port.** Obtain the presented host key and compare its SHA-256 fingerprint to the trusted baseline `SHA256:UsQxLMhhInxyp2gEfcYBUMBiJP2Pcfp+4LliI03orZ0`. Do not use `StrictHostKeyChecking=no`. If the fingerprint differs or cannot be verified, stop on that candidate and do not add/accept it. Only after an exact match may its host-key record be added to the dedicated known-hosts file.
6. **Stop on first real login success.** A candidate is successful only when the remote read-only identity command exits 0 and `whoami` returns `sc50837`; also record `hostname -f` and `pwd -P`. Do not continue scanning after this success.
7. **Persist a successful failover safely.** When the task requires normal future use of alias `bscc-a`, back up the dedicated config, change only `HostName` and `Port` inside `Host bscc-a` to the successfully authenticated endpoint, preserve `User`, `IdentityFile`, host-key checking and all unrelated entries, inspect the minimal diff, and retest the original alias. Roll back exactly if the alias retest fails. Do not edit the global SSH config.
8. **Report useful failure evidence.** If no candidate succeeds, report the per-entry TCP/SSH stage and exact cause. Say “none of the listed endpoints worked in this network state” rather than simply “cannot connect”; do not infer that the cluster or account is down. Do not silently switch to an unlisted IP or hostname.

Last-known route-file contents and the 2026-11-29 observed statuses are recorded in [references/bscc-a-profile.md](references/bscc-a-profile.md). They are historical observations only; always reread the actual route file before probing.

### Mandatory Windows connection invocation

Use the Windows OpenSSH executable and the dedicated config. Do not rely on the default global SSH config: it contains unrelated host rules used by other services and must remain untouched.

~~~powershell
$SshExe = "$env:WINDIR\System32\OpenSSH\ssh.exe"
$ScpExe = "$env:WINDIR\System32\OpenSSH\scp.exe"
$SshConfig = Join-Path $env:USERPROFILE ".ssh\config_bscc_a"

& $SshExe -F $SshConfig bscc-a "whoami; hostname -f; pwd -P"
~~~

Expected login identity is sc50837. The actual login-node name can change between connections.

For SCP, pass the same config explicitly:

~~~powershell
& $ScpExe -F $SshConfig "$LocalFile" "bscc-a:$RemoteDirectory/"
~~~

The Windows ssh-agent is configured to start automatically. The BSCC-A key is loaded into the agent after the user unlocks it locally. For a non-interactive helper, use BatchMode=yes and fail clearly when the agent does not have the key; never request, read, log, or transmit the passphrase. After a Windows restart the key may need to be added again with ssh-add. Never store private-key material or passphrases in this repository.

Never use SSH/SCP without -F config_bscc_a in automated operations, because that can load unrelated global SSH rules. Follow the mandatory endpoint failover procedure above when a gateway fails; a switch is permitted only after the candidate passes the trusted host-key check and real public-key login. The dedicated local config, private key, known-hosts file, and ssh-agent state are workstation configuration and must not be committed.

## Live BSCC-A scheduler facts

Observed on 2026-11-11:
- Slurm 23.11.8.
- Account association: account `newbscc-a`, QoS `normal`.
- The inspected partitions `amd_test`, `amd_256`, `MS1`, and `MS2` allow all accounts and QoS values in their current ACL fields; each reported `Default=NO`.
- `amd_256` is the preferred default partition to evaluate first for new work, subject to a fresh live availability/time-limit check and workload fit.
- `amd_test` is a fallback for short tests that fit its 30-minute limit, not the default. Never choose a partition solely from a historical capacity snapshot.
- Exact limits and the timestamped observations are recorded in [references/slurm-and-storage.md](references/slurm-and-storage.md).

These are observations, not a permanent guarantee. Refresh the target partition's live availability before submission. Re-check account association and partition ACL only at initial setup, after an account/partition change, or when Slurm rejects a request.

## Direct callable interface for Pipeline

The installed Skill exposes a direct local Python entry point at `scripts/bscc_a_interface.py`. Pipeline invokes this executable directly; the production call path does not use OpenCode, Antigravity, a chat Agent or a second scheduler wrapper. The interface delegates to this Skill's BeiLong-specific policies and existing `bscc_a_job_record.py` record machinery.

See the [callable-interface contract](https://github.com/Tuzhidingdong/BeiLong_HPC/blob/main/docs/callable-interface.md), [request schema](https://github.com/Tuzhidingdong/BeiLong_HPC/blob/main/schemas/pipeline-hpc-call-1.0.0.request.schema.json) and [response schema](https://github.com/Tuzhidingdong/BeiLong_HPC/blob/main/schemas/pipeline-hpc-call-1.0.0.response.schema.json).

### Invocation

Configure the executable as an argv array containing the local Python executable and the absolute path to the installed script. Append the operation and private JSON request path; never construct a shell command string.

```powershell
$Python = (Get-Command python -ErrorAction Stop).Source
$Skill = ".agents\skills\bscc-a-hpc-workflow"
& $Python "$Skill\scripts\bscc_a_interface.py" capabilities
& $Python "$Skill\scripts\bscc_a_interface.py" preflight --request "$RequestFile"
& $Python "$Skill\scripts\bscc_a_interface.py" validate_input --request "$RequestFile"
```

Supported operations are `capabilities`, `preflight`, `validate_input`, `prepare`, `submit`, `status`, `reconcile` and `collect`. Every operation except `capabilities` receives one JSON request file. The CLI writes one response object to stdout and diagnostics to stderr. Keep requests private because they contain local file paths.

### Local resource-profile configuration

The request carries a backend-owned resource-profile identifier, not raw Slurm numbers. Copy `templates/project-config/callable-config.example.json` to the ignored active-project file:

```text
<project>/.agents/skills/bscc-a-hpc-workflow/.hpc/callable-config.json
```

For CP2K input validation, the selected local profile must define `software`, the exact `module`, `executable` and `expected_cp2k_version`. For prepare/submit it additionally needs approved `partition`, `nodes`, `ntasks`, `cpus_per_task`, `memory`, optional `time`, optional `account`/`qos`/`gres`, `application_check`, allowed output mappings, and `launch_command_template`. Omission, `null`, an empty string, or `UNLIMITED` means no `#SBATCH --time` directive. This is allowed only when the live partition reports `MaxTime=UNLIMITED`; finite `MaxTime` fails closed and requires an explicit finite time within the partition limit. The allocation then ends naturally when the program exits. The example intentionally has no guessed defaults.

Only these paths/settings are read locally by BeiLong. Do not pass SSH config, credentials, account/QoS or resource numbers from Pipeline. The `.hpc/.gitignore` excludes the callable configuration, local job records, generated `callable-scripts/` and lock files.

### Operation and safety rules

- `preflight` is read-only and can run without a package; it verifies the local BeiLong connection identity and fixed remote workspace boundary.
- `validate_input` stages the exact deck and dependency files into a mode-700 temporary directory under the BeiLong workspace, verifies their SHA-256, loads the configured CP2K module, captures `--version` and executable SHA-256, runs `--check -i` and removes only that temporary directory. It never creates a durable job record, renders a Slurm script or submits work.
- `prepare` rechecks local inputs, renders a privacy-safe Slurm script from the BeiLong-local template and resource profile, selectively uploads inputs/dependencies/script with SHA-256 verification, and writes an intent into the existing job-record directory. It never calls `sbatch`.
- `submit` rechecks staged digests and live partition policy, then requires a verifiable receipt from the existing Skill authorization provider bound to the exact package SHA-256 and calculation operation. The current Skill exposes no callable receipt verifier, so the CLI deliberately blocks every submission with `AUTHORIZATION_RECEIPT_UNVERIFIABLE`; it does not invent a second TTY/string authorization mechanism. Do not add one until the existing authorization path can be verified programmatically.
- Before calling `sbatch`, the intent is persisted as `SUBMISSION_UNKNOWN`. A timeout/lost response can only be resolved with `reconcile`; no repeated submit is allowed.
- `status` uses the existing BeiLong job-record synchronization helper and application checks. `collect` retrieves only selected outputs and verifies SHA-256 without overwriting differing local files.
- No operation changes the default SSH config, deletes existing remote data, cancels jobs or touches Pipeline Issue #225.

The response and typed states are documented in [docs/callable-interface.md](https://github.com/Tuzhidingdong/BeiLong_HPC/blob/main/docs/callable-interface.md). Exit codes: `0` success; `2` invalid request; `3` policy/authorization block; `4` remote operation failure; `5` submission outcome unknown (reconcile only); `6` unexpected local/internal failure.

## Task routing

### Read-only inspection

For a connectivity, identity, queue, job-state, storage, module, or log question, issue the smallest targeted read-only command that answers it. Do not run the full discovery probe repeatedly.

~~~powershell
$SshExe = "$env:WINDIR\System32\OpenSSH\ssh.exe"
$SshConfig = Join-Path $env:USERPROFILE ".ssh\config_bscc_a"

& $SshExe -F $SshConfig bscc-a "squeue -u sc50837"
& $SshExe -F $SshConfig bscc-a "sinfo -o '%P %a %l %D %C'"
~~~

Bound output. Prefer `squeue`, `sacct`, `scontrol show job`, `tail`, `grep`, and targeted `sed` ranges. Never print or download multi-gigabyte output or trajectory files merely to inspect progress.

### Storage-aware Modules initialization

Resolve the actual remote calculation directory with `pwd -P`. For the verified home/project mount under /public1, initialize Modules with:

~~~bash
source /public1/soft/modules/module.sh
~~~

The script also contains conditional handling for /public3 and /public4 because those mounts were previously supplied as possible site locations. Do not choose one from memory: derive it from the actual working directory and confirm the file exists. Do not initialize Modules from the login home when the job runs in a project on another mount. Initialize Modules again inside every non-interactive SSH command and every Slurm batch script.

### Preparing and uploading local inputs

When the user requests a named calculation:

1. Resolve the active local project root and exact primary application input. Inventory only the files referenced by the input.
2. Read the project's hpc-project.json when present. The BSCC-A remote root remains fixed at `/public1/home/sc50837/wcl`; a project config may select only a subdirectory beneath that root and may never override or escape it.
3. Verify that the resolved target remains under `/public1/home/sc50837/wcl`, and that the chosen job directory is new or explicitly approved for reuse. Check filesystem quota/space at initial setup, before unusually large uploads, or after a storage-related error—not on every ordinary submission. Never overwrite remote data silently.
4. Upload an explicit file list with SCP. Do not recursively upload the whole project, hidden folders, unrelated outputs, checkpoints, or local environments by default.
5. For Linux-executed files, normalize a local staging copy to UTF-8 without BOM and LF-only. Never alter the user's original file just to change line endings.
6. Verify each transferred file with SHA-256 on both ends and record the exact input/script hashes.

### Slurm submission

All substantial calculations must run through Slurm. Never run CP2K, DFT/MD, LAMMPS, ORCA, or another production workload directly on a login node.

#### Fast path for ordinary repeat submissions

Reuse the verified connection, account, storage, and software profiles. A new input file is not a reason to repeat full cluster discovery.

1. Confirm the exact active local project/input and intended remote job directory.
2. Resolve the remote directory physically and enforce the `wcl` boundary before writing.
3. Query only the selected partition's current state and time limit:
   ```bash
   sinfo -h -p "$PARTITION" -o '%P %a %l %D %C'
   ```
4. Reuse the previously validated exact module, executable, and launch convention. Load the module inside the batch script; do not repeat `module avail`, `module show`, `ldd`, or dependency inventory for an unchanged software profile.
5. Verify the explicit input list and SHA-256 transfer. Inspect the resource request and complete batch script.
6. Enforce the privacy directives in every generated batch script. Use the reusable header at `.agents/skills/bscc-a-hpc-workflow/templates/slurm-privacy-header.sbatch`: exactly `#SBATCH --job-name=wcl`, generic stdout/stderr paths `wcl-%j.out` and `wcl-%j.err` under `wcl/hpc/logs/`, and an opaque, non-descriptive remote working-directory ID under `wcl/hpc/jobs/`. Set `umask 077` in the submitting shell before `sbatch` and again near the start of the batch script. Ensure `hpc/logs` exists with mode 700 before submission so scheduler-created log files remain inside a private directory. Refuse submission if the job name, working directory, stdout/stderr path, or other scheduler-visible directive exposes workload identity.
7. Submit only when the user has authorized execution. Capture the Job ID returned by `sbatch`.

The current verified account profile is `newbscc-a` / QoS `normal`. Do not run `sacctmgr` on every submission. Refresh it only during initial setup, after an account/QoS/partition change, or when Slurm reports an association or permission error.

The ordinary fast path must not run full-node inventory (`sinfo -N`), full account discovery (`sacctmgr`), quota scans (`lfs quota`), broad module discovery, or dynamic-library scans on every task. These checks add cost without value when the relevant configuration is unchanged.

#### Targeted refresh path

Run only the relevant deeper checks when one of these triggers occurs:
- First use of this cluster, a partition, a software package, or a new software version/build.
- The user changes account, QoS, partition, compiler/MPI stack, or remote storage location.
- Slurm rejects the job for account, QoS, partition, or resource-policy reasons.
- Module loading, executable lookup, shared-library loading, or application startup fails.
- Upload or job creation reports a storage/quota error.

For a policy rejection, refresh the account association and selected partition ACL. For an application launch error, inspect only that software's module, executable, dependencies, and launch line. For a storage error, inspect only the target filesystem and quota. Do not turn one local failure into a full-cluster diagnostic sweep.

A prepared smoke-test template is not proof that a job has been submitted. Preserve all existing data.

#### ORCA concurrent-job scratch and exit contract

Every ORCA job, especially concurrent jobs, must use the checked-in `.agents/skills/bscc-a-hpc-workflow/templates/slurm/bscc-a-orca.slurm` template. Do not hand-write an ORCA batch script, run ORCA in place in the input/job directory, or share a scratch directory between jobs. The template gives each job a private, job-tagged scratch directory, exports both `TMPDIR` and `ORCA_TMPDIR`, stages only the primary input and same-directory regular `.xyz`, `.gbw`, `.hess`, `.cmp`, `.bas`, `.pot`, and `.pc` sidecars, and returns non-temporary artifacts while excluding `*.tmp` and `*SHARKINP*`. Its exit trap removes scratch without changing ORCA's original exit status. A nonzero ORCA status must be propagated unchanged; status 0 is accepted only when stdout contains `ORCA TERMINATED NORMALLY`, otherwise the script exits 12. Invoke the absolute executable resolved by `which orca` directly; never wrap ORCA in `mpirun` or `srun`.

### Monitoring and scientific success

Use Slurm as the scheduler source of truth:

~~~bash
squeue -j JOB_ID
scontrol show job JOB_ID
sacct -X -j JOB_ID --format=JobIDRaw,JobName,Partition,State,Elapsed,AllocCPUS,ReqMem,ExitCode
~~~

A job disappearing from `squeue` is not proof of success. For CP2K require scheduler COMPLETED with exit code 0:0, the `PROGRAM ENDED AT` normal-termination marker, and the expected output artifact. A tiny smoke test validates only that test's execution path; it does not establish production-scale performance or scientific correctness.

### Result retrieval

Default local destination is the directory containing the primary local application input. Do not create a separate local results/output/download directory by default.

1. Retrieve only selected results into the primary input's parent directory.
2. Keep large trajectories, restart files, and checkpoints on BSCC storage unless explicitly requested.
3. Use SCP for an explicit file list and verify SHA-256 locally.
4. Never overwrite an existing local file silently. Compare hashes and preserve any differing file under a collision-safe Job-ID suffix.

## SSH lifecycle

- This Skill uses Windows OpenSSH directly through the dedicated `config_bscc_a`; a normal completed SSH command/session does not require a VS Code Server cleanup command.
- If the user explicitly uses VS Code Remote-SSH to open the BSCC-A host, remind them to run VS Code's `Remote-SSH: Kill VS Code Server on Host...` after their VS Code remote work is finished.
- Killing the VS Code Server does not cancel Slurm jobs. Never use broad process-kill commands to clean up SSH sessions.
- Never kill or cancel Slurm jobs as part of SSH cleanup.

## Safety boundaries

- Read-only status queries and bounded log inspection are autonomous.
- Upload only user-selected inputs. Do not overwrite remote inputs or results without explicit permission.
- Do not delete remote files, clean project directories, cancel jobs, or alter permissions outside the requested setup without explicit permission.
- Never modify the workstation's default SSH config or other service identities. Use the dedicated config_bscc_a file with -F.
- Do not run substantial calculations or unrestricted compilation on login nodes. Login-node compilation is limited to at most two processes; actual calculations must use Slurm.
- Do not assume GPU support from a partition or device listing.
- Never expose private keys, passphrases, access tokens, or unrelated users' data.
- Slurm job names are a privacy invariant: every new job must use exactly `--job-name=wcl`; never append a task, software, project, or system identifier.
- A generic job name does not hide username, partition, resource request, elapsed time, or other scheduler metadata. Protect file contents with filesystem permissions; do not describe dot-prefixed names as access control.
- New remote operational directories must be visible (not dot-prefixed) and live under `/public1/home/sc50837/wcl/hpc/`; Slurm working directories must use opaque run IDs, not descriptive task names.

## Current validation boundary

All BSCC-A project artifacts and test runs are constrained to `/public1/home/sc50837/wcl`. The failed v1 Job 12475257 (2026-11-12) stopped in test-harness initialization: `set -u` exposed an unset optional `PAMENV` in the site Modules script, and Gaussian needed `g16root` set before its profile was sourced. Those failures did not test the applications.

The corrected v2 fan-out suite was uploaded, SHA-256 verified, syntax-checked, and submitted once. Its nine Job IDs and outcomes are documented in `tests/batch/software-batch-v2/README.md`; do not rerun its dispatcher or overwrite its preserved results.

**Slurm smoke PASS (minimal single-node tests only):**
- CP2K 2025.1 — Job 12476272; COMPLETED, exit 0:0, application marker PASS.
- CP2K 2025.2 — Job 12476273; COMPLETED, exit 0:0, application marker PASS.
- Gaussian 16 — Job 12476275; COMPLETED, exit 0:0, application marker PASS.
- LAMMPS — Job 12476277; COMPLETED, exit 0:0, application marker PASS.
- ORCA 5.0.1 — Job 12476278; COMPLETED, exit 0:0, application marker PASS.

**Limited runtime evidence:**
- Quantum ESPRESSO — Job 12476280; executable help/runtime check passed. No pseudopotential or SCF calculation was supplied.
- GROMACS 2022.2 — module, executable, version, and shared-library checks subsequently passed; a full MD smoke job has not yet passed.
- Standalone PLUMED 2.5.4 — the valid query is `plumed info --version` (not `plumed --version`); a corrected Slurm smoke job has not yet been recorded.

**Deferred or unvalidated:**
- DeePMD — the public r0.11 module's Python path was unusable for the attempted import. The user chose to defer a private account-level environment until it is needed.
- CP2K multi-node MPI, production-scale performance, and PLUMED-enabled CP2K input behavior remain unvalidated.

The original v2 GROMACS and PLUMED FAIL markers identify a module/command selection problem; they are not application smoke PASS results. Never promote a runtime check to a scientific Slurm smoke PASS, or a smoke PASS to production validation.
