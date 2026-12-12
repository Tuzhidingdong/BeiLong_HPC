#!/usr/bin/env bash
@@SBATCH_DIRECTIVES@@

# mpi_launcher is selected explicitly in the private resource profile.
set -eo pipefail
umask 077
WORKDIR="$(pwd)"
cd -- "$WORKDIR"
@@OUTPUT_SETUP@@
@@DECK_SETUP@@
source /public1/soft/modules/module.sh
module load @@MODULE_NAME@@
@@THREAD_EXPORTS@@
LMP_EXE="$(which @@EXECUTABLE@@)"
case "$LMP_EXE" in /*) ;; *) echo "LAMMPS executable path is not absolute" >&2; exit 127;; esac
@@MPI_COMMAND@@ > "$WORKDIR"/@@STDOUT_PATH@@
