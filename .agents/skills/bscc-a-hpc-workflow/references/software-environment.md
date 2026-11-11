# BSCC-A software and Environment Modules

## Confirmed initialization

The confirmed module initialization file for a working directory on /public1 is:

~~~bash
source /public1/soft/modules/module.sh
~~~

Select the initialization file from the actual physical working directory, not from a remembered home path or login node label:

~~~bash
WORKDIR="$(pwd -P)"
case "$WORKDIR" in
  /public1|/public1/*) MODULE_INIT=/public1/soft/modules/module.sh ;;
  *)
    echo "No verified BSCC-A module-init mapping for: $WORKDIR" >&2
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

A batch job must repeat this logic using its own working directory. Do not assume the login shell's loaded Modules environment is inherited by Slurm.

## Discover, inspect, and load modules

Use focused read-only discovery:

~~~bash
source /public1/soft/modules/module.sh
module avail
module avail mpi
module show mpi/oneAPI/2022.1
module list
~~~

The user supplied mpi/oneAPI/2022.1 as a candidate module. Treat it as an **unverified candidate**, not as a default application module. Do not load it automatically for every calculation.

For each requested application:

1. Confirm its exact module name and version in the live module tree.
2. Inspect the module with module show MODULE_NAME.
3. Load it in a clean shell initialized from the current project filesystem.
4. Record module list, command -v EXECUTABLE, and application version/build configuration.
5. Check compiler, MPI, math-library and accelerator dependencies. Do not mix unrelated compiler or MPI stacks.
6. Validate launch behavior with a tiny representative Slurm job only when the user authorizes the test and live account/partition access is known.
7. Mark the application as validated only after a Slurm run completes and its application-specific success marker and expected output are verified.

A visible module is not proof that the executable is usable. A version command is not proof that a parallel application launches. A one-line launch is not production-scale validation.

## Software evidence labels

- **DISCOVERED:** module/executable is visible in the current module environment.
- **LOAD-TESTED:** module loads and expected executable/dependencies are present.
- **SLURM-SMOKE-PASSED:** a small authorized Slurm test completed with an application marker.
- **PRODUCTION-VALIDATED:** a representative production workload completed and was reviewed. Never infer this from a smoke test.

No scientific application module or production workload is currently recorded as validated for BSCC-A in this repository. Add exact versions, commands, validation dates and Job IDs only from live evidence supplied or collected during an authorized test.

## Avoid misleading version probes

Do not pipe a verbose version banner into an early-closing reader under set -o pipefail; the upstream process may receive SIGPIPE. Capture the full output first:

~~~bash
version_file="$(mktemp)"
status=0
APP_EXECUTABLE --version >"$version_file" 2>&1 || status=$?
sed -n '1,40p' "$version_file"
printf 'exit_status=%s\n' "$status"
rm -f "$version_file"
~~~

Do not treat a truncated banner or an executable found on PATH as proof of a successful scientific run.
