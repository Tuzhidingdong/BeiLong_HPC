# BSCC-A Slurm, partitions, and storage

## Observed cluster profile

These facts come from the user's live login/session observations. They are useful starting points, not a promise of present availability. Recheck the live scheduler before preparing or submitting every job.

| Partition | Observed configuration | Use / limitation |
|---|---|---|
| amd_256 | 1 node; 64 CPU cores; 256 GB memory | Verify live |
| amd_512 | 64 CPU cores; 512 GB memory | Node count not recorded; verify live |
| amd_1T | 64 CPU cores; 1 TB memory | Verify live |
| amd_2T | 64 CPU cores; 2 TB memory | Verify live |
| amd_test | 64 CPU cores; maximum wall time 30 minutes | Short tests only; verify account access and current policy |
| amd_16core | One node with 16 cores | Verify live |
| amd_fast | 64 CPU cores; high-frequency CPU partition | Verify live |

The Linux user is sc50837. No default Slurm account, QoS, or default partition is recorded as confirmed. Do not add --account, --qos, or --partition from guesswork. Query the current association and scheduler policy.

## Minimum live discovery before production submission

Run targeted read-only commands from the intended remote project directory:

~~~bash
whoami
hostname -f
pwd -P
srun --version
sinfo -o '%P %a %l %D %C'
sinfo -N -o '%N %P %t %c %m %G'
sacctmgr -nP show assoc user="$USER" format=User,Account,Partition,QOS
squeue -u "$USER"
df -h "$PWD"
lfs quota -uh "$USER" "$PWD"
~~~

If sacctmgr is restricted, record that limitation and use only account/partition guidance confirmed by the administrator. Do not bypass permissions or guess an account. Use scontrol show partition or scontrol show config only when a specific policy question requires it.

Immediately before submission, query current availability again. A previous sinfo output is not a guarantee that a partition is available or that a requested resource will start promptly.

## Login-node and compute-node boundaries

- Do not run computational workloads, production calculations, benchmarks, or long tests directly on login nodes.
- Site guidance supplied by the user permits no more than **two parallel processes** for compilation on a login node. Keep compilation small and bounded; use a compute allocation for larger builds.
- Compute nodes have no general external internet access according to the user's observations. Do not rely on pip, conda, GitHub, package repositories, or downloads from inside a compute job.
- Login-node proxy access is not permission to run calculations or performance tests on a login node. Use it only for appropriate network tasks allowed by site policy.
- A Slurm batch job must initialize its own software environment; do not depend on interactive login-shell state.

## Storage profile and quota

| Item | Value | Status |
|---|---|---|
| Linux account | sc50837 | Verified |
| Home directory | /public1/home/sc50837 | Observed after successful login |
| Module initialization on /public1 | /public1/soft/modules/module.sh | Confirmed site path |
| Nominal/default storage quota | 500 GB | User-reported; verify on exact filesystem |
| Quota command | lfs quota -uh "$USER" "$PWD" | Use against the actual project path |

The filesystem containing the **actual remote project directory** determines quota and storage interpretation. Always use pwd -P, df -h "$PWD", and lfs quota -uh "$USER" "$PWD" from that directory. df -h is filesystem-wide capacity, not the user's quota. Do not describe 500 GB as guaranteed until live quota output confirms it for the target filesystem.

The confirmed module-init mapping is only /public1 → /public1/soft/modules/module.sh. If the chosen project directory is outside /public1, discover the correct initialization script instead of guessing a path.

Do not assume /tmp is persistent, shared, or suitable for large results. Keep trajectories, restart files, and checkpoints on the intended project filesystem unless retrieval is requested.

## Choosing resources

1. Confirm the requested partition exists and is accessible to sc50837.
2. Read the partition's current maximum time, memory/CPU configuration and account/QoS constraints.
3. Base task and thread counts on the application's parallelization model and the user's input; never assume all 64 cores should be used.
4. Request memory and wall time intentionally. Do not silently request the full node memory or copy a setting from UCAS or another cluster.
5. Treat amd_test as a short-test candidate only; its observed 30-minute limit does not prove that the account may submit to it.
6. Do not request GPUs or accelerator GRES unless the live scheduler and the specific application build/runtime prove support.

## Slurm monitoring and success

~~~bash
squeue -j JOB_ID
scontrol show job JOB_ID
sacct -X -j JOB_ID --format=JobIDRaw,JobName,Partition,State,Elapsed,AllocCPUS,ReqMem,ExitCode
sacct -j JOB_ID --format=JobIDRaw,State,Elapsed,AllocCPUS,NTasks,MaxRSS,MaxRSSNode,MaxRSSTask,ExitCode,NodeList
~~~

Use sacct -X for allocation-level state and request details; query without -X for job-step utilization. Slurm MaxRSS is a maximum task resident set, not automatically total MPI job memory. A missing squeue row does not prove success.

A scientific calculation is complete only when scheduler state/exit code, application-specific normal-termination evidence, and expected artifacts have all been checked. Record scheduler success and application success independently.

## Transfers and result policy

- Use SCP for explicit file lists, not whole directories by default.
- Verify every uploaded or downloaded file with SHA-256.
- Never overwrite remote or local files silently.
- Default local result destination is the parent directory of the primary local application input.
- Do not create a separate local results, output, or downloads folder unless requested.
- Keep large trajectories, checkpoints, and restart files on BSCC-A by default.
- Before retrieval, report the exact selected files and approximate sizes when available.
- If the target local filename exists, skip when hashes match; otherwise preserve the old file and add a Job-ID suffix to the retrieved copy in the same directory.

## Prohibited assumptions

Do not reuse UCAS account research, QoS normal, partitions node/fat/gpu, or the UCAS /hpcdata path. Do not infer BSCC policy from another cluster's script. Do not cancel jobs, delete data, clean directories, change permissions, or overwrite files without explicit authorization.
