# BSCC-A software and Environment Modules discovery

## Current evidence

The project owner supplied the following initial setup pattern:

```bash
# If the working directory is on public1:
source /public1/soft/modules/module.sh

# Use the corresponding path for public3 or public4:
# source /public3/soft/modules/module.sh
# source /public4/soft/modules/module.sh

module load mpi/oneAPI/2022.1
```

These are user-supplied configuration notes, not a completed runtime validation. The module name `mpi/oneAPI/2022.1` must be checked in the live environment and should be loaded only when the target application requires it. No BSCC-A scientific application module is currently recorded as validated.

## Correct initialization sequence

Resolve the actual calculation directory first:

```bash
WORKDIR="$(pwd -P)"
case "$WORKDIR" in
  /public1|/public1/*) MODULE_INIT=/public1/soft/modules/module.sh ;;
  /public3|/public3/*) MODULE_INIT=/public3/soft/modules/module.sh ;;
  /public4|/public4/*) MODULE_INIT=/public4/soft/modules/module.sh ;;
  *)
    echo "No known BSCC-A module initialization path for: $WORKDIR" >&2
    exit 2
    ;;
esac

if [[ ! -r "$MODULE_INIT" ]]; then
  echo "Module initialization file is not readable: $MODULE_INIT" >&2
  exit 2
fi

source "$MODULE_INIT"
type module
module avail
```

Do not source more than one storage-specific module initialization file for the same job unless BSCC administrators explicitly instruct that. Do not silently fall back to a different `/publicN` path if the selected script is missing.

## Discover modules and exact dependencies

Use targeted read-only discovery:

```bash
module avail
module avail mpi
module show mpi/oneAPI/2022.1
module list
```

If the site's module implementation supports `module spider`, it may be used as an additional discovery command; do not assume it is available. For each requested application:

1. Confirm the exact module name and version in `module avail`.
2. Inspect the module file with `module show MODULE_NAME`.
3. Load the module in a clean shell initialized from the current project's storage mount.
4. Record `module list`, `command -v APP_EXECUTABLE`, and the executable version/build information.
5. Check the compiler, MPI, math library, and accelerator dependencies the module sets. Avoid mixing multiple compiler/MPI stacks.
6. Only after the above succeeds, prepare a tiny representative batch smoke test. Submit it only when the user authorizes the test and the valid account/partition/resource policy is known.
7. Mark a module/application as validated only when a representative Slurm job completes and the application-specific success marker plus expected output are verified.

A module file being visible is not proof that the executable is available. An executable being available is not proof that it launches correctly. A successful one-line launch is not proof of production-scale correctness or performance.

## User's scientific toolchain

Local Windows tools identified by the user include ASE, pymatgen, NumPy, SciPy, pandas, Matplotlib, Multiwfn, and VESTA. These are not assumed to be installed on BSCC-A. Keep local analysis local unless the user explicitly asks to use remote Python/visualization software.

Do not make assumptions about the availability or version of CP2K, ORCA, Quantum ESPRESSO, LAMMPS, VASP, Gaussian, or any other application. Add an application to this catalogue only after it has been discovered and tested, including the exact module name, executable, launch pattern, validation date, Job ID, and application success marker.

## Avoid misleading version probes

Do not run large version banners through an early-closing pipeline under `set -o pipefail`. Prefer:

```bash
version_file="$(mktemp)"
APP_EXECUTABLE --version >"$version_file" 2>&1 || version_status=$?
sed -n '1,40p' "$version_file"
rm -f "$version_file"
```

Record the command's actual exit status separately if it is part of the validation. Never treat a truncated version banner as a successful runtime test.
