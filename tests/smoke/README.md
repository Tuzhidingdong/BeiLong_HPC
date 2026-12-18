# BSCC-A minimal Slurm smoke test

This test validates only the access → remote working-directory module initialization → Slurm allocation → one small command → log inspection path. It does not validate CP2K or any scientific application.

## Preconditions

Do not submit until all of the following are known from live read-only inspection:

1. The dedicated Windows SSH config is used: config_bscc_a with alias bscc-a. The command shown below must match the effective `User` resolved from the dedicated SSH alias.
2. The gateway host key is verified and StrictHostKeyChecking remains enabled.
3. The intended remote test directory is on an approved storage filesystem and its module initialization file is readable.
4. The real Slurm account/association and a partition available to that account have been identified.
5. The requested wall time, task count, and any required account/partition directives comply with current BSCC-A policy.
6. The user explicitly authorizes this test submission.

~~~powershell
ssh -F "$env:USERPROFILE\.ssh\config_bscc_a" bscc-a "whoami"
~~~

## Procedure

1. Create a new, unique remote test directory under the storage location agreed with the user. Do not reuse or overwrite an existing directory.
2. Copy templates/slurm/bscc-a-smoke.slurm into that directory.
3. Add account and partition directives only from the live association and partition output. Do not add a guessed QoS or memory directive.
4. Inspect the whole script, normalize a local staging copy to UTF-8/LF, upload it through SCP using -F config_bscc_a, and verify its SHA-256.
5. Submit once with sbatch. Capture the Job ID.
6. Monitor with squeue -j JOB_ID; after it leaves the queue, inspect sacct -X -j JOB_ID --format=JobIDRaw,State,Elapsed,ExitCode.
7. Inspect the bounded stdout/stderr logs. A smoke PASS requires COMPLETED, exit code 0:0, and the BSCC_A_SMOKE_OK marker.
8. Preserve the test directory and logs for audit. Do not automatically remove remote files.

A passing smoke test proves only a minimal Slurm launch path on the selected mount. It does not validate scientific software, production performance, MPI scaling, GPU support, or scientific convergence.
