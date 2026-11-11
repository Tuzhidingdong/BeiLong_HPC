#!/usr/bin/env bash
#SBATCH --job-name=cp2k-h2-smoke
#SBATCH --partition=amd_test
#SBATCH --account=newbscc-a
#SBATCH --qos=normal
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=1
#SBATCH --mem=2G
#SBATCH --time=00:05:00
#SBATCH --output=slurm-%j.out
#SBATCH --error=slurm-%j.err

set -euo pipefail

WORKDIR="${SLURM_SUBMIT_DIR:?SLURM_SUBMIT_DIR is not set}"
cd "$WORKDIR"
WORKDIR="$(pwd -P)"

case "$WORKDIR" in
    /public1|/public1/*) MODULE_INIT=/public1/soft/modules/module.sh ;;
    /public3|/public3/*) MODULE_INIT=/public3/soft/modules/module.sh ;;
    /public4|/public4/*) MODULE_INIT=/public4/soft/modules/module.sh ;;
    *)
        echo "ERROR: no known module init for $WORKDIR" >&2
        exit 2
        ;;
esac

if [[ ! -r "$MODULE_INIT" ]]; then
    echo "ERROR: module init is not readable: $MODULE_INIT" >&2
    exit 2
fi

# shellcheck disable=SC1090
source "$MODULE_INIT"
module purge
module load cp2k/cp2k-2025.2-plumed

if ! CP2K_EXE="$(command -v cp2k.psmp)" || [[ ! -x "$CP2K_EXE" ]]; then
    echo "ERROR: cp2k.psmp was not found or is not executable" >&2
    exit 3
fi

if ! command -v mpirun >/dev/null 2>&1; then
    echo "ERROR: mpirun is missing after loading the CP2K module" >&2
    exit 4
fi

if [[ -z "${CP2K_DATA_DIR:-}" ]]; then
    echo "ERROR: CP2K_DATA_DIR was not set by the module" >&2
    exit 5
fi

for data_file in BASIS_MOLOPT GTH_POTENTIALS; do
    if [[ ! -r "$CP2K_DATA_DIR/$data_file" ]]; then
        echo "ERROR: required CP2K data file missing: $CP2K_DATA_DIR/$data_file" >&2
        exit 6
    fi
done

export OMP_NUM_THREADS="${SLURM_CPUS_PER_TASK:-1}"
export OMP_PLACES=cores
export OMP_PROC_BIND=close

echo "BSCC_A_CP2K_H2_SMOKE_START"
echo "JOB_ID=${SLURM_JOB_ID:-unknown}"
echo "HOST=$(hostname)"
echo "WORKDIR=$WORKDIR"
echo "CP2K_MODULE=cp2k/cp2k-2025.2-plumed"
echo "CP2K_EXECUTABLE=$CP2K_EXE"
echo "CP2K_DATA_DIR=$CP2K_DATA_DIR"
echo "MPI_EXECUTABLE=$(command -v mpirun)"
echo "OMP_NUM_THREADS=$OMP_NUM_THREADS"
echo "--- MODULE LIST ---"
module list 2>&1

mpirun -np "${SLURM_NTASKS:-1}" "$CP2K_EXE" -i cp2k_h2.inp -o cp2k_h2.out

if ! grep -Fq "ENERGY| Total FORCE_EVAL" cp2k_h2.out; then
    echo "ERROR: CP2K energy result marker was not found" >&2
    exit 10
fi

if ! grep -Fq "PROGRAM ENDED AT" cp2k_h2.out; then
    echo "ERROR: CP2K normal-termination marker was not found" >&2
    exit 11
fi

echo "BSCC_A_CP2K_H2_SMOKE_OK"
