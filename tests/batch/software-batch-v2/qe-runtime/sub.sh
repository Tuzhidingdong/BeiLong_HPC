#!/bin/bash
#SBATCH -p amd_256
#SBATCH -N 1
#SBATCH -n 1
#SBATCH --mem=2G
#SBATCH -t 00:05:00
#SBATCH -J bsm-qe
#SBATCH --chdir=/public1/home/sc50837/wcl/.hpc/software-batch-v2/qe-runtime
#SBATCH -o slurm-%j.out
#SBATCH -e slurm-%j.err

set +u
source /public1/soft/modules/module.sh
module purge >/dev/null 2>&1 || true
MODULE_CANDIDATES=$(module -t avail qe 2>&1 |
    awk 'index($0, "qe/") == 1 {print $1}' | sort -Vr -u || true)

SELECTED_MODULE=
PW_BIN=
while IFS= read -r candidate; do
    [ -n "$candidate" ] || continue
    module purge >/dev/null 2>&1 || true
    if module load "$candidate" > module-load.txt 2>&1; then
        candidate_path=$(command -v pw.x || true)
        if [ -n "$candidate_path" ]; then
            SELECTED_MODULE=$candidate
            PW_BIN=$candidate_path
            break
        fi
    fi
done <<EOF
$MODULE_CANDIDATES
EOF

if [ -z "$SELECTED_MODULE" ] || [ -z "$PW_BIN" ]; then
    echo "SMOKE_RESULT=SKIP reason=no loadable QE module with pw.x executable"
    exit 0
fi

set -eo pipefail
trap 'rc=$?; if [ "$rc" -ne 0 ]; then echo "SMOKE_RESULT=FAIL EXIT_CODE=$rc"; fi' EXIT
EXPECTED_DIR=/public1/home/sc50837/wcl/.hpc/software-batch-v2/qe-runtime
[ "$(pwd -P)" = "$EXPECTED_DIR" ] || exit 20
mkdir -p tmp
export TMPDIR="$PWD/tmp"
export TMP="$TMPDIR"
export TEMP="$TMPDIR"

echo "$SELECTED_MODULE" > selected-module.txt
echo "$PW_BIN" > executable.txt
module list > modules.txt 2>&1

set +e
timeout 30s "$PW_BIN" -help > qe-help.txt 2>&1
HELP_STATUS=$?
set -e
if [ ! -s qe-help.txt ]; then
    set +e
    timeout 30s "$PW_BIN" -h > qe-help.txt 2>&1
    HELP_STATUS=$?
    set -e
fi
grep -Eiq "PWSCF|Quantum ESPRESSO|Program PWSCF" qe-help.txt
echo "RUNTIME_ONLY=PASS (no pseudopotential supplied; no SCF calculation attempted)"
echo "SMOKE_RESULT=PASS"
