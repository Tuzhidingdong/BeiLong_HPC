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

STAGED_INPUTS=()

orca_cleanup() {
    local saved_rc=$?
    trap - EXIT
    set +e
    local artifact artifact_name destination staged_input is_staged temp_file
    if [[ -n "$SCRATCH_DIR" && -d "$SCRATCH_DIR" ]]; then
        shopt -s dotglob nullglob
        for artifact in "$SCRATCH_DIR"/*; do
            [[ -f "$artifact" && ! -L "$artifact" ]] || continue
            case "${artifact##*/}" in
                *.tmp|*SHARKINP*) continue ;;
            esac
            artifact_name="${artifact##*/}"
            destination="$INPUT_DIR/$artifact_name"
            # Refuse to replace symlinks, directories, or other non-regular targets.
            [[ ! -L "$destination" && ! -d "$destination" ]] || continue
            [[ ! -e "$destination" || -f "$destination" ]] || continue

            is_staged=0
            for staged_input in "${STAGED_INPUTS[@]}"; do
                if [[ "$artifact_name" == "$staged_input" ]]; then
                    is_staged=1
                    break
                fi
            done
            if [[ "$is_staged" -eq 1 && -f "$destination" ]] && cmp -s -- "$artifact" "$destination"; then
                continue
            fi

            temp_file="$(mktemp -- "$INPUT_DIR/.orca-return.XXXXXX")" || continue
            if cp -p -- "$artifact" "$temp_file"; then
                # Recheck immediately before the atomic rename.
                if [[ -L "$destination" || -d "$destination" || ( -e "$destination" && ! -f "$destination" ) ]]; then
                    rm -f -- "$temp_file"
                    continue
                fi
                mv -fT -- "$temp_file" "$destination" 2>/dev/null || rm -f -- "$temp_file"
            else
                rm -f -- "$temp_file"
            fi
        done
        cd -- "$WORKDIR" >/dev/null 2>&1 || true
        rm -rf -- "$SCRATCH_DIR"
    fi
    exit "$saved_rc"
}
trap orca_cleanup EXIT

export TMPDIR="$SCRATCH_DIR"
export ORCA_TMPDIR="$SCRATCH_DIR"
cp -p -- "$INPUT_DIR"/@@INPUT_NAME@@ "$SCRATCH_DIR"/
STAGED_INPUTS+=("$(basename -- @@INPUT_NAME@@)")
for candidate in "$INPUT_DIR"/*.xyz "$INPUT_DIR"/*.gbw "$INPUT_DIR"/*.hess "$INPUT_DIR"/*.cmp "$INPUT_DIR"/*.bas "$INPUT_DIR"/*.pot "$INPUT_DIR"/*.pc; do
    [[ -f "$candidate" && ! -L "$candidate" ]] || continue
    case "${candidate##*/}" in
        *.tmp|*SHARKINP*) continue ;;
    esac
    [[ "$candidate" == "$INPUT_DIR"/@@INPUT_NAME@@ ]] && continue
    cp -p -- "$candidate" "$SCRATCH_DIR"/
    STAGED_INPUTS+=("${candidate##*/}")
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
