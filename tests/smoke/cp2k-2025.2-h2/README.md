# CP2K 2025.2 single-node H2 smoke test

## Purpose

This is the first representative CP2K calculation test for BSCC-A. It is intentionally small: a gas-phase H2 PBE single-point energy using the site-provided CP2K 2025.2 build. The purpose is to test the complete chain:

1. explicit file staging and SHA-256 verification;
2. Slurm submission to a permitted short-test partition;
3. module initialization and CP2K launch on an allocated compute node;
4. a CP2K normal-termination marker and energy output;
5. scheduler completion and exit code 0:0.

This is not a benchmark, production parameter recommendation, multi-node test, or PLUMED test.

## Exact resource proposal

The included batch script requests:

| Setting | Value |
|---|---|
| Partition | `amd_test` |
| Account | Resolve live from the current scheduler association; not stored in this repository |
| QoS | `normal` |
| Nodes | 1 |
| Tasks | 1 |
| CPUs per task | 1 |
| Memory | 2 GB |
| Wall time | 5 minutes |

These values are grounded in the live account association, partition ACL, and observed `amd_test` 30-minute limit from 2026-11-11. Recheck `sinfo`, `squeue`, and `scontrol show partition amd_test` immediately before use. Do not use the script unchanged if the live policy has changed.

## Files

- `cp2k_h2.inp`: minimal H2 energy input.
- `cp2k-2025.2-amd_test.slurm`: one-node Slurm script that loads the exact CP2K module and checks the application output.

The script expects these CP2K data files to be readable under `CP2K_DATA_DIR`:
- `BASIS_MOLOPT`
- `GTH_POTENTIALS`

It stops before launching CP2K if either is missing.

## Run protocol

Do not submit from the local Windows directory. First choose a unique remote test directory under the user's agreed project/storage location; do not invent or reuse a directory that may contain existing work. Upload only the two files listed above through the dedicated OpenSSH config. Verify both SHA-256 hashes on the remote end before submission.

Inspect the complete remote script and current resource availability. The exact submission is:

~~~bash
sbatch cp2k-2025.2-amd_test.slurm
~~~

The script writes `slurm-JOBID.out`, `slurm-JOBID.err`, and `cp2k_h2.out` in that test directory. It does not delete or overwrite prior results deliberately; use a fresh directory for each attempt.

## PASS criteria

All conditions must be true:

- `sacct -X -j JOBID` reports `COMPLETED` and `ExitCode=0:0`.
- `cp2k_h2.out` contains `ENERGY| Total FORCE_EVAL`.
- `cp2k_h2.out` contains `PROGRAM ENDED AT`.
- The batch stdout contains `BSCC_A_CP2K_H2_SMOKE_OK`.

A queued/running job, an accepted `sbatch` response, a successful `cp2k.psmp --version`, or a log containing only an energy line is not a PASS. Record Job ID, input/script SHA-256, elapsed time, node, module list, scheduler state, exit code and output marker.

## Known boundary

The 2025.2 executable has passed login-node module-load, version-command and dynamic-library checks. This smoke test is still pending; do not describe CP2K or this Slurm script as compute-node validated until a real job passes the criteria above.
