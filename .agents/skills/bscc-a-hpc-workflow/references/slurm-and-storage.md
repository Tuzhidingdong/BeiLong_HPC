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

A later allocation-policy inspection found `SelectType=select/linear` and `OverSubscribe=NO` on the inspected partitions. On `amd_256`, even a one-task job was accounted as 64 allocated CPUs (one full node). Treat this as observed scheduler behavior, not a guarantee for every partition or future configuration.

**Operational choice:** the two CP2K validation jobs correctly retained one node and 64 tasks. The v2 fan-out gave each small serial test a separate job; that is safe but wasteful under the observed full-node allocation policy. Any future batch re-validation should keep the two CP2K version tests as separate one-node jobs and place small serial checks in one sequential Slurm allocation, with separate subprocesses, directories, logs, and case-level PASS/FAIL/SKIP markers. Do not resubmit the historical v2 bundle.

## Mandatory remote workspace boundary

The user's only permitted BSCC-A project workspace is `/public1/home/sc50837/wcl`. All uploaded files, generated inputs, Slurm scripts, stdout/stderr, calculation scratch, result files, caches, and records must remain beneath this root. Use `wcl/.hpc/` for Skill-managed validation and job metadata. Never create files in `/public1/home/sc50837` beside `wcl`, and reject any destination whose resolved physical path escapes `wcl`.

## Submission preflight: fast path and targeted refresh

### Ordinary repeat submission

Do not repeat full cluster discovery for every input. Reuse the verified account association (`newbscc-a` / QoS `normal`), storage root, Modules initialization path, and exact software profile unless a relevant change or failure occurs.

Run only the small, task-specific checks:

~~~bash
# Run from the intended remote project/job directory.
REMOTE_ROOT=/public1/home/sc50837/wcl
REMOTE_DIR="$(pwd -P)"
case "$REMOTE_DIR/" in
  "$REMOTE_ROOT/"*) ;;
  *) echo "Refusing path outside wcl: $REMOTE_DIR" >&2; exit 40 ;;
esac

# Check only the requested partition, not every node/partition.
sinfo -h -p "$PARTITION" -o '%P %a %l %D %C'
~~~

Then verify the selected input files, target-directory non-collision, exact validated module name, resource request, and complete batch script. Load the known module inside the job script; do not repeat `module avail`, `module show`, `ldd`, or compiler/MPI inventory for an unchanged software profile.

Do not run `sinfo -N`, `sacctmgr`, `lfs quota`, a full `df`/quota survey, or broad module discovery for every normal submission. Check quota/free space at initial setup, before unusually large uploads, or after a storage error.

### Targeted refresh triggers

Refresh only the affected layer when:
- The user first configures the cluster, a new partition, a new software package, or a new version/build.
- Account, QoS, partition, compiler/MPI stack, or storage location changes.
- Slurm rejects an association, QoS, partition, or resource request.
- A module fails to load, an executable/library is missing, or application startup fails.
- Upload reports insufficient space or quota.

For an account/QoS rejection, run a focused association check and inspect the selected partition ACL. For a module error, inspect only that software's module and executable. For a storage error, inspect only the target filesystem and quota. Do not turn one failure into a full-cluster diagnostic sweep.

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

For ordinary repeat submissions, use the fast-path checks above and the already verified software profile. Run the full first-use checklist only for a new account/partition/software profile or when a targeted refresh trigger occurs.

Always determine nodes, tasks, CPUs per task, memory, wall time, and accelerator requests from the current input and applicable policy. Build the script in a unique calculation directory, inspect it, upload only explicit files, verify SHA-256 locally and remotely, and preserve all existing data.

The historical fan-out suite in tests/batch/software-batch-v2/ was uploaded and submitted once on 2026-11-12. Its nine Job IDs and outcomes are recorded in that directory's README. Do not rerun its dispatcher or overwrite the remote run. CP2K 2025.1/2025.2, Gaussian, LAMMPS, and ORCA passed minimal Slurm smoke tests; QE passed a runtime-only check. GROMACS 2022.2 and the corrected PLUMED command have runtime evidence but no corrected Slurm smoke PASS. DeePMD is deferred pending a user-managed environment.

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
