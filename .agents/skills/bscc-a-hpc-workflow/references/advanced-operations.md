# Advanced BSCC-A operations

This layer adds an auditable local job ledger, read-only scheduler synchronization, evidence-based resource advice, and bounded failure triage. It does not make scientific choices, change submitted scripts, resubmit jobs, or cancel work.

## 1. Local job records

After sbatch returns a real Job ID, create a local record from the active project root:

~~~powershell
$Python = (Get-Command python -ErrorAction Stop).Source
$Skill = ".agents\skills\bscc-a-hpc-workflow"
& $Python "$Skill\scripts\bscc_a_job_record.py" create --project-root "." --job-id 123456 --software CP2K --module "EXACT_MODULE_FROM_LIVE_DISCOVERY" --purpose production --workload-class "cp2k-water-64-aimd" --primary-input "input\H2O-64.inp" --input "input\BASIS_MOLOPT" --script "input\job.slurm" --remote-dir "/public1/home/<resolved-ssh-user>/wcl/hpc/jobs/run-opaque-id" --partition "amd_256" --nodes 1 --ntasks 8 --cpus-per-task 1 --mem 32G --time 02:00:00
~~~

Use the actual active workspace root, exact local input and script paths, remote calculation directory, software module, and resources. Do not copy the illustrative module, directory, partition, or resource values above. The example's remote directory is intentionally an opaque run-ID path under `/public1/home/<resolved-ssh-user>/wcl/hpc/jobs/`; do not expose descriptive project or workload names through the scheduler-visible working directory. Every batch script must set `#SBATCH --job-name=wcl` exactly, use generic log names under `wcl/hpc/logs/`, and apply `umask 077` in the submitting shell before `sbatch` and again in the batch script. Ensure the log directory exists with mode 700 before submission. For an unknown account association, leave account unset; never fill it with the UCAS account.

The helper hashes only explicitly named regular files. Its records are local operational metadata, not scheduler-visible names. Keep detailed software, project, workload-class, and purpose labels in these private local records and in permission-protected files under the remote `wcl` workspace; never put them in Slurm `--job-name`, stdout/stderr paths, or other scheduler-visible directives. It stores records at:

~~~text
<project-root>/.agents/skills/bscc-a-hpc-workflow/.hpc/job-records/
~~~

The nested .gitignore keeps local absolute paths and operational metadata out of Git. This local `.hpc/job-records` path is separate from the remote BSCC-A directory layout and is not being renamed by the remote `.hpc` → `hpc` policy. Records include primary input and dependency hashes, script hash, project and remote paths, requested resources, scheduler state, application marker, and selected result hashes.

Purpose defaults to smoke. Set production explicitly only for real scientific calculations. Use a meaningful, repeatable workload-class label that distinguishes system size and calculation type; do not mix unrelated workloads under labels such as just CP2K.

## 2. Synchronize Slurm status

The sync helper makes read-only sacct queries over the dedicated BSCC alias and SSH config. It does not use the default SSH config and does not prompt interactively for a private-key passphrase.

~~~powershell
& $Python "$Skill\scripts\bscc_a_job_record.py" sync --project-root "." --job-id 123456 --connection-alias "bscc-a" --ssh-config "$env:USERPROFILE\.ssh\config_bscc_a" --ssh-executable "$env:WINDIR\System32\OpenSSH\ssh.exe"
~~~

If the accounting service has not indexed the Job ID yet, the helper reports that without inventing a state. Retry the read-only sync later. It records allocation state, elapsed time, node list, exit code, and the largest observed per-task MaxRSS. MaxRSS is not the total MPI-job memory.

List and inspect records:

~~~powershell
& $Python "$Skill\scripts\bscc_a_job_record.py" list --project-root "."
& $Python "$Skill\scripts\bscc_a_job_record.py" show --project-root "." --job-id 123456
~~~

## 3. Record application-level outcome

Scheduler completion is not application success. Inspect the application's normal termination marker and required output artifacts, then record the independent check:

~~~powershell
& $Python "$Skill\scripts\bscc_a_job_record.py" update --project-root "." --job-id 123456 --application-ok yes --marker "PROGRAM ENDED AT" --stdout "input\slurm-123456.out" --stderr "input\slurm-123456.err" --result "input\H2O-64.out"
~~~

Use application-ok no for a confirmed application failure. Leave it unknown until the log and expected outputs have actually been checked. A record is PASS only when Slurm reports COMPLETED, exit code 0:0, and the application normal-termination check is true.

## 4. Evidence-based resource advice

Use the advisor only when the same local project has successful production records matching the exact software, module, and workload class:

~~~powershell
& $Python "$Skill\scripts\bscc_a_resource_advisor.py" --project-root "." --software CP2K --module "EXACT_MODULE_FROM_LIVE_DISCOVERY" --workload-class "cp2k-water-64-aimd"
~~~

Rules:
- Smoke and benchmark jobs are excluded.
- No matching production history returns INSUFFICIENT_EVIDENCE; the Agent must not invent a resource estimate.
- The latest successful resource layout is only a reference, not an optimized setting.
- Runtime advice uses measured elapsed time with a configurable margin (default 1.5).
- Memory advice requires a verified whole-job peak, or single-task/single-node observations. For multi-task MPI jobs, MaxRSS is per task; it is not aggregate job memory. If aggregate memory evidence is unavailable, the advisor withholds a numeric whole-job estimate.
- The output is advisory only. It never edits SBATCH directives or submits a job.

Never use smoke-test resource requests as production recommendations.

## 5. Bounded failure diagnosis

The diagnostic helper is stored in the local Skill, so stage that one helper into the already-existing remote job directory before running it. Do not overwrite a remote file with the same name; use a unique diagnostic filename or stop if it already exists. Verify the helper hash after transfer.

~~~powershell
$SshExe = "$env:WINDIR\System32\OpenSSH\ssh.exe"
$ScpExe = "$env:WINDIR\System32\OpenSSH\scp.exe"
$SshConfig = Join-Path $env:USERPROFILE ".ssh\config_bscc_a"
$Diag = ".agents\skills\bscc-a-hpc-workflow\scripts\bscc_a_job_diagnose.sh"
$LocalHash = (Get-FileHash -Algorithm SHA256 $Diag).Hash.ToLowerInvariant()
$RemoteDir = "/absolute/existing/job-directory"
$RemoteHelper = "$RemoteDir/bscc_a_job_diagnose.sh"

& $SshExe -F $SshConfig bscc-a "test ! -e '$RemoteHelper'"
if ($LASTEXITCODE -ne 0) {
    throw "Remote diagnostic helper already exists; choose a unique filename or stop. Nothing was overwritten."
}

& $ScpExe -F $SshConfig $Diag "bscc-a:$RemoteDir/"
if ($LASTEXITCODE -ne 0) { throw "SCP upload failed." }

$RemoteHash = (& $SshExe -F $SshConfig bscc-a "sha256sum '$RemoteHelper'").Split()[0].ToLowerInvariant()
if ($LASTEXITCODE -ne 0 -or $RemoteHash -ne $LocalHash) {
    throw "Diagnostic helper SHA-256 mismatch; do not execute it."
}

& $SshExe -F $SshConfig bscc-a "cd '$RemoteDir' && bash bscc_a_job_diagnose.sh 123456 slurm-123456.out application.out"
~~~

It reports allocation state separately from step-level utilization and scans bounded sections of only the named logs. It does not search directories, change calculation files, cancel jobs, or resubmit work.

Classify the responsible layer before changing anything:
- Scheduler/resource: OUT_OF_MEMORY, TIMEOUT, NODE_FAIL, or preemption.
- Environment/launch: module load, missing executable/library, MPI/PMIx/UCX startup.
- Input/dependency: missing file, invalid path, inaccessible basis/potential/force-field file.
- Application: parser/runtime error, SCF failure, or other numerical convergence failure.
- Scientific review: normal program termination does not prove the intended scientific result is valid.

Fix the smallest responsible layer and rerun only the failed work. Do not automatically increase resource requests or resubmit numerical failures without diagnosis.

For a simple log view, prefer an inline remote command so no helper needs to be staged:

~~~powershell
& $SshExe -F $SshConfig bscc-a "tail -n 80 '/absolute/remote/job-directory/slurm-123456.out'"
~~~

The standalone bscc_a_log_tail.sh helper can also be staged like the diagnosis helper when its argument validation is useful. The maximum tail length is bounded. Do not dump full large logs into the Agent context.

## 6. Operational loop

1. Inspect the primary input and only its referenced dependencies locally.
2. Reuse the verified account/QoS and software profile. For an ordinary repeat submission, query only the selected partition's availability/time limit and verify the target path; do not repeat `sacctmgr`, full-node inventory, quota scans, `module avail/show`, or `ldd`.
3. Consult matching successful production history if it exists; otherwise prepare a transparent resource preview without inventing values.
4. Stage a unique remote directory, normalize the staged batch script, upload only selected files, and verify SHA-256.
5. Submit only when requested and when inputs, path, module, and resource request are resolved.
6. Create the local job record after sbatch returns a Job ID.
7. Monitor scheduler state and logs with bounded queries.
8. Diagnose failures before changing resources or retrying. Refresh only the layer implicated by the error; run full discovery only after a material environment/account/partition change.
9. Retrieve only selected outputs to the primary local input directory, preserving existing files.
10. Record application outcome and result hashes.
