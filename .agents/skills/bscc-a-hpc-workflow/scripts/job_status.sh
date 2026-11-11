#!/usr/bin/env bash
# Query a user's queue or one job's live and accounting records.
set -u
usage() { printf 'Usage: %s [JOB_ID]\n' "$0" >&2; exit 2; }
[[ $# -le 1 ]] || usage
if ! command -v squeue >/dev/null 2>&1; then echo "ERROR: squeue is unavailable" >&2; exit 127; fi
if [[ $# -eq 0 ]]; then
    USER_NAME="$(id -un)"
    echo "=== QUEUE: $USER_NAME ==="
    squeue -u "$USER_NAME"
    exit $?
fi
JOB_ID="$1"
[[ "$JOB_ID" =~ ^[0-9]+(_[0-9]+)?$ ]] || usage
echo "=== LIVE QUEUE RECORD ==="
squeue -j "$JOB_ID" 2>&1 || true
echo
echo "=== ALLOCATION ACCOUNTING ==="
if command -v sacct >/dev/null 2>&1; then
    sacct -X -j "$JOB_ID" --format=JobIDRaw,JobName,Partition,State,Elapsed,AllocCPUS,ReqMem,ExitCode 2>&1 || true
else
    echo "sacct is unavailable"
fi
echo
echo "=== DETAILED JOB RECORD ==="
if command -v scontrol >/dev/null 2>&1; then scontrol show job "$JOB_ID" 2>&1 || true; fi
