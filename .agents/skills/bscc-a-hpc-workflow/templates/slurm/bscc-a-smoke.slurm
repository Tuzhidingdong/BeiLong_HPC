#!/usr/bin/env bash
#SBATCH --job-name=bscc-a-smoke
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=1
#SBATCH --time=00:02:00
#SBATCH --output=slurm-%j.out
#SBATCH --error=slurm-%j.err

# Intentionally no --partition, --account, --qos, or --mem defaults:
# fill these only after discovering the live BSCC-A policy and user association.

set -euo pipefail

WORKDIR="${SLURM_SUBMIT_DIR:?SLURM_SUBMIT_DIR is not set}"
cd "$WORKDIR"
WORKDIR="$(pwd -P)"

case "$WORKDIR" in
    /public1|/public1/*) MODULE_INIT=/public1/soft/modules/module.sh ;;
    /public3|/public3/*) MODULE_INIT=/public3/soft/modules/module.sh ;;
    /public4|/public4/*) MODULE_INIT=/public4/soft/modules/module.sh ;;
    *)
        echo "ERROR: no supplied BSCC-A module path matches $WORKDIR" >&2
        exit 2
        ;;
esac

if [[ ! -r "$MODULE_INIT" ]]; then
    echo "ERROR: module initialization file is not readable: $MODULE_INIT" >&2
    exit 2
fi

# shellcheck disable=SC1090
source "$MODULE_INIT"

echo "BSCC_A_SMOKE_START"
echo "Job ID: ${SLURM_JOB_ID:-unknown}"
echo "Job name: ${SLURM_JOB_NAME:-unknown}"
echo "Submit directory: $WORKDIR"
echo "Host: $(hostname)"
echo "User: $(id -un)"
echo "Tasks: ${SLURM_NTASKS:-unknown}"
echo "CPUs per task: ${SLURM_CPUS_PER_TASK:-unknown}"
echo "Module initialization: $MODULE_INIT"
echo "--- module list ---"
module list 2>&1 || true
echo "--- one task execution ---"
srun -n 1 hostname
echo "BSCC_A_SMOKE_OK"
