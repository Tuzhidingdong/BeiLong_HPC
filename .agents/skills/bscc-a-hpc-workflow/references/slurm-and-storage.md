# BSCC-A Slurm and storage operating rules

## Live account and partition observations (2026-11-11)

The project owner observed the following through live Slurm commands:

- Slurm version: `23.11.8`.
- User: `sc50837`.
- Account association: `sc50837|newbscc-a||normal` (account `newbscc-a`, QoS `normal`, no partition binding shown in that association row).
- The partition ACL inspection reported `AllowAccounts=ALL` and `AllowQos=ALL` for each partition below.
- All four inspected partitions reported `Default=NO`; therefore specify the partition explicitly rather than relying on a default.
- Every inspected partition reported `MaxCPUsPerNode=UNLIMITED` and `MaxMemPerNode=240455`. Preserve the raw value; the site's unit/interpretation has not been independently confirmed.

| Partition | State at observation | Nodes / CPUs reported | Max wall time | ACL |
|---|---:|---:|---:|---|
| `amd_test` | UP | 4 / 256 | 00:30:00 | accounts ALL; QoS ALL |
| `amd_256` | UP | 1317 / 84288 | UNLIMITED | accounts ALL; QoS ALL |
| `MS1` | UP | 52 / 3328 | UNLIMITED | accounts ALL; QoS ALL |
| `MS2` | UP | 639 / 40896 | UNLIMITED | accounts ALL; QoS ALL |

The earlier `sinfo` snapshot showed 64 CPUs allocated and 192 idle in `amd_test`; `amd_256`, `MS1`, and `MS2` were heavily allocated at that moment. These are time-sensitive observations, not a reservation or a current capacity guarantee.

**Operational choice:** the user supplied a previously successful CP2K script using amd_256, one node, and 64 tasks. The v2 software validation package follows the user's directory-dispatch design: a login-node shell loops through sibling directories and invokes sbatch sub.sh; each application runs as an independent Slurm job. The two CP2K checks preserve one node and 64 tasks with an explicit 16 GB request. Small serial checks request one task and explicit memory. The dispatcher itself performs no calculations. Re-query sinfo, squeue, and partition policy immediately before dispatch.

## Mandatory remote workspace boundary

The user's only permitted BSCC-A project workspace is `/public1/home/sc50837/wcl`. All uploaded files, generated inputs, Slurm scripts, stdout/stderr, calculation scratch, result files, caches, and records must remain beneath this root. Use `wcl/.hpc/` for Skill-managed validation and job metadata. Never create files in `/public1/home/sc50837` beside `wcl`, and reject any destination whose resolved physical path escapes `wcl`.

## Mandatory live discovery before each submission

Run focused read-only commands from the intended remote calculation directory:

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

Inspect the selected partition if needed:

~~~bash
scontrol show partition amd_test
~~~

A partition can exist without being available at the time of submission. A reported ACL of ALL does not guarantee capacity. Account/QoS association and partition ACLs are separate checks.

## Storage and Modules coupling

The user's observed home directory is `/public1/home/sc50837`; the observed module initialization file for /public1 is:

~~~bash
source /public1/soft/modules/module.sh
~~~

Resolve the active calculation directory with `pwd -P`. Choose the module init file matching the actual mount; never source several mount-specific files together. The batch script must initialize Modules from its own `SLURM_SUBMIT_DIR`.

The earlier quota observation for the home directory was 333.9G used out of a 462G quota, with 518,069 files and no reported file-count limit. The filesystem-wide /public1 observation was 923T total, 658T used, 219T available (76%). Recheck quota and free space on the actual target mount; do not treat these snapshots as current.

## Login-node and network restrictions

- Do not run production calculations on login nodes.
- Compilation on a login node is limited to at most two processes. Move substantial builds to an approved compute allocation or follow administrator instructions.
- Submit all substantial calculations through Slurm.
- Do not assume compute nodes have direct internet access. Pre-stage required software, packages, pseudopotentials, and data through an approved route.
- Do not run large data processing, trajectory analysis, or broad filesystem scans on a login node.

## Job preparation and submission

Before submission:
1. Confirm account association, target partition ACL, QoS, time/resource limits, and current availability.
2. Resolve the real remote project directory and inspect quota/free space on that mount.
3. Confirm the matching Modules initialization file is readable.
4. Inspect the application module, executable, build, compiler/MPI stack, and launch syntax.
5. Determine nodes, tasks, CPUs per task, memory, wall time and accelerator requests from the input and live policy.
6. Build the batch script in a unique calculation directory and inspect the complete script.
7. Upload only explicit files and verify SHA-256 locally and remotely.
8. Preserve all existing data. Do not overwrite an existing remote input or output silently.

The fan-out suite in tests/batch/software-batch-v2/ contains one child Slurm script per application and submit-all.sh, which mirrors the user's proven sibling-directory dispatch pattern. It submits CP2K 2025.1/2025.2, ORCA, LAMMPS, GROMACS, QE runtime, DeePMD import, PLUMED CLI, and Gaussian checks independently. Every child has its own module init, resource request, stdout/stderr, and success marker. Do not run the retired v1 monolithic runner. The prior Job 12475257 failed in Modules initialization due to set -u and unset PAMENV; it did not test application availability. V2 has not yet been submitted.

A successful `sbatch` response proves only that the scheduler accepted the request. Capture the Job ID and monitor the job.

## Monitoring and accounting

~~~bash
squeue -j JOB_ID
scontrol show job JOB_ID
sacct -X -j JOB_ID --format=JobIDRaw,JobName,Partition,State,Elapsed,AllocCPUS,ReqMem,ExitCode
sacct -j JOB_ID --format=JobIDRaw,State,Elapsed,AllocCPUS,NTasks,MaxRSS,MaxRSSNode,MaxRSSTask,ExitCode,NodeList
~~~

Use `sacct -X` for allocation state/request summaries. Query without `-X` for step-level utilization. MaxRSS is a task-level maximum, not automatically aggregate MPI job memory.

A job disappearing from `squeue` is not evidence of success. Require scheduler COMPLETED and exit code 0:0, then inspect the application's own normal-termination marker and expected outputs. Scheduler and application success do not alone prove scientific convergence or correctness.

## File transfer and result retrieval

- Use SCP for an explicit file list; use recursive transfer only when explicitly requested after inventory.
- Verify every transferred file with SHA-256 on both ends.
- Retrieve selected results to the parent directory of the primary local application input. Do not create a local results/output/download folder by default.
- Never overwrite local or remote files silently.
- Keep large trajectories, restart files, checkpoints and bulky raw output on BSCC storage unless explicitly requested.

## Prohibited defaults

Never import UCAS account, partition, QoS, storage, module, or resource values into BSCC-A scripts. Do not cancel jobs, delete files, clean project directories, change permissions, or alter credentials without explicit authorization.
