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
- Verified endpoint, identity, host key, dedicated SSH config, and agent: [references/bscc-a-profile.md](references/bscc-a-profile.md)
- Slurm partitions, account discovery, storage, submission, monitoring, and transfer: [references/slurm-and-storage.md](references/slurm-and-storage.md)
- Modules initialization and software validation: [references/software-environment.md](references/software-environment.md)
- Local job ledger, evidence-based resource advice, and failure triage: [references/advanced-operations.md](references/advanced-operations.md)

## Verified workstation connection

The verified local OpenSSH alias is **bscc-a**. Always invoke it with the dedicated config file:

- SSH config: %USERPROFILE%\.ssh\config_bscc_a
- Host: ssh.cn-hongkong-1.paracloud.com
- Port: 22
- SSH login name: sc50837@BSCC-A
- Dedicated known-hosts file: %USERPROFILE%\.ssh\known_hosts_paracloud_hk
- Verified server RSA host-key fingerprint: SHA256:UsQxLMhhInxyp2gEfcYBUMBiJP2Pcfp+4LliI03orZ0
- Local Ed25519 public-key fingerprint: SHA256:4K7mFKtsjD0fNO3pfMUW4mr9KdBzydESphwSTBHAnzI

The current login node is assigned dynamically by the gateway. Observed examples include ln23, ln24, and ln25. Never hard-code a login-node hostname or internal address.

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

Never use SSH/SCP without -F config_bscc_a in automated operations, because that can load unrelated global SSH rules. Never bypass host-key checking, substitute the backup gateway, or silently change the endpoint. The dedicated local config, private key, known-hosts file, and ssh-agent state are workstation configuration and must not be committed.

## Task routing

### Read-only inspection

For a connectivity, identity, queue, job-state, storage, module, or log question, issue the smallest targeted read-only command that answers it. Do not run the full discovery probe repeatedly.

Examples:

~~~powershell
$SshExe = "$env:WINDIR\System32\OpenSSH\ssh.exe"
$SshConfig = Join-Path $env:USERPROFILE ".ssh\config_bscc_a"

& $SshExe -F $SshConfig bscc-a "squeue -u sc50837"
& $SshExe -F $SshConfig bscc-a "sinfo -o '%P %a %l %D %C'"
& $SshExe -F $SshConfig bscc-a 'lfs quota -uh "$USER" "$PWD"'
& $SshExe -F $SshConfig bscc-a "tail -n 60 '/absolute/path/to/job.log'"
~~~

Bound output. Prefer squeue, sacct, scontrol show job, tail, grep, and targeted sed ranges. Never print or download multi-gigabyte output or trajectory files merely to inspect progress.

Run the bundled read-only probe only for initial discovery or when the site environment may have changed:

~~~powershell
$Probe = (Resolve-Path ".\.agents\skills\bscc-a-hpc-workflow\scripts\bscc_a_probe.sh").Path
$Command = 'bash -s < "' + $Probe + '"'
cmd.exe /d /c ('"' + $SshExe + '" -F "' + $SshConfig + '" bscc-a "' + $Command + '"')
~~~

If a shell/redirection invocation is inconvenient, use the individual read-only commands in the references rather than broad diagnostics.

### Storage-aware Modules initialization

Resolve the actual remote calculation directory with pwd -P. For the verified home/project mount under /public1, initialize Modules with:

~~~bash
source /public1/soft/modules/module.sh
~~~

The script also contains conditional handling for /public3 and /public4 because those mounts were previously supplied as possible site locations. Do not choose one from memory: derive it from the actual working directory and confirm the file exists. Do not initialize Modules from the login home when the job runs in a project on another mount. Initialize Modules again inside every non-interactive SSH command and every Slurm batch script.

The previously mentioned mpi/oneAPI/2022.1 is only a candidate. Do not load it automatically for every calculation or assume it is the right compiler/MPI stack. Inspect the target application's module, executable, runtime dependencies, and launch convention first.

### Preparing and uploading local inputs

When the user requests a named calculation:

1. Resolve the active local project root and exact primary application input. Inventory only the files referenced by the input (for example CP2K include/basis/potential files, coordinate/topology files, or scripts).
2. Read the project's hpc-project.json when present. Use its remote project root only when the user has set or approved it. If no remote root has been agreed, inspect the mounted filesystems and ask for the intended project location; do not invent one.
3. Check the target directory, filesystem quota, and available space. Create only the specifically requested project/job directory. Never overwrite remote data silently.
4. Upload an explicit file list with SCP. Do not recursively upload the whole project, hidden folders, unrelated files, prior outputs, checkpoints, or local environments by default.
5. For Linux-executed files (.sh, .bash, .slurm, .sbatch), normalize a local staging copy to UTF-8 without BOM and LF-only. Never alter the user's original file just to change line endings.
6. Verify each transferred file with SHA-256 on both ends: Get-FileHash -Algorithm SHA256 locally and sha256sum remotely.
7. Keep local originals unchanged and record the exact input/script hashes for each submitted calculation.

If sbatch reports DOS/CRLF line endings, stop before retrying. Normalize the staging copy, re-upload, recalculate and compare hashes, then submit once. Do not repeatedly submit while troubleshooting line endings.

### Slurm submission

All substantial calculations must run through Slurm. Never run CP2K, DFT/MD, LAMMPS, ORCA, or another production workload directly on a login node.

Before preparing a production job:
- Query live partitions, account associations, QoS, time limits, resource limits, and availability. User-observed partition names are not proof of current availability or account permission.
- Confirm the user's account is allowed on the selected partition. Do not copy UCAS account, partition, or QoS values.
- Confirm the remote working directory and its matching module initialization script.
- Inspect the exact application module and executable, compiler/MPI dependency stack, license/access requirements, and launch syntax.
- Match nodes, tasks, CPUs per task, memory, wall time, and accelerators to the input and user request. Do not silently request node maxima.
- Generate the batch script in a unique calculation directory and inspect the complete script before submission.
- Preserve all existing data.

The user explicitly asking to submit a specified calculation authorizes submission once the exact inputs, destination, module, and resource request are determined. If a material resource choice cannot safely be inferred, show a concise preview and ask one focused question. Do not ask for repeated confirmation for routine read-only checks.

Submit through the dedicated alias:

~~~powershell
& $SshExe -F $SshConfig bscc-a "cd '/absolute/remote/job/directory' && sbatch job.slurm"
~~~

Capture the returned Job ID. Do not claim that a job was submitted until sbatch returns a Job ID.

### Monitoring and scientific success

Use Slurm as the scheduler source of truth:

~~~bash
squeue -j JOB_ID
scontrol show job JOB_ID
sacct -X -j JOB_ID --format=JobIDRaw,JobName,Partition,State,Elapsed,AllocCPUS,ReqMem,ExitCode
sacct -j JOB_ID --format=JobIDRaw,State,Elapsed,AllocCPUS,NTasks,MaxRSS,MaxRSSNode,MaxRSSTask,ExitCode,NodeList
~~~

A job disappearing from squeue is not proof of success. Check sacct and the application log. Distinguish PENDING, RUNNING, COMPLETED, FAILED, TIMEOUT, OUT_OF_MEMORY, CANCELLED, NODE_FAIL, PREEMPTED, and other states as returned by the scheduler.

For a scientific application, require both scheduler completion with exit code 0:0 and an application-specific normal-termination marker plus expected output artifacts. Scheduler success alone does not establish convergence or scientific correctness.

### Result retrieval

Default local destination is the directory containing the primary local application input. Do not create a separate local results/output/download directory by default.

1. Resolve the primary local input used by the remote run and retrieve selected results into that input's parent directory.
2. If there are several inputs, use the parent of the main input passed to the application, not an auxiliary include/coordinate file.
3. If the original local input path is unavailable, consult the job record. If still unknown, ask for the destination instead of inventing a folder.
4. Keep large trajectories, restart files, and checkpoints on BSCC storage unless explicitly requested.
5. Report selected files and approximate sizes before retrieval when available.
6. Use SCP for an explicit file list and verify SHA-256 locally.
7. Never overwrite an existing local file silently. If the same basename exists, compare hashes: skip an identical file; preserve a differing file and save the retrieved copy under a collision-safe Job-ID suffix in the same input directory.
8. Never recursively download a full calculation directory by default.

## Windows-to-Linux line endings

Use a staging copy for Slurm and shell files, then run:

~~~powershell
.\.agents\skills\bscc-a-hpc-workflow\scripts\normalize_slurm.ps1 -Path ".\.hpc-staging\job.slurm"
~~~

The helper writes UTF-8 without BOM and LF-only line endings. Recalculate SHA-256 after normalization; do not compare a pre-normalization hash with the uploaded file's hash.

## Project configuration

Create a local hpc-project.json from [templates/project-config/hpc-project.example.json](templates/project-config/hpc-project.example.json). Set the remote project root and discovered Slurm choices only after agreeing and verifying them. Keep workstation-specific credentials and private paths out of Git.

## Safety boundaries

- Read-only status queries and bounded log inspection are autonomous.
- Upload only user-selected inputs. Do not overwrite remote inputs or results without explicit permission.
- Do not delete remote files, clean project directories, cancel jobs, or alter permissions outside the requested setup without explicit permission.
- Do not change SSH config, ssh-agent, authorized_keys, account configuration, or server authentication as part of normal calculation work.
- Never modify the workstation's default ~/.ssh/config or other service identities. Use the dedicated config_bscc_a file with -F.
- Do not run substantial calculations or unrestricted compilation on login nodes. Login-node compilation is limited to at most two processes; actual calculations must use Slurm.
- Do not assume compute nodes have internet access. Stage required software/data through an approved route before job execution.
- Do not install software globally or modify administrator-owned directories.
- Do not assume nominal quota or filesystem-wide free space is the user's effective personal quota; query the actual target mount.
- Do not infer GPU support from a partition or device listing. Require application build and runtime evidence on an allocated compute node.
- Never expose private keys, passphrases, access tokens, or unrelated users' data.

## Current validation boundary

SSH public-key login through the dedicated alias has been confirmed by the project owner. The host-key fingerprint and local public-key fingerprint are recorded in the connection profile. This confirms workstation connectivity and authentication only.

The live Slurm account/QoS association, current partition ACL/limits, quota on the selected project filesystem, software modules, application builds, SCP round-trip, and Slurm smoke submission still require their own evidence. Do not describe them as validated until the corresponding checks pass and are recorded.
