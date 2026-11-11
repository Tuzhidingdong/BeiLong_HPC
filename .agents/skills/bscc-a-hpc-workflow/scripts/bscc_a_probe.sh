#!/usr/bin/env bash
# Compact, read-only BSCC-A discovery probe. Run from the intended remote project path.
# No job submission, file writes, module catalogue dump, or project scan.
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
if command -v srun >/dev/null 2>&1; then srun --version 2>&1 || true; else echo 'srun not found'; fi
if command -v sinfo >/dev/null 2>&1; then
    sinfo -o '%P %a %l %D %C' 2>&1 || true
else
    echo 'sinfo not found'
fi
if command -v sacctmgr >/dev/null 2>&1; then
    sacctmgr -nP show assoc user="$USER_NAME" format=User,Account,Partition,QOS 2>&1 || true
else
    echo 'sacctmgr not found'
fi
if command -v squeue >/dev/null 2>&1; then squeue -u "$USER_NAME" 2>&1 || true; fi

printf '\n=== TARGET FILESYSTEM ===\n'
df -h "$WORKDIR" 2>&1 || true
if command -v lfs >/dev/null 2>&1; then
    lfs quota -uh "$USER_NAME" "$WORKDIR" 2>&1 || true
else
    echo 'lfs command not found'
fi

printf '\n=== MODULE INITIALIZATION ===\n'
case "$WORKDIR" in
    /public1|/public1/*) MODULE_INIT=/public1/soft/modules/module.sh ;;
    /public3|/public3/*) MODULE_INIT=/public3/soft/modules/module.sh ;;
    /public4|/public4/*) MODULE_INIT=/public4/soft/modules/module.sh ;;
    *)
        MODULE_INIT=''
        echo 'No supplied /public1, /public3, or /public4 prefix matches this working directory.'
        ;;
esac
if [[ -n "$MODULE_INIT" ]]; then
    printf 'module_init=%s\n' "$MODULE_INIT"
    if [[ -r "$MODULE_INIT" ]]; then
        # shellcheck disable=SC1090
        if source "$MODULE_INIT"; then
            type module 2>&1 || true
        else
            echo 'module initialization failed'
        fi
    else
        echo 'module initialization file is not readable'
    fi
fi

printf '\nPROBE_COMPLETE\n'
