# BSCC-A Slurm and storage operating rules

## Known cluster observations

The following values came from user-provided live login/partition observations. They are useful for orientation but must be checked again immediately before submission. They do not establish account ACLs, availability, default partition, or QoS.

| Partition observed | User-observed configuration | Operational interpretation |
|---|---|---|
| amd_256 | 1 node; 64 CPU cores; 256 GB memory | Small-memory CPU option |
| amd_512 | 64 CPU cores; 512 GB memory | Large-memory CPU option; node count/availability must be queried |
| amd_1T | 64 CPU cores; 1 TB memory | High-memory option; live policy must be queried |
| amd_2T | 64 CPU cores; 2 TB memory | High-memory option; live policy must be queried |
| amd_test | 64 CPU cores; maximum wall time observed as 30 minutes | Short test only; confirm live time limit |
| amd_16core | 16 CPU cores; single-node option | Smaller CPU option |
| amd_fast | 64 CPU cores; high-frequency CPU option | Frequency-oriented option; confirm current policy |

Do not infer a default partition, account, QoS, node count, free capacity, or permission from this table. The BSCC-A Slurm account association and QoS were not captured in the current evidence record. Do not reuse UCAS values such as research, node, gpu, or normal.

## Mandatory live discovery before a production submission

Run targeted read-only commands from the project directory:

~~~bash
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
~~~

Some sites restrict sacctmgr output to administrators. If it is denied, record the association as unavailable and use only written site guidance. Do not guess an account or bypass permissions.

When permitted, inspect partition policy and node state:

~~~bash
scontrol show partition
sinfo -R
~~~

Dynamic availability changes. Query sinfo and the user's queue immediately before choosing resources. A partition can exist without being available to the user's account.

## Storage and Modules coupling

The user's observed home directory is /public1/home/sc50837. The observed project storage mount is therefore public1, but the active calculation directory must still be checked with pwd -P.

For a project under /public1:

~~~bash
source /public1/soft/modules/module.sh
~~~

Previously supplied possible module initialization paths:

| Actual working-directory prefix | Candidate initialization file |
|---|---|
| /public1 or below | /public1/soft/modules/module.sh |
| /public3 or below | /public3/soft/modules/module.sh |
| /public4 or below | /public4/soft/modules/module.sh |

Choose from the resolved physical working directory, not from memory or the login-node label. Confirm the file is readable. The batch script must initialize Modules from its own SLURM_SUBMIT_DIR. Do not source several mount-specific module files together.

The user's nominal 500 GB default quota is a report, not a verified effective quota. Check the actual project mount:

~~~bash
lfs quota -uh "$USER" "$PWD"
df -h "$PWD"
~~~

df reports filesystem capacity, not personal quota. The home directory and project directory may reside on different filesystems. Do not assume /tmp is shared, persistent, or appropriate for large results.

## Login-node and network restrictions

- Do not run production calculations on login nodes.
- Compilation on a login node is limited to at most two processes. Use no more than make -j2 for an allowed lightweight build step; move substantial builds to an approved compute allocation or follow administrator instructions.
- Submit all substantial calculations through Slurm.
- The login node has an internet proxy according to user observation, but compute nodes do not have direct internet access. Do not assume the proxy is inherited by Slurm jobs. Pre-stage required software, packages, pseudopotentials, and data through an approved route.
- Do not run large data processing, trajectory analysis, or broad filesystem scans on a login node.

## Job preparation and submission

Before submission:
1. Confirm the account association, target partition ACL, QoS, time limit, and current availability.
2. Resolve the real remote project directory and inspect quota/free space on that mount.
3. Confirm that the module initialization file for that mount is readable.
4. Inspect the application module and executable, version/build, compiler/MPI stack, and license/access requirements.
5. Determine nodes, tasks, CPUs per task, memory, wall time, and accelerator requests from the input and live policy.
6. Build the batch script in a unique calculation directory. Inspect the entire script before submission.
7. Use a unique directory and preserve existing files. Never add a guessed account, partition, QoS, or site-specific constraint.

Submit only when the user requested execution and the inputs, destination, and resource request are resolved. A successful sbatch response proves only that the scheduler accepted the request; capture the Job ID and monitor it.

## Monitoring and accounting

~~~bash
squeue -j JOB_ID
scontrol show job JOB_ID
sacct -X -j JOB_ID --format=JobIDRaw,JobName,Partition,State,Elapsed,AllocCPUS,ReqMem,ExitCode
sacct -j JOB_ID --format=JobIDRaw,State,Elapsed,AllocCPUS,NTasks,MaxRSS,MaxRSSNode,MaxRSSTask,ExitCode,NodeList
~~~

Use sacct -X for allocation state/request summaries. Query without -X for step-level utilization. MaxRSS is a task-level maximum, not automatically aggregate MPI job memory.

A job disappearing from squeue is not evidence of success. Require scheduler COMPLETED and exit code 0:0, then inspect the application's own normal-termination marker and expected outputs. Scheduler and application success do not alone prove scientific convergence or correctness.

## File transfer and result retrieval

- Use SCP for an explicit file list; use recursive transfer only when explicitly requested after inventory.
- Verify every transferred file with SHA-256 locally and remotely.
- Never overwrite remote or local files silently.
- Retrieve selected results to the parent directory of the primary local application input. Do not create a local results/output/download folder by default.
- If a target filename already exists, compare hashes. Skip if identical; otherwise preserve the existing file and use a collision-safe Job-ID suffix for the retrieved copy.
- Keep large trajectories, restart files, checkpoints, and bulky raw output on the cluster unless explicitly requested.
- Report selected result files and approximate sizes before retrieval when available.

## Prohibited defaults

Never import UCAS account, partition, QoS, storage, module, or resource values into BSCC-A scripts. Do not cancel jobs, delete files, clean project directories, change permissions, or alter credentials without explicit authorization.
