# BSCC-A software and Environment Modules discovery

## Verified initialization pattern

For the observed project/home filesystem under /public1:

~~~bash
source /public1/soft/modules/module.sh
~~~

Resolve the physical working directory before selecting a mount-specific Modules file. Initialize Modules inside every non-interactive SSH command and every Slurm batch script. Do not assume the login shell's module environment is inherited by a job.

~~~bash
WORKDIR="$(pwd -P)"
case "$WORKDIR" in
  /public1|/public1/*) MODULE_INIT=/public1/soft/modules/module.sh ;;
  /public3|/public3/*) MODULE_INIT=/public3/soft/modules/module.sh ;;
  /public4|/public4/*) MODULE_INIT=/public4/soft/modules/module.sh ;;
  *)
    echo "No known module initialization path for: $WORKDIR" >&2
    exit 2
    ;;
esac
test -r "$MODULE_INIT" || { echo "Unreadable module init: $MODULE_INIT" >&2; exit 2; }
source "$MODULE_INIT"
type module
~~~

## Observed module and application validation (2026-11-11)

The following checks were performed by the project owner on a live BSCC-A login session. They distinguish module presence, module loading, executable version execution, and a real Slurm calculation. **No CP2K calculation has yet been run in a compute allocation.**

### CP2K 2025.2 — first smoke-test candidate

| Check | Observed result |
|---|---|
| Module | `cp2k/cp2k-2025.2-plumed` |
| Module load | PASS |
| Module dependencies | `OpenBLAS/0.3.7-wxl`, `mpi/openmpi/4.1.5-gcc12.2`, `cmake/3.28.6`; GCC `12.2-para` loaded |
| Executable | `/public1/soft/cp2k/cp2k-2025.2/exe/local/cp2k.psmp` |
| Version | CP2K 2025.2, revision `3158929` |
| Compiler / MPI | GCC 12.2.0 / Open MPI 4.1.5 |
| Build flags | OMP, libint, FFTW3, libxc, libgrpp, parallel, ScaLAPACK, MPI Fortran, XSMM, PLUMED2, libvori, libbqb |
| `--version` exit code | 0 |
| `ldd` | No missing shared libraries reported |
| Standalone `plumed` command | Not found in PATH |

The CP2K build reports the `plumed2` compile flag, so PLUMED support is compiled into this CP2K executable. The absence of a standalone `plumed` command is a separate observation; do not claim the standalone PLUMED CLI is installed. A PLUMED-enabled CP2K input has not yet been run.

Use this module as the first candidate for the single-node CP2K smoke test. This is not yet evidence of successful execution on a compute node, multi-node MPI operation, or production performance.

### CP2K 2025.1 — secondary candidate

| Check | Observed result |
|---|---|
| Module | `cp2k/2025.1-gcc-openmpi-openblas-plumed` |
| Module load | PASS |
| Dependencies | GCC 13.2.0; module prepends its bundled Open MPI 5.0.6 and related libraries |
| Executable | `/public1/soft/cp2k/cp2k-2025.1-gcc-openmpi-openblas/exe/local/cp2k.psmp` |
| Version | CP2K 2025.1, revision `9635df4` |
| `--version` exit code | 0 |
| `ldd` | No missing shared libraries reported |
| Module metadata | Explicitly says “Running on single node only” |
| Standalone `plumed` command | Not found in PATH |

Respect the module's single-node-only statement. Do not use it for multi-node work without new authoritative evidence.

### CP2K 9.1 — legacy Intel build

| Check | Observed result |
|---|---|
| Module | `cp2k/9.1-oneAPI.2022.1-plumed` |
| Module load | PASS |
| Dependencies | oneAPI 2022.1 and Intel MPI 2021.5 |
| Executable | `/public1/soft/cp2k/9.1-oneAPI.2022.1-plumed/exe/Linux-x86-64-intel-minimal/cp2k.psmp` |
| Version | CP2K 9.1, revision `d8d7100` |
| Compiler | Intel Fortran Classic 2021.5.0 |
| `--version` exit code | 0 |
| `ldd` | No missing shared libraries reported |
| Standalone `plumed` command | Not found in PATH |

This is a separately built Intel toolchain. Do not mix it with GCC/Open MPI modules.

## Validation levels and required evidence

Use explicit status levels for every application:

1. **Module visible** — exact module appears in the site's module catalogue.
2. **Module loads** — `module load` succeeds in a clean shell; record the resulting module stack.
3. **Executable runs** — exact executable is found, its version command exits 0, and `ldd` reports no missing libraries.
4. **Slurm smoke passes** — a representative minimal input runs inside an allocated compute job; scheduler state is COMPLETED with exit code 0:0; application output contains its normal-termination marker and expected result.
5. **Production profile validated** — representative workload, scale, MPI/OpenMP layout, data dependencies, and resource usage have been tested. Do not infer this from a tiny smoke test.

Never promote a lower level into a higher one. The CP2K builds listed above currently reach level 3 only.

## Consolidated software smoke matrix

The v2 suite is stored in ../../../../tests/batch/software-batch-v2/. It follows the user's established pattern: one top-level shell loops through sibling software directories and executes sbatch sub.sh; each application is therefore a separate Slurm job with an isolated Modules environment and its own resource request/logs. The dispatcher itself only submits jobs and performs no calculation on the login node.

The suite covers CP2K 2025.1 and 2025.2 (each one node, 64 tasks, explicit 16 GB), ORCA 5.0.1, the newest loadable LAMMPS and GROMACS modules, QE runtime/help, DeePMD import, standalone PLUMED CLI, and Gaussian 16. Small serial tests request one task with explicit memory. All inputs, scratch, logs, and outputs stay below /public1/home/sc50837/wcl/.hpc/software-batch-v2/.

Do not use set -u in BSCC job scripts. The site Modules initialization references optional PAMENV, so nounset mode aborts module setup. Gaussian additionally requires g16root to be set before sourcing bsd/g16.profile. Those two issues caused the nine apparent failures in v1 Job 12475257 before application execution; those records are not evidence of application failures.

Each child must report SMOKE_RESULT=PASS or SKIP/FAIL, and real calculations additionally need their application normal-termination marker and output artifact. Slurm must report COMPLETED with exit code 0:0. QE remains runtime-only until a pseudopotential is supplied; DeePMD remains import-only until a model is supplied. The v2 suite is prepared but has not yet been run.

## Module discovery

Use focused read-only discovery:

~~~bash
module avail cp2k
module show MODULE_NAME
module list
command -v APP_EXECUTABLE
APP_EXECUTABLE --version
~~~

For each requested application:
1. Confirm the exact module and version.
2. Inspect its module file and auto-loaded dependencies.
3. Load it in a clean shell initialized from the current project's storage mount.
4. Record the executable path, version/build, compiler, MPI and runtime libraries.
5. Prepare a small representative Slurm smoke test only after account, partition, time and resource rules are known.
6. Record the exact input, script hashes, Job ID, exit status and application success marker.

Do not use a verbose version banner through an early-closing pipeline under `set -o pipefail`. Capture the full output first, then print a bounded excerpt.

## CP2K data files

The CP2K 2025.2 module sets `CP2K_DATA_DIR`. Before running an input that refers to the standard data files, verify the exact files required by that input are readable, for example:

~~~bash
printf 'CP2K_DATA_DIR=%s\n' "${CP2K_DATA_DIR:-}"
test -r "$CP2K_DATA_DIR/BASIS_MOLOPT"
test -r "$CP2K_DATA_DIR/GTH_POTENTIALS"
~~~

Do not assume basis/potential filenames or external data are available merely because the executable loads. Keep user-supplied basis sets, potentials, coordinates, and include files in the explicit upload inventory and checksum them.

## User's local scientific toolchain

Local tools identified by the user include Python with ASE, pymatgen, NumPy, SciPy, pandas, and Matplotlib, plus Multiwfn and VESTA. These are not assumed to be installed on BSCC-A. Keep analysis and visualization local unless the user explicitly asks for remote use.

Do not assume ORCA, Quantum ESPRESSO, LAMMPS, VASP, Gaussian, or any other scientific application is installed. Add an application here only after discovery and runtime validation.
