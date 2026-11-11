# BSCC-A software and Environment Modules discovery

## Verified initialization pattern

For the observed project/home filesystem under /public1, the user successfully used:

~~~bash
source /public1/soft/modules/module.sh
~~~

Possible /public3 and /public4 module initialization files appeared in earlier user-supplied site notes. They are not selected automatically. Resolve the physical working directory first and use only the matching readable file.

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

if [[ ! -r "$MODULE_INIT" ]]; then
  echo "Module initialization file is not readable: $MODULE_INIT" >&2
  exit 2
fi

source "$MODULE_INIT"
type module
~~~

Initialize Modules in every non-interactive SSH command that uses modules and inside every batch script. The script must resolve SLURM_SUBMIT_DIR itself; do not assume the login shell's earlier environment is inherited.

## Module discovery

Use focused read-only discovery:

~~~bash
module avail
module avail mpi
module show MODULE_NAME
module list
~~~

Do not run a complete software inventory unless the user asks for it or the current software environment materially changed. Keep output bounded where possible.

A previously supplied candidate was mpi/oneAPI/2022.1. Treat it as unverified until the live module system confirms the exact module and module show output. Do not load it automatically for every application. Never mix unrelated compiler/MPI implementations without evidence.

For each requested scientific application:
1. Confirm its exact module name and version in module avail.
2. Inspect the module file with module show.
3. Load it in a clean shell initialized from the current project's storage mount.
4. Record module list, command -v APP_EXECUTABLE, and executable version/build information.
5. Check compiler, MPI, math-library, and accelerator dependencies. Avoid mixing incompatible toolchains.
6. Prepare a minimal representative Slurm smoke test only after the account, partition, time, and resource rules are known and the user authorizes the test.
7. Mark an application as validated only when a representative Slurm job completes and both an application-specific success marker and expected output artifacts are verified.

Module visibility is not proof that an executable exists. An executable version banner is not proof that it launches. A successful minimal launch is not proof of production-scale performance or scientific correctness.

## User's local scientific toolchain

Local tools identified by the user include Python with ASE, pymatgen, NumPy, SciPy, pandas, and Matplotlib, plus Multiwfn and VESTA. These are not assumed to be installed on BSCC-A. Keep analysis and visualization local unless the user explicitly asks for remote use.

Do not assume CP2K, ORCA, Quantum ESPRESSO, LAMMPS, VASP, Gaussian, or any other scientific application is installed. Add an application to this reference only after discovery and runtime validation. Record the exact module, executable, launch syntax, validation date, Job ID, and success marker.

## Safe version probes

Do not send a verbose version banner through an early-closing pipeline under set -o pipefail. Capture the full command output before printing a bounded portion:

~~~bash
version_file="$(mktemp)"
APP_EXECUTABLE --version >"$version_file" 2>&1
status=$?
sed -n '1,40p' "$version_file"
rm -f "$version_file"
exit "$status"
~~~

Record the actual exit status separately. Do not mistake a truncated version banner for successful runtime validation.
