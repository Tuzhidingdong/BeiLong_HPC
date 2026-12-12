#!/usr/bin/env bash
@@SBATCH_DIRECTIVES@@

# ORCA owns its MPI process layout through the %pal nprocs block in the input.
# Do not wrap ORCA in mpirun/srun: call the absolute executable resolved by which.
set -eo pipefail
umask 077
WORKDIR="$(pwd)"
cd -- "$WORKDIR"
@@OUTPUT_SETUP@@
@@DECK_SETUP@@
source /public1/soft/modules/module.sh
@@PREREQUISITE_MODULE_LOADS@@
module load @@MODULE_NAME@@
@@THREAD_EXPORTS@@
ORCA_EXE="$(which orca)"
case "$ORCA_EXE" in /*) ;; *) echo "ORCA executable path is not absolute" >&2; exit 127;; esac
"$ORCA_EXE" @@INPUT_NAME@@ > "$WORKDIR"/@@STDOUT_PATH@@
