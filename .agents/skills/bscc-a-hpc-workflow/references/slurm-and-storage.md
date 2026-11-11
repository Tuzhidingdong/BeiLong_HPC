# BSCC-A Slurm and storage operating rules

## Discovery is mandatory

No BSCC-A Slurm account, partition name, QoS, time limit, default partition, node capacity, or GPU policy has been independently verified in this repository. Do not reuse UCAS values such as `research`, `node`, `gpu`, or `normal`.

Run the following read-only checks on the live cluster before preparing a production job:

```bash
hostname
whoami
pwd -P
srun --version
sinfo -o '%P %a %l %D %C'
sinfo -N -o '%N %P %t %c %m %G'
sacctmgr -nP show assoc user="$USER" format=User,Account,Partition,QOS
squeue -u "$USER"
df -h "$PWD"
lfs quota -uh "$USER" "$PWD"
```

Some sites restrict `sacctmgr` output to administrators. If it is denied, record that as unavailable and use the documented account/partition guidance from the administrator; do not guess an account or attempt to bypass permissions.

To inspect partition policy and node state when permitted:

```bash
scontrol show partition
scontrol show config
sinfo -R
```

Query dynamic availability immediately before submission. A previous `sinfo` snapshot is not a promise that a node or resource is currently available.

## Storage and module-script coupling

The actual project directory determines which Modules initialization file to source:

| Physical working-directory prefix | Initialization |
|---|---|
| `/public1` or beneath it | `source /public1/soft/modules/module.sh` |
| `/public3` or beneath it | `source /public3/soft/modules/module.sh` |
| `/public4` or beneath it | `source /public4/soft/modules/module.sh` |

Use `pwd -P` to resolve symlinks before selecting the file. The batch script must make this decision from its own working directory (`SLURM_SUBMIT_DIR`), not from the login shell's earlier directory. If the project directory is outside these prefixes, stop and discover the correct site-provided initialization procedure rather than sourcing a guessed path.

Quota and free-space checks must target the actual filesystem containing the project. The user's supplied command is `lfs quota -uh "$USER" ~`; use `"$PWD"` as the path when checking a project on a different filesystem. `df -h` reports filesystem-level capacity and is not a substitute for the user's quota. Never describe the nominal 500 GB default quota as guaranteed until the live command confirms the relevant account/filesystem.

Do not assume that `/tmp` is shared between login and compute nodes, persistent, or suitable for large output. Keep large trajectories and restart files on the intended BSCC project filesystem unless the user asks to retrieve them.

## Job preparation and submission

- Production workloads must run under Slurm, never directly on the login node.
- Confirm the user's account association and the target partition's account/QoS access.
- Confirm the target storage path and its matching module initialization script.
- Determine nodes, tasks, CPUs per task, memory, wall time, and GPU requests from the input and live policy.
- Inspect the exact module and executable after loading the application environment.
- Do not assume that the example `mpi/oneAPI/2022.1` module is an application module or that it is the right MPI stack for every application.
- Do not add an account, partition, QoS, or site-specific constraint to a script without live evidence.
- Keep each calculation in a dedicated directory and do not reuse an existing directory if it contains results.

Submit only after the inputs, remote destination, and resource request are resolved. The user's explicit request to submit is sufficient authorization once those details are known; ask one focused question if an important resource decision cannot be inferred.

## Monitoring and accounting

Use:

```bash
squeue -j JOB_ID
scontrol show job JOB_ID
sacct -X -j JOB_ID --format=JobIDRaw,JobName,Partition,State,Elapsed,AllocCPUS,ReqMem,ExitCode
sacct -j JOB_ID --format=JobIDRaw,State,Elapsed,AllocCPUS,NTasks,MaxRSS,MaxRSSNode,MaxRSSTask,ExitCode,NodeList
```

Use `sacct -X` for allocation status/request summaries. Query without `-X` for step-level metrics. Interpret `MaxRSS` as a maximum task resident set, not automatically as total MPI job memory. A missing `squeue` entry is not proof of success.

Classify scheduler terminal states separately from application status. For scientific calculations, require Slurm completion with a zero exit code, an application-specific normal-termination marker, and expected output artifacts. Do not infer convergence or scientific validity from scheduler status alone.

## File transfer and result retrieval

- Use SCP for an explicit, inventoried file list. Use recursive transfer only when the user explicitly asks for a directory and its contents have been inventoried.
- Verify every transferred file with SHA-256 on both sides.
- Never overwrite remote or local files silently.
- Download selected result files directly to the parent directory of the primary local application input. Do not create a `results`, `output`, `downloads`, or other local folder by default.
- If a local basename already exists, compare hashes: skip if identical; otherwise preserve the old file and use a collision-safe job-specific suffix for the downloaded copy.
- Keep large trajectories, checkpoints, and restart data remote by default.
- Before retrieval, report the exact selected files and sizes when available.

## Prohibited defaults

Do not use UCAS partition/account examples, old public examples, or another user's scripts as BSCC-A policy. Do not cancel jobs, delete files, clean project directories, change permissions, or alter account/SSH configuration without explicit authorization.
