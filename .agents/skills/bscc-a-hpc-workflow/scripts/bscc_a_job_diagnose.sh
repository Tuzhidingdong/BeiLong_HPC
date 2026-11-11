#!/usr/bin/env bash
# Read-only BSCC-A Slurm/application triage. Never retries, cancels, or deletes.
set -u
usage() {
    echo "Usage: $0 JOB_ID [explicit-log-file ...]" >&2
    echo "Only the named job and named logs are inspected; no directory scan is performed." >&2
    exit 2
}
[[ $# -ge 1 ]] || usage
JOB_ID="$1"; shift
[[ "$JOB_ID" =~ ^[0-9]+(_[0-9]+)?$ ]] || usage
command -v sacct >/dev/null 2>&1 || { echo "ERROR: sacct is unavailable" >&2; exit 127; }
SCAN_FILE="$(mktemp)"
trap 'rm -f "$SCAN_FILE"' EXIT
echo "=== Allocation state/request ==="
sacct -X -n -P -j "$JOB_ID" --format=JobIDRaw,JobName,Partition,State,Elapsed,AllocCPUS,ReqMem,ExitCode 2>&1 || true
echo
echo "=== Step-level utilization (MaxRSS is per task) ==="
sacct -n -P -j "$JOB_ID" --format=JobIDRaw,State,Elapsed,AllocCPUS,NTasks,MaxRSS,MaxRSSNode,MaxRSSTask,ExitCode,NodeList 2>&1 || true
if command -v scontrol >/dev/null 2>&1; then
    echo
    echo "=== Live job detail (may be empty after completion) ==="
    scontrol show job "$JOB_ID" 2>&1 || true
fi
for log in "$@"; do
    echo
    echo "=== Bounded log scan: $log ==="
    if [[ ! -f "$log" || ! -r "$log" ]]; then echo "MISSING_OR_UNREADABLE"; continue; fi
    printf 'size_bytes=%s\n' "$(wc -c < "$log" | tr -d ' ')"
    { head -n 500 "$log"; tail -n 2500 "$log"; } > "$SCAN_FILE"
    echo "scanned_lines=first_500_plus_last_2500"
    matches="$(grep -Ein -m 20 'out of memory|oom-kill|killed process|time limit|DUE TO TIME LIMIT|MPI_ABORT|PMIX ERROR|ORTE_ERROR|UCX.*ERROR|segmentation fault|segfault|floating point exception|forrtl:|cannot open|no such file|not found|permission denied|SCF run NOT converged|failed to converge|error termination|abnormally terminated|normal termination|PROGRAM ENDED AT|ORCA TERMINATED NORMALLY|Finished mdrun|JOB DONE\.|Loop time of' "$SCAN_FILE" 2>/dev/null || true)"
    if [[ -n "$matches" ]]; then printf '%s\n' "$matches"; else echo "No known error/completion marker found."; fi
done
echo
echo "TRIAGE_COMPLETE"
echo "Evidence only. Scientific validity and resubmission decisions remain separate."
