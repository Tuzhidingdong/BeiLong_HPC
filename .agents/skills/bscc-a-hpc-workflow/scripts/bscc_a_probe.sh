#!/usr/bin/env bash
# Read-only BSCC-A discovery probe. Run from the intended remote project path.
# It does not submit jobs or modify project files.
set -u

USER_NAME="$(id -un 2>/dev/null || printf 'unknown')"
WORKDIR="$(pwd -P 2>/dev/null || pwd)"

printf '=== IDENTITY ===\n'
printf 'hostname='; hostname 2>&1 || true
printf 'hostname_fqdn='; hostname -f 2>&1 || true
printf 'user=%s\n' "$USER_NAME"
printf 'home=%s\n' "${HOME:-unknown}"
printf 'pwd=%s\n' "$WORKDIR"

printf '\n=== SLURM VERSION ===\n'
if command -v srun >/dev/null 2>&1; then
    srun --version 2>&1 || true
else
    echo "srun not found"
fi

printf '\n=== PARTITIONS ===\n'
if command -v sinfo >/dev/null 2>&1; then
    sinfo -o '%P %a %l %D %C' 2>&1 || true
else
    echo "sinfo not found"
fi

printf '\n=== NODE SUMMARY ===\n'
if command -v sinfo >/dev/null 2>&1; then
    sinfo -N -o '%N %P %t %c %m %G' 2>&1 || true
fi

printf '\n=== USER ASSOCIATION ===\n'
if command -v sacctmgr >/dev/null 2>&1; then
    sacctmgr -nP show assoc user="$USER_NAME" format=User,Account,Partition,QOS 2>&1 || true
else
    echo "sacctmgr not found"
fi

printf '\n=== QUEUE ===\n'
if command -v squeue >/dev/null 2>&1; then
    squeue -u "$USER_NAME" 2>&1 || true
else
    echo "squeue not found"
fi

printf '\n=== FILESYSTEM AND QUOTA ===\n'
df -h "$WORKDIR" 2>&1 || true
if command -v findmnt >/dev/null 2>&1; then
    findmnt -T "$WORKDIR" 2>&1 || true
fi
if command -v lfs >/dev/null 2>&1; then
    lfs quota -uh "$USER_NAME" "$WORKDIR" 2>&1 || true
else
    echo "lfs command not found"
fi

printf '\n=== STORAGE-SPECIFIC MODULE INITIALIZATION ===\n'
case "$WORKDIR" in
    /public1|/public1/*) MODULE_INIT=/public1/soft/modules/module.sh ;;
    /public3|/public3/*) MODULE_INIT=/public3/soft/modules/module.sh ;;
    /public4|/public4/*) MODULE_INIT=/public4/soft/modules/module.sh ;;
    *)
        MODULE_INIT=""
        echo "No supplied /public1, /public3, or /public4 prefix matches this working directory."
        echo "Do not guess a module initialization path; ask the site administrator."
        ;;
esac

if [[ -n "$MODULE_INIT" ]]; then
    printf 'module_init=%s\n' "$MODULE_INIT"
    if [[ -r "$MODULE_INIT" ]]; then
        # shellcheck disable=SC1090
        if source "$MODULE_INIT"; then
            if type module >/dev/null 2>&1; then
                echo "module_function=available"
                echo "--- available modules (first 100 lines; full stream is consumed) ---"
                module -t avail 2>&1 | sed -n '1,100p' || true
                echo "--- candidate module show: mpi/oneAPI/2022.1 ---"
                module show mpi/oneAPI/2022.1 2>&1 || true
                echo "--- module list ---"
                module list 2>&1 || true
            else
                echo "module_function=not-available-after-source"
            fi
        else
            echo "module_initialization=failed"
        fi
    else
        echo "module_initialization_file=not-readable"
    fi
fi

printf '\n=== COMMON EXECUTABLES ===\n'
for cmd in sbatch squeue sacct sinfo scontrol module gcc icx icc mpicc mpirun srun python python3; do
    if command -v "$cmd" >/dev/null 2>&1; then
        printf '%-12s %s\n' "$cmd" "$(command -v "$cmd")"
    else
        printf '%-12s %s\n' "$cmd" "not in current PATH"
    fi
done

printf '\nPROBE_COMPLETE\n'
