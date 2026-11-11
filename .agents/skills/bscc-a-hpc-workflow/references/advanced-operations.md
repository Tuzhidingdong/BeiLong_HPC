# Advanced BSCC-A job operations

This layer provides per-job local records, evidence-based resource review, and bounded failure triage. It does not make scientific choices, modify submitted jobs, cancel work, or resubmit automatically.

## 1. Local job record

After Slurm returns a Job ID, create a record using the local Python helper. The helper hashes only explicitly named regular files and does not upload anything.

~~~powershell
python .\.agents\skills\bscc-a-hpc-workflow\scripts\bscc_a_job_record.py create --project-root (Get-Location).Path --job-id 123456 --software CP2K --module cp2k/example-version --primary-input .\input\calculation.inp --input .\input\BASIS_MOLOPT --script .\input\job.slurm --remote-dir /public1/home/sc50837/projects/example/jobs/123456 --partition amd_256 --nodes 1 --ntasks 8 --cpus-per-task 1 --mem 32G --time 02:00:00 --success-marker "PROGRAM ENDED AT"
~~~

Do not copy the example account, partition, software module, or remote path without verifying them for the current project. Supply --account and --qos only when live discovery shows they are required and valid. The helper defaults to alias bscc-a and config %USERPROFILE%\.ssh\config_bscc_a; --ssh-config and --ssh-executable can override these when explicitly needed.

Records are stored under:

~~~text
<project-root>/.agents/skills/bscc-a-hpc-workflow/.hpc/job-records/
~~~

The local .gitignore under the Skill excludes .hpc, Python caches, and compiled Python files.

### Synchronize scheduler facts

After the job has started or accounting is available:

~~~powershell
python .\.agents\skills\bscc-a-hpc-workflow\scripts\bscc_a_job_record.py sync --project-root (Get-Location).Path --job-id 123456
~~~

The sync operation uses the dedicated SSH config and makes read-only allocation and step-level sacct queries. If accounting has not indexed the Job ID, it reports that condition without changing the record; retry the read-only sync later.

Then inspect the application log and record the independent application check:

~~~powershell
python .\.agents\skills\bscc-a-hpc-workflow\scripts\bscc_a_job_record.py update --project-root (Get-Location).Path --job-id 123456 --application-ok yes --marker "PROGRAM ENDED AT" --stdout .\input\slurm-123456.out --result .\input\calculation.out
~~~

Use --application-ok no when the application failed. Leave it unknown until the relevant marker and expected artifacts have actually been checked. A record is PASS only when Slurm is COMPLETED, exit code is 0:0, and application normal termination is true.

List or inspect records:

~~~powershell
python .\.agents\skills\bscc-a-hpc-workflow\scripts\bscc_a_job_record.py list --project-root (Get-Location).Path
python .\.agents\skills\bscc-a-hpc-workflow\scripts\bscc_a_job_record.py show --project-root (Get-Location).Path --job-id 123456
~~~

## 2. Evidence-based resource advice

Use the resource advisor only when one or more successful production runs match the exact software, module, and workload class:

~~~powershell
python .\.agents\skills\bscc-a-hpc-workflow\scripts\bscc_a_resource_advisor.py --project-root (Get-Location).Path --software CP2K --module cp2k/example-version --workload-class water-64-aimd
~~~

Rules:
- Smoke and benchmark records are excluded.
- If no matching successful production record exists, the only acceptable result is INSUFFICIENT_EVIDENCE.
- The most recent matching successful run supplies a reference layout, not an optimized recommendation.
- Wall time uses the maximum measured elapsed time with a configurable margin.
- For MPI/multi-task jobs, MaxRSS is a per-task maximum and cannot be presented as whole-job memory. Numeric memory advice requires a verified aggregate whole-job peak from Slurm TRES accounting or site monitoring. A single-task reference can use its task MaxRSS as job memory.
- The result is advisory. It never edits Slurm scripts or submits a job.

## 3. Bounded failure diagnosis

Use scripts/bscc_a_job_diagnose.sh for one Job ID and explicitly named remote log files. Transfer the helper into the job directory with SCP and verify its SHA-256 before execution, or stream it to the remote shell using a verified local procedure. Never run a recursive log scan.

It reports allocation status separately from step-level utilization and searches only the first 500 plus last 2500 lines of each named log. Typical patterns include OOM, time limit, MPI/PMIx/UCX, missing files, permission errors, convergence errors, and application termination markers.

Classify the failure before changing anything:
- Scheduler/resource: OUT_OF_MEMORY, TIMEOUT, NODE_FAIL, preemption.
- Environment/launcher: module load, missing executable/library, MPI startup.
- Input/dependency: missing file, invalid path, inaccessible basis/potential/force-field file.
- Application: parser/runtime error, SCF or other convergence failure.
- Scientific review: successful scheduler/application termination does not automatically validate the scientific result.

Fix the smallest responsible layer. Never automatically increase resources, cancel jobs, delete files, or resubmit.

## 4. Operational loop

1. Inspect the input and explicit dependencies locally.
2. Discover live Slurm/account limits and the application module.
3. Consult matching production history when it exists; otherwise do not invent resource estimates.
4. Prepare and inspect the batch script, stage only selected files, normalize the script, and verify SHA-256.
5. Submit only when the user has requested execution and the resources/destination are resolved.
6. Capture the returned Job ID and create the local record.
7. Monitor with bounded read-only scheduler queries.
8. Check application-specific success independently.
9. Retrieve selected outputs beside the primary local input and record their hashes.
10. Keep successful production records as the only resource-advice evidence base.
