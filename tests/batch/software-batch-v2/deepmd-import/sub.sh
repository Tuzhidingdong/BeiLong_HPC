#!/bin/bash
#SBATCH -p amd_256
#SBATCH -N 1
#SBATCH -n 1
#SBATCH --mem=4G
#SBATCH -t 00:05:00
#SBATCH -J bsm-deepmd
#SBATCH --chdir=/public1/home/sc50837/wcl/.hpc/software-batch-v2/deepmd-import
#SBATCH -o slurm-%j.out
#SBATCH -e slurm-%j.err

set +u
source /public1/soft/modules/module.sh
module purge >/dev/null 2>&1 || true
AVAILABLE=$(module -t avail deepmd-kit 2>&1 | grep -E '^deepmd-kit/r0\.11-fenggl$' || true)
if [ -z "$AVAILABLE" ]; then
    echo "SMOKE_RESULT=SKIP reason=deepmd-kit/r0.11-fenggl module not listed"
    exit 0
fi
module load deepmd-kit/r0.11-fenggl

set -eo pipefail
trap 'rc=$?; if [ "$rc" -ne 0 ]; then echo "SMOKE_RESULT=FAIL EXIT_CODE=$rc"; fi' EXIT
EXPECTED_DIR=/public1/home/sc50837/wcl/.hpc/software-batch-v2/deepmd-import
[ "$(pwd -P)" = "$EXPECTED_DIR" ] || exit 20
mkdir -p tmp cache
export TMPDIR="$PWD/tmp"
export TMP="$PWD/tmp"
export TEMP="$PWD/tmp"
export XDG_CACHE_HOME="$PWD/cache"
export PYTHONDONTWRITEBYTECODE=1
module list > modules.txt 2>&1

PYTHON_BIN=$(command -v python || command -v python3 || true)
if [ -n "$PYTHON_BIN" ]; then
    "$PYTHON_BIN" -c 'import deepmd; print("DEEPMD_IMPORT=PASS"); print("DEEPMD_VERSION=" + str(getattr(deepmd, "__version__", "not-exposed")))'
elif command -v dp >/dev/null 2>&1; then
    dp --version
else
    echo "DeepMD module loaded but neither Python nor dp command is available"
    exit 21
fi
echo "SMOKE_RESULT=PASS"
