#!/bin/bash
#SBATCH -p amd_256
#SBATCH -N 1
#SBATCH -n 1
#SBATCH --mem=4G
#SBATCH -t 00:10:00
#SBATCH -J bsm-orca
#SBATCH --chdir=/public1/home/sc50837/wcl/.hpc/software-batch-v2/orca-5.0.1
#SBATCH -o slurm-%j.out
#SBATCH -e slurm-%j.err

set +u
source /public1/soft/modules/module.sh
module purge >/dev/null 2>&1 || true
AVAILABLE=$(module -t avail orca 2>&1 | grep -E '^orca/5\.0\.1$' || true)
if [ -z "$AVAILABLE" ]; then
    echo "SMOKE_RESULT=SKIP reason=orca/5.0.1 module not listed"
    exit 0
fi
module load orca/5.0.1

set -eo pipefail
trap 'rc=$?; if [ "$rc" -ne 0 ]; then echo "SMOKE_RESULT=FAIL EXIT_CODE=$rc"; fi' EXIT
EXPECTED_DIR=/public1/home/sc50837/wcl/.hpc/software-batch-v2/orca-5.0.1
[ "$(pwd -P)" = "$EXPECTED_DIR" ] || exit 20
mkdir -p tmp
export TMPDIR="$PWD/tmp"
export TMP="$TMPDIR"
export TEMP="$TMPDIR"
module list > modules.txt 2>&1

ORCA_BIN=$(command -v orca || true)
if [ -z "$ORCA_BIN" ]; then
    echo "orca/5.0.1 loaded but executable is absent"
    exit 21
fi
echo "$ORCA_BIN" > executable.txt
"$ORCA_BIN" h2.inp > orca.out 2>&1
grep -q "ORCA TERMINATED NORMALLY" orca.out
echo "SMOKE_RESULT=PASS"
