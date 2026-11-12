#!/bin/bash
#SBATCH -p amd_256
#SBATCH -N 1
#SBATCH -n 1
#SBATCH --mem=1G
#SBATCH -t 00:05:00
#SBATCH -J bsm-plumed
#SBATCH --chdir=/public1/home/sc50837/wcl/.hpc/software-batch-v2/plumed
#SBATCH -o slurm-%j.out
#SBATCH -e slurm-%j.err

set +u
source /public1/soft/modules/module.sh
module purge >/dev/null 2>&1 || true
AVAILABLE=$(module -t avail plumed 2>&1 | grep -E '^plumed/2\.5\.4-intel17-cjj$' || true)
if [ -z "$AVAILABLE" ]; then
    echo "SMOKE_RESULT=SKIP reason=plumed/2.5.4-intel17-cjj module not listed"
    exit 0
fi
module load plumed/2.5.4-intel17-cjj

set -eo pipefail
trap 'rc=$?; if [ "$rc" -ne 0 ]; then echo "SMOKE_RESULT=FAIL EXIT_CODE=$rc"; fi' EXIT
EXPECTED_DIR=/public1/home/sc50837/wcl/.hpc/software-batch-v2/plumed
[ "$(pwd -P)" = "$EXPECTED_DIR" ] || exit 20
mkdir -p tmp
export TMPDIR="$PWD/tmp"
export TMP="$TMPDIR"
export TEMP="$TMPDIR"

module list > modules.txt 2>&1
PLUMED_BIN=$(command -v plumed || true)
if [ -z "$PLUMED_BIN" ]; then
    echo "PLUMED module loaded but standalone CLI is unavailable"
    exit 21
fi
echo "$PLUMED_BIN" > executable.txt
"$PLUMED_BIN" --version > plumed-version.txt 2>&1
grep -Eiq "PLUMED" plumed-version.txt
echo "SMOKE_RESULT=PASS"
