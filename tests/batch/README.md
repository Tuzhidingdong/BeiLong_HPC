# BSCC-A software validation

## Historical execution

The original monolithic runner Job 12475257 (2026-11-12) failed in test-harness initialization: eight checks hit the Modules `PAMENV`/nounset issue and Gaussian also needed `g16root` set before its profile was sourced. That run did not test the applications.

The corrected historical v2 fan-out suite was uploaded with SHA-256 verification and remote `bash -n` checks, then submitted once. It created nine jobs. The outcomes are:

| Software | Job ID | Slurm / exit | Application result |
|---|---:|---|---|
| CP2K 2025.1 | 12476272 | COMPLETED / 0:0 | PASS |
| CP2K 2025.2 | 12476273 | COMPLETED / 0:0 | PASS |
| DeePMD import | 12476274 | FAILED / 1:0 | FAIL; public module's Python path was unusable |
| Gaussian 16 | 12476275 | COMPLETED / 0:0 | PASS |
| GROMACS | 12476276 | FAILED / 127:0 | FAIL; initial module selection was unsuitable |
| LAMMPS | 12476277 | COMPLETED / 0:0 | PASS |
| ORCA 5.0.1 | 12476278 | COMPLETED / 0:0 | PASS |
| PLUMED 2.5.4 | 12476279 | FAILED / 1:0 | FAIL; test used unsupported `plumed --version` |
| Quantum ESPRESSO | 12476280 | COMPLETED / 0:0 | PASS; runtime/help check only |

Follow-up checks subsequently confirmed that GROMACS 2022.2 loads, has no missing shared libraries, and `gmx_mpi --version` runs. The correct standalone PLUMED version command is `plumed info --version`. Neither corrected invocation has yet been recorded as a full Slurm smoke PASS. DeePMD has no public module suitable for the attempted Python import; its private account-level environment is deferred until needed.

## Do not rerun v2

The v2 remote run, lock, submission table, logs, and outputs are historical records and must be preserved. Do not rerun its dispatcher or upload over its remote directory.

All v2 files and outputs are under:

~~~text
/public1/home/<resolved-ssh-user>/wcl/.hpc/software-batch-v2/
~~~

## Resource lesson and future retest design

The observed BSCC-A policy on `amd_256` was `SelectType=select/linear` and `OverSubscribe=NO`. Even a one-task job was accounted as 64 CPUs, i.e. a full node. Therefore a future complete retest should use three allocations, not nine:

1. CP2K 2025.1: one node, 64 tasks, explicit memory.
2. CP2K 2025.2: one node, 64 tasks, explicit memory.
3. One node for small serial checks (Gaussian, LAMMPS, ORCA, GROMACS, QE, and PLUMED), executed sequentially in isolated subprocesses, working directories, logs, and result records. Exclude DeePMD until the private environment is configured.

This three-allocation plan is a scheduling recommendation, not a completed test run. Do not infer the untested GROMACS MD or corrected PLUMED Slurm smoke from module/CLI checks alone.

All future project files, scratch, logs, inputs, outputs, and records must stay below `/public1/home/<resolved-ssh-user>/wcl`. New runs use the visible `/public1/home/<resolved-ssh-user>/wcl/hpc/` directory tree (jobs, logs, records, inputs, outputs, cache, tmp) and every Slurm script uses exactly `#SBATCH --job-name=wcl`. The historical v2 run remains in its original hidden `.hpc/software-batch-v2/` location; do not move, rename, delete, or rerun it as part of this policy update.