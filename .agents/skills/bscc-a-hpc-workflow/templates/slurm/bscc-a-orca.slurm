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
INPUT_DIR="$PWD"
source /public1/soft/modules/module.sh
@@PREREQUISITE_MODULE_LOADS@@
module load @@MODULE_NAME@@
@@THREAD_EXPORTS@@
ORCA_EXE="$(which orca)"
case "$ORCA_EXE" in /*) ;; *) echo "ORCA executable path is not absolute" >&2; exit 127;; esac

JOB_TAG="${SLURM_JOB_ID:-$$}"
NODE_COUNT="${SLURM_JOB_NUM_NODES:-${SLURM_NNODES:-1}}"
if [[ "$NODE_COUNT" == "1" && -n "$SLURM_TMPDIR" && -d "$SLURM_TMPDIR" && -w "$SLURM_TMPDIR" ]]; then
    SCRATCH_DIR="${SLURM_TMPDIR}/orca-run-${JOB_TAG}"
else
    SCRATCH_DIR="${WORKDIR}/.orca_run_${JOB_TAG}"
fi
mkdir -m 700 -- "$SCRATCH_DIR"

orca_cleanup() {
    local saved_rc=$?
    trap - EXIT
    set +e
    if [[ -n "$SCRATCH_DIR" && -d "$SCRATCH_DIR" ]]; then
        shopt -s dotglob nullglob
        for artifact in "$SCRATCH_DIR"/*; do
            [[ -f "$artifact" && ! -L "$artifact" ]] || continue
            case "${artifact##*/}" in
                *.tmp|*SHARKINP*) continue ;;
            esac
            cp -p -n -- "$artifact" "$INPUT_DIR"/ 2>/dev/null || true
        done
        rm -rf -- "$SCRATCH_DIR"
    fi
    exit "$saved_rc"
}
trap orca_cleanup EXIT

export TMPDIR="$SCRATCH_DIR"
export ORCA_TMPDIR="$SCRATCH_DIR"
cp -p -- "$INPUT_DIR"/@@INPUT_NAME@@ "$SCRATCH_DIR"/
for candidate in "$INPUT_DIR"/*.xyz "$INPUT_DIR"/*.gbw "$INPUT_DIR"/*.hess "$INPUT_DIR"/*.cmp "$INPUT_DIR"/*.bas "$INPUT_DIR"/*.pot "$INPUT_DIR"/*.pc; do
    [[ -f "$candidate" && ! -L "$candidate" ]] || continue
    case "${candidate##*/}" in
        *.tmp|*SHARKINP*) continue ;;
    esac
    [[ "$candidate" == "$INPUT_DIR"/@@INPUT_NAME@@ ]] && continue
    cp -p -- "$candidate" "$SCRATCH_DIR"/
done

cd -- "$SCRATCH_DIR"
set +e
"$ORCA_EXE" "$(basename -- @@INPUT_NAME@@)" > "$WORKDIR"/@@STDOUT_PATH@@
ORCA_RC=$?
set -e
if [[ "$ORCA_RC" -ne 0 ]]; then
    exit "$ORCA_RC"
fi
if ! grep -q -- 'ORCA TERMINATED NORMALLY' "$WORKDIR"/@@STDOUT_PATH@@; then
    echo "ERROR: ORCA returned 0 without ORCA TERMINATED NORMALLY in its output" >&2
    exit 12
fi
