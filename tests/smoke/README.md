# BSCC-A minimal Slurm smoke test

This test is designed to validate only the access → working-directory module initialization → Slurm allocation → small command → log inspection path. It does not validate CP2K or any other scientific application.

## Preconditions

Do not submit until all of the following are known from a live read-only inspection:

1. SSH host-key fingerprint verified and `ssh beilong-bscc-a "whoami"` returns `sc50837`.
2. The intended remote test directory is on an approved storage filesystem and its module initialization file is readable.
3. The real Slurm account/association and a partition available to that account have been identified.
4. The requested wall time, task count, and any required account/partition directives comply with current BSCC-A policy.
5. The user explicitly authorizes this test submission.

## Procedure

1. Create a new, uniquely named remote test directory under the storage location agreed with the user. Do not reuse or overwrite an existing directory.
2. Copy `templates/slurm/bscc-a-smoke.slurm` into that directory.
3. Add `#SBATCH --account=...` and `#SBATCH --partition=...` only from the live association and partition output. Do not add a guessed QoS or memory directive.
4. Inspect the whole script, normalize a local staging copy to UTF-8/LF, upload it, and verify its SHA-256.
5. Submit once with `sbatch`. Capture the Job ID.
6. Monitor with `squeue -j JOB_ID`; after it leaves the queue, inspect `sacct -X -j JOB_ID --format=JobIDRaw,State,Elapsed,ExitCode`.
7. Inspect the bounded stdout/stderr logs. A smoke PASS requires `COMPLETED`, exit code `0:0`, and the `BSCC_A_SMOKE_OK` marker.
8. Preserve the test directory and logs for audit. Do not automatically remove remote files.

A passing smoke test proves only a minimal Slurm launch path on the selected mount. It does not validate scientific software, production performance, MPI scaling, GPU support, or scientific convergence.
