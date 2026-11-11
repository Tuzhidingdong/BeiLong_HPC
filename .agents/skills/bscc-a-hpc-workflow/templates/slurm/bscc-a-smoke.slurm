#!/usr/bin/env bash
#SBATCH --job-name=bscc-a-smoke
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=1
#SBATCH --time=00:02:00
#SBATCH --output=slurm-%j.out
#SBATCH --error=slurm-%j.err

# No account, partition, QoS, or memory default is embedded.
# Supply only live-verified directives/options for the current account.

set -euo pipefail
if [[ -z "$SLURM_SUBMIT_DIR" ]]; then
    echo "ERROR: SLURM_SUBMIT_DIR is not set" >&2
    exit 2
fi
WORKDIR="$SLURM_SUBMIT_DIR"
cd "$WORKDIR"
WORKDIR="$(pwd -P)"

case "$WORKDIR" in
    /public1|/public1/*) MODULE_INIT=/public1/soft/modules/module.sh ;;
    *)
        echo "ERROR: no verified BSCC-A module-init mapping for $WORKDIR" >&2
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
echo "Job ID: $SLURM_JOB_ID"
echo "Submit directory: $WORKDIR"
echo "Host: $(hostname)"
echo "User: $(id -un)"
echo "Tasks: $SLURM_NTASKS"
echo "CPUs per task: $SLURM_CPUS_PER_TASK"
echo "Module initialization: $MODULE_INIT"
echo "--- module list ---"
module list 2>&1 || true

if [[ ! -r payload.txt ]]; then
    echo "ERROR: payload.txt missing or unreadable" >&2
    exit 3
fi
grep -Fxq "BSCC_A_SMOKE_PAYLOAD_V1" payload.txt
echo "--- one task execution ---"
srun -n 1 hostname
echo "BSCC_A_SMOKE_OK"
