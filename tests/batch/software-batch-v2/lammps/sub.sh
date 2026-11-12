#!/bin/bash
#SBATCH -p amd_256
#SBATCH -N 1
#SBATCH -n 1
#SBATCH --mem=2G
#SBATCH -t 00:05:00
#SBATCH -J bsm-lmp
#SBATCH --chdir=/public1/home/sc50837/wcl/.hpc/software-batch-v2/lammps
#SBATCH -o slurm-%j.out
#SBATCH -e slurm-%j.err

set +u
source /public1/soft/modules/module.sh
module purge >/dev/null 2>&1 || true
MODULE_CANDIDATES=$(module -t avail lammps 2>&1 |
    awk 'index($0, "lammps/") == 1 {print $1}' | sort -Vr -u || true)

SELECTED_MODULE=
LMP_BIN=
while IFS= read -r candidate; do
    [ -n "$candidate" ] || continue
    module purge >/dev/null 2>&1 || true
    if module load "$candidate" > module-load.txt 2>&1; then
        for name in lmp lmp_mpi lmp_openmpi lmp_intel_cpu_intelmpi lmp_intel_cpu_intelmpi_omp; do
            candidate_path=$(command -v "$name" || true)
            if [ -n "$candidate_path" ]; then
                SELECTED_MODULE=$candidate
                LMP_BIN=$candidate_path
                break
            fi
        done
    fi
    [ -n "$LMP_BIN" ] && break
done <<EOF
$MODULE_CANDIDATES
EOF

if [ -z "$SELECTED_MODULE" ] || [ -z "$LMP_BIN" ]; then
    echo "SMOKE_RESULT=SKIP reason=no loadable LAMMPS module with recognized executable"
    exit 0
fi

set -eo pipefail
trap 'rc=$?; if [ "$rc" -ne 0 ]; then echo "SMOKE_RESULT=FAIL EXIT_CODE=$rc"; fi' EXIT
EXPECTED_DIR=/public1/home/sc50837/wcl/.hpc/software-batch-v2/lammps
[ "$(pwd -P)" = "$EXPECTED_DIR" ] || exit 20
mkdir -p tmp
export TMPDIR="$PWD/tmp"
export TMP="$TMPDIR"
export TEMP="$TMPDIR"

echo "$SELECTED_MODULE" > selected-module.txt
echo "$LMP_BIN" > executable.txt
module list > modules.txt 2>&1
"$LMP_BIN" -in in.lj -log lammps.log -screen none
grep -q "Loop time" lammps.log
test -s lammps-smoke.data
echo "SMOKE_RESULT=PASS"
