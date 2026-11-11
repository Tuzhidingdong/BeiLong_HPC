---
name: bscc-a-hpc-workflow
description: Operate Beijing Super Cloud Computing Center (BSCC) A partition from a local Windows/PowerShell project using verified SSH, storage-aware Environment Modules initialization, Slurm job submission and monitoring, bounded log inspection, checksum-verified SCP transfers, and selective result retrieval. Use when the user asks to connect to BSCC-A, inspect the cluster, prepare or submit calculations, monitor jobs, inspect software modules, or retrieve results.
---

# BSCC-A HPC Remote Workflow

## Mission and operating model

Keep the authoritative project workspace on the local Windows machine. Use BSCC-A as a remote compute environment, not as the primary development workspace.

- **Local Windows workspace:** input preparation, scripts, Python analysis (ASE, pymatgen, NumPy, SciPy, pandas, Matplotlib), visualization (Multiwfn/VESTA), and manuscript work.
- **Remote BSCC-A:** application execution, Slurm jobs, checkpoints, large trajectories, and outputs that do not need local analysis.
- **Transport:** OpenSSH for commands/status; SCP for explicitly selected files. Use rsync only after confirming it exists on both endpoints.
- Do not mount remote storage as a Windows drive, and do not move the development workspace to a login node.

Read the relevant reference before acting:
- Connection identity, host-key fingerprint, and supplied endpoint: [bscc-a-profile.md](references/bscc-a-profile.md)
- Slurm discovery, job submission, storage and retrieval: [slurm-and-storage.md](references/slurm-and-storage.md)
- Environment Modules and software discovery: [software-environment.md](references/software-environment.md)

## Known connection profile

The local OpenSSH alias is `beilong-bscc-a`. The user-supplied primary endpoint is `36.103.203.5:22`, username `sc50837`. The internal address `172.20.3.5` and login-node label `ln24%bscc-a` are recorded as supplied site details; do not assume the internal address is reachable directly from the workstation or that the label is the literal output of `hostname`.

Before any remote operation, verify the host key and perform a small identity check if the current connection state is uncertain:

```powershell
ssh beilong-bscc-a "hostname; hostname -f; whoami; pwd"
```

The expected login username is `sc50837`. Compare the observed host identity with the profile; if it does not match, stop and investigate rather than continuing against an unknown host. Do not repeatedly retry failed passwords or change server authentication settings.

Never read, print, copy, upload, or commit private SSH keys. Never store passwords, access tokens, or private keys in project configuration files or this repository.

## Task routing

### Read-only inspection

For requests to inspect connectivity, identity, queue, job state, storage, software modules, or logs, run the minimum targeted read-only command and report only relevant output. Do not run a broad diagnostic script when a single command answers the question.

Examples:

```powershell
ssh beilong-bscc-a "squeue -u sc50837"
ssh beilong-bscc-a "sinfo -o '%P %a %l %D %C'"
ssh beilong-bscc-a 'lfs quota -uh "$USER" "$PWD"'\$USER\" \"\$PWD\""
ssh beilong-bscc-a "tail -n 60 '/absolute/path/to/job.log'"
```

Bound log output. Prefer `tail`, `grep`, and targeted `sed` ranges. Never print or download multi-gigabyte application output or trajectory files just to inspect progress.

### Storage-aware module initialization

The module initialization script depends on the storage mount containing the actual project working directory. Resolve the real path with `pwd -P`, then use exactly one matching script:

- `/public1/...` → `source /public1/soft/modules/module.sh`
- `/public3/...` → `source /public3/soft/modules/module.sh`
- `/public4/...` → `source /public4/soft/modules/module.sh`

Do not select the module script based on a remembered default, login-node home, or an unrelated directory. Initialize Modules again inside every non-interactive SSH command and every Slurm batch script; do not assume an interactive login environment is inherited by batch jobs.

The user supplied `mpi/oneAPI/2022.1` as an initial module example. Treat it as **unverified** until the live cluster confirms it with `module avail` / `module show`, and confirm that it is the correct compiler/MPI stack for the target application. Do not load it automatically for every calculation. Never stack unrelated MPI/compiler implementations without evidence.

### Preparing and uploading local inputs

When the user explicitly asks to upload or submit a named calculation:

1. Resolve the local project root and exact primary application input. Inventory the files referenced by the input (for example, CP2K include files, basis/potential files, coordinate/topology files, or scripts). Do not upload unrelated files, hidden folders, checkpoints, or the whole project by default.
2. Read the project configuration, if present, and resolve the intended remote project directory. If no remote root has been agreed, inspect the available filesystems and ask once for the intended storage root; do not invent a remote path.
3. Check remote destination existence, quota, and available space. Create only the specifically requested project/job directory. Never overwrite remote data silently.
4. Use SCP for the explicit file list. Quote paths, reject newline-containing paths, and avoid constructing shell commands from untrusted filenames. Prefer simple remote paths without spaces.
5. For Linux-executed files (`.sh`, `.bash`, `.slurm`, `.sbatch`), stage a copy locally and normalize it to UTF-8 without BOM and LF-only before transfer. Never rewrite the user's original file merely to meet Linux line-ending requirements.
6. Verify each transferred file using SHA-256 on both ends. Use `Get-FileHash -Algorithm SHA256` locally and `sha256sum` remotely.
7. Keep original local inputs unchanged.

If `sbatch` reports DOS/CRLF line endings, stop before retrying: normalize the staged local script, re-upload it, recalculate and compare hashes, then submit once. Do not repeatedly submit while troubleshooting line endings.

### Slurm submission

All substantial calculations must run through Slurm. Never run CP2K, DFT/MD, LAMMPS, ORCA, or another production workload directly on the login node.

Before submission:
- Query the live partitions, account association, QoS, time limits, node resources, and availability. Do not assume a partition name, account name, QoS, or default resource policy.
- Confirm that the user's account is allowed on the selected partition.
- Check the actual working directory and source the matching `/publicN/soft/modules/module.sh`.
- Inspect the requested application module, executable path, compiler/MPI dependency stack, and any license/access requirement.
- Match nodes, tasks, CPUs per task, memory, GPU resources, and wall time to the input and the user's request. Do not silently request node maxima or copy resource values from another cluster.
- Generate the batch script in the calculation directory and inspect the complete script before submission.
- Use a unique job directory; preserve existing data.

A direct user instruction to submit a specified calculation authorizes submission once the exact inputs, working directory, module, and resource request are determined. If a choice materially affects queue time, resource consumption, or feasibility and cannot be safely inferred, provide a concise preview and ask one focused question. Do not ask for repeated confirmation for routine status checks.

Submit with the verified alias:

```powershell
ssh beilong-bscc-a "cd '/absolute/remote/job/directory' && sbatch job.slurm"
```

Capture and report the returned Job ID. Do not claim that a job was submitted until `sbatch` returns a Job ID.

### Monitoring and diagnosis

Use Slurm as the source of truth:

- Live queue: `squeue -j JOB_ID`
- User queue: `squeue -u sc50837`
- Detailed live job: `scontrol show job JOB_ID`
- Allocation state and exit code: `sacct -X -j JOB_ID --format=JobIDRaw,JobName,Partition,State,Elapsed,AllocCPUS,ReqMem,ExitCode`
- Step-level utilization: `sacct -j JOB_ID --format=JobIDRaw,State,Elapsed,AllocCPUS,NTasks,MaxRSS,MaxRSSNode,MaxRSSTask,ExitCode,NodeList`
- Bounded scheduler logs: `tail -n 80 slurm-JOB_ID.out` and the corresponding stderr file, if configured.

A job disappearing from `squeue` does not prove success. Check `sacct` and the application log. Distinguish PENDING, RUNNING, COMPLETED, FAILED, TIMEOUT, OUT_OF_MEMORY, CANCELLED, NODE_FAIL, and other states as reported by the live scheduler. Separate scheduler failure from application-level input, convergence, or runtime errors.

For scientific applications, require both successful scheduler completion/exit code and an application-specific normal-termination marker plus expected output artifacts. Scheduler success alone does not establish scientific correctness or convergence.

Do not use early-closing pipelines such as `application --version | head -n 4` under `set -o pipefail`: the upstream process may receive SIGPIPE and produce a misleading failure. Redirect verbose output to a temporary file before inspecting a bounded range, or use a reader that consumes the complete stream.

### Result retrieval

**Default local destination: the directory containing the primary local application input. Do not create a separate results/output/download directory.**

1. Resolve the primary local input file used by the remote calculation (for example, the local CP2K `.inp`). Retrieve selected result files directly into that file's parent directory.
2. If there are multiple inputs in different directories, use the directory of the main input passed to the application, not an auxiliary include/coordinate file.
3. If the original local input path is unavailable, consult a saved job record. If it still cannot be resolved, ask for the intended destination rather than creating a folder by guess.
4. Keep large trajectories, restart data, and checkpoints on BSCC storage unless the user explicitly requests them.
5. Before downloading, report the selected files and approximate sizes when available.
6. Use SCP for an explicit file list, then verify SHA-256 locally.
7. Never overwrite an existing local file silently. If the same basename exists, compare hashes: skip if identical; if different, preserve the existing file and save the remote copy under a collision-safe name in the same input directory (for example, `H2O.123456.out`).
8. Never recursively download a full calculation directory by default.

## Windows-to-Linux line endings

Use a staging copy for Slurm and shell files, then run:

```powershell
.\\.agents\\skills\\bscc-a-hpc-workflow\\scripts\\normalize_slurm.ps1 -Path ".\\.hpc-staging\\job.slurm"
```

This helper writes UTF-8 without BOM and LF-only line endings. Recalculate SHA-256 after normalization; do not compare a pre-normalization hash with the uploaded file's hash.

## Project configuration

Create a local `hpc-project.json` from [hpc-project.example.json](templates/project-config/hpc-project.example.json). The example contains only the supplied connection identity and safe transfer defaults. Populate the remote project root, Slurm account/partition/QoS, and software module choices only after live discovery. Keep workstation-specific and sensitive settings out of Git.

## Safety boundaries

- Read-only status queries and bounded log inspection are autonomous.
- Upload only user-selected inputs. Do not overwrite remote inputs or results without explicit permission.
- Do not delete remote files, clean project directories, cancel jobs, or alter permissions outside the user's requested setup without explicit permission.
- Do not change SSH server settings, `authorized_keys`, or account configuration as part of normal job operations.
- Do not execute commands copied from public example directories without auditing them; examples may contain obsolete partitions, module names, or other users' accounts.
- Do not install software globally or modify administrator-owned directories.
- Do not assume a storage quota is unlimited. Use the live quota command for the actual storage mount.
- Do not infer GPU support from a partition name or visible GPU device. Verify the target application's build and runtime on an allocated compute node.
- Never expose private keys, passwords, tokens, or unrelated users' data.

## Current implementation limits

This initial Skill provides storage-aware module initialization guidance, read-only BSCC discovery, a Windows line-ending normalizer, a project configuration example, and a minimal Slurm smoke template. It does not yet claim any application module, partition policy, quota, or production resource setting as runtime-validated. Extend the software catalogue and application-specific templates only from live evidence recorded in the repository.
