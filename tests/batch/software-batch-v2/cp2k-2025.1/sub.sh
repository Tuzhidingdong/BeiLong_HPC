#!/bin/bash
#SBATCH -p amd_256
#SBATCH -N 1
#SBATCH -n 64
#SBATCH --mem=16G
#SBATCH -t 00:15:00
#SBATCH -J bsm-cp251
#SBATCH --chdir=/public1/home/sc50837/wcl/.hpc/software-batch-v2/cp2k-2025.1
#SBATCH -o slurm-%j.out
#SBATCH -e slurm-%j.err

# Do not enable nounset: BSCC Modules init references optional PAMENV.
set +u
source /public1/soft/modules/module.sh
module purge >/dev/null 2>&1 || true
module load cp2k/2025.1-gcc-openmpi-openblas-plumed

set -eo pipefail
trap 'rc=$?; if [ "$rc" -ne 0 ]; then echo "SMOKE_RESULT=FAIL EXIT_CODE=$rc"; fi' EXIT

EXPECTED_DIR=/public1/home/sc50837/wcl/.hpc/software-batch-v2/cp2k-2025.1
[ "$(pwd -P)" = "$EXPECTED_DIR" ] || { echo "Wrong working directory"; exit 20; }

mkdir -p tmp
export TMPDIR="$PWD/tmp"
export TMP="$TMPDIR"
export TEMP="$TMPDIR"
export OMP_NUM_THREADS=1

module list > modules.txt 2>&1
command -v cp2k.popt > executable.txt
cp2k.popt --version > version.txt 2>&1

if [ -z "$CP2K_DATA_DIR" ]; then
    echo "CP2K_DATA_DIR is not set"
    exit 21
fi
test -r "$CP2K_DATA_DIR/BASIS_MOLOPT"
test -r "$CP2K_DATA_DIR/GTH_POTENTIALS"

# Match the owner's known-good one-node, 64-rank mpirun layout.
mpirun -np 64 cp2k.popt -i h2.inp -o cp2k.out

grep -q "PROGRAM ENDED AT" cp2k.out
grep -q "ENERGY| Total FORCE_EVAL" cp2k.out
grep -q "CP2K version 2025.1" version.txt
echo "SMOKE_RESULT=PASS"
