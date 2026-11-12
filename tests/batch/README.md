# BSCC-A software validation

The original one-allocation runner is retired. Its Job 12475257 failure on 2026-11-12 was caused by the test harness, not nine independent application failures:

- Eight child checks failed at Modules initialization because the old runner enabled set -u and the site init referenced unset PAMENV.
- Gaussian additionally failed because g16root was unset before sourcing the Gaussian profile.

Do not rerun or use run-batch-smoke.slurm.

Use the corrected independent-job suite in software-batch-v2/README.md. It follows the user's own pattern: loop over sibling directories and call sbatch sub.sh in each. Every application gets its own allocation, module environment, resource request, and logs.

All remote files and generated results are restricted to:

~~~text
/public1/home/sc50837/wcl/.hpc/software-batch-v2/
~~~

The v2 scripts have not yet been submitted. See the linked README for synchronization, checksum verification, syntax checks, dispatch, and result collection.
