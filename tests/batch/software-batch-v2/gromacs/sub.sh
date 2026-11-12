#!/bin/bash
#SBATCH -p amd_256
#SBATCH -N 1
#SBATCH -n 1
#SBATCH --mem=2G
#SBATCH -t 00:08:00
#SBATCH -J bsm-gmx
#SBATCH --chdir=/public1/home/sc50837/wcl/.hpc/software-batch-v2/gromacs
#SBATCH -o slurm-%j.out
#SBATCH -e slurm-%j.err

set +u
source /public1/soft/modules/module.sh
module purge >/dev/null 2>&1 || true
MODULE_CANDIDATES=$(module -t avail gromacs 2>&1 |
    awk 'index($0, "gromacs/") == 1 {print $1}' | sort -Vr -u || true)

SELECTED_MODULE=
GMX_BIN=
while IFS= read -r candidate; do
    [ -n "$candidate" ] || continue
    module purge >/dev/null 2>&1 || true
    if module load "$candidate" > module-load.txt 2>&1; then
        for name in gmx gmx_mpi; do
            candidate_path=$(command -v "$name" || true)
            if [ -n "$candidate_path" ]; then
                SELECTED_MODULE=$candidate
                GMX_BIN=$candidate_path
                break
            fi
        done
    fi
    [ -n "$GMX_BIN" ] && break
done <<EOF
$MODULE_CANDIDATES
EOF

if [ -z "$SELECTED_MODULE" ] || [ -z "$GMX_BIN" ]; then
    echo "SMOKE_RESULT=SKIP reason=no loadable GROMACS module with gmx executable"
    exit 0
fi

set -eo pipefail
trap 'rc=$?; if [ "$rc" -ne 0 ]; then echo "SMOKE_RESULT=FAIL EXIT_CODE=$rc"; fi' EXIT
EXPECTED_DIR=/public1/home/sc50837/wcl/.hpc/software-batch-v2/gromacs
[ "$(pwd -P)" = "$EXPECTED_DIR" ] || exit 20
mkdir -p tmp
export TMPDIR="$PWD/tmp"
export TMP="$PWD/tmp"
export TEMP="$PWD/tmp"
export OMP_NUM_THREADS=1

echo "$SELECTED_MODULE" > selected-module.txt
echo "$GMX_BIN" > executable.txt
module list > modules.txt 2>&1
"$GMX_BIN" --version > gmx-version.txt 2>&1

# Generate a self-contained 256-atom argon configuration inside wcl.
{
    echo "Argon 256 atom smoke system"
    echo "256"
    atom=0
    for ix in 0 1 2 3 4 5 6 7; do
        for iy in 0 1 2 3 4 5 6 7; do
            for iz in 0 1 2 3; do
                atom=$((atom + 1))
                x=$(awk -v i="$ix" 'BEGIN { printf "%.3f", 0.25 + 0.35*i }')
                y=$(awk -v i="$iy" 'BEGIN { printf "%.3f", 0.25 + 0.35*i }')
                z=$(awk -v i="$iz" 'BEGIN { printf "%.3f", 0.25 + 0.70*i }')
                printf "%5d%-5s%5s%5d%8.3f%8.3f%8.3f\n" "$atom" ARG AR "$atom" "$x" "$y" "$z"
            done
        done
    done
    echo "3.00000 3.00000 3.00000"
} > argon.gro

"$GMX_BIN" grompp -f argon.mdp -c argon.gro -p argon.top -o argon.tpr > grompp.out 2>&1
"$GMX_BIN" mdrun -deffnm argon -ntmpi 1 -ntomp 1 > mdrun.stdout 2>&1
test -s argon.gro
grep -q "Finished mdrun" argon.log
echo "SMOKE_RESULT=PASS"
