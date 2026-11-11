#!/usr/bin/env bash
# Read-only BSCC-A baseline discovery. Use only for initial/baseline inspection.
# It does not upload files, submit jobs, or modify the project.
set -u
USER_NAME="$(id -un 2>/dev/null || printf 'unknown')"
WORKDIR="$(pwd -P 2>/dev/null || pwd)"
printf '=== IDENTITY ===\n'
printf 'hostname='; hostname 2>&1 || true
printf 'hostname_fqdn='; hostname -f 2>&1 || true
printf 'user=%s\n' "$USER_NAME"
printf 'home=%s\n' "$HOME"
printf 'pwd=%s\n' "$WORKDIR"

printf '\n=== SLURM ===\n'
if command -v srun >/dev/null 2>&1; then srun --version 2>&1 || true; else echo "srun not found"; fi
if command -v sinfo >/dev/null 2>&1; then
    sinfo -o '%P %a %l %D %C' 2>&1 || true
    echo "--- nodes ---"
    sinfo -N -o '%N %P %t %c %m %G' 2>&1 || true
else echo "sinfo not found"; fi
if command -v sacctmgr >/dev/null 2>&1; then
    sacctmgr -nP show assoc user="$USER_NAME" format=User,Account,Partition,QOS 2>&1 || true
else echo "sacctmgr not found"; fi
if command -v squeue >/dev/null 2>&1; then squeue -u "$USER_NAME" 2>&1 || true; fi

printf '\n=== FILESYSTEM AND QUOTA ===\n'
df -h "$WORKDIR" 2>&1 || true
if command -v lfs >/dev/null 2>&1; then lfs quota -uh "$USER_NAME" "$WORKDIR" 2>&1 || true; else echo "lfs command not found"; fi

printf '\n=== MODULE ENVIRONMENT ===\n'
case "$WORKDIR" in
    /public1|/public1/*) MODULE_INIT=/public1/soft/modules/module.sh ;;
    *) MODULE_INIT=""; echo "No verified module-init mapping for this working directory." ;;
esac
if [[ -n "$MODULE_INIT" ]]; then
    echo "module_init=$MODULE_INIT"
    if [[ -r "$MODULE_INIT" ]]; then
        # shellcheck disable=SC1090
        if source "$MODULE_INIT"; then
            if type module >/dev/null 2>&1; then
                echo "module_function=available"
                echo "--- candidate module show: mpi/oneAPI/2022.1 ---"
                module show mpi/oneAPI/2022.1 2>&1 || true
                echo "--- current module list ---"
                module list 2>&1 || true
            else echo "module_function=unavailable"; fi
        else echo "module_initialization=failed"; fi
    else echo "module_initialization_file=not-readable"; fi
fi

printf '\n=== COMMON COMMANDS ===\n'
for cmd in sbatch squeue sacct sinfo scontrol module gcc icx mpicc mpirun srun python python3; do
    if command -v "$cmd" >/dev/null 2>&1; then
        printf '%-12s %s\n' "$cmd" "$(command -v "$cmd")"
    else
        printf '%-12s %s\n' "$cmd" "not in current PATH"
    fi
done
printf '\nPROBE_COMPLETE\n'
