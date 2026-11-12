#!/bin/bash
#SBATCH -p amd_256
#SBATCH -N 1
#SBATCH -n 1
#SBATCH --mem=2G
#SBATCH -t 00:10:00
#SBATCH -J bsm-g16
#SBATCH --chdir=/public1/home/sc50837/wcl/.hpc/software-batch-v2/gaussian16
#SBATCH -o slurm-%j.out
#SBATCH -e slurm-%j.err

set +u
ROOT=/public1/home/sc50837/wcl
G16_BIN="$ROOT/apps/g16/g16"
if [ ! -x "$G16_BIN" ]; then
    G16_BIN="$HOME/apps/g16/g16"
fi
if [ ! -x "$G16_BIN" ]; then
    echo "SMOKE_RESULT=SKIP reason=Gaussian 16 executable not found"
    exit 0
fi

G16_HOME=$(dirname "$G16_BIN")
# Gaussian expects g16root to be the parent of the g16 installation directory.
g16root=$(dirname "$G16_HOME")
export g16root
PROFILE="$G16_HOME/bsd/g16.profile"
if [ -r "$PROFILE" ]; then
    source "$PROFILE"
fi

set -eo pipefail
trap 'rc=$?; if [ "$rc" -ne 0 ]; then echo "SMOKE_RESULT=FAIL EXIT_CODE=$rc"; fi' EXIT
EXPECTED_DIR=/public1/home/sc50837/wcl/.hpc/software-batch-v2/gaussian16
[ "$(pwd -P)" = "$EXPECTED_DIR" ] || exit 20

mkdir -p scratch tmp
export GAUSS_SCRDIR="$PWD/scratch"
export TMPDIR="$PWD/tmp"
export TMP="$TMPDIR"
export TEMP="$TMPDIR"

echo "$G16_BIN" > executable.txt
echo "g16root=$g16root" > gaussian-environment.txt
echo "GAUSS_SCRDIR=$GAUSS_SCRDIR" >> gaussian-environment.txt
"$G16_BIN" < h2.com > gaussian.out 2>&1
grep -q "Normal termination of Gaussian" gaussian.out
echo "SMOKE_RESULT=PASS"
