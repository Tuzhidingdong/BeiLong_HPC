#!/usr/bin/env bash
# Read-only collector for independent software child jobs.
set -eo pipefail
WCL=/public1/home/sc50837/wcl
BASE="$WCL/.hpc/software-batch-v2"
TABLE="$BASE/submission.tsv"
[ -f "$TABLE" ] || { echo "submission.tsv not found"; exit 10; }
[ "$(realpath "$BASE")" = "$BASE" ] || { echo "Non-canonical test path"; exit 11; }

printf '%-18s %-12s %-14s %-8s %s\n' "TEST" "JOB_ID" "SLURM_STATE" "EXIT" "APP_MARKER"
while IFS="$(printf '\t')" read -r test_name job_id submit_state submit_output; do
    [ "$test_name" = "test" ] && continue
    [ -n "$test_name" ] || continue
    if [ "$job_id" = "-" ] || [ "$job_id" = "UNKNOWN" ]; then
        printf '%-18s %-12s %-14s %-8s %s\n' "$test_name" "$job_id" "$submit_state" "-" "-"
        continue
    fi

    ACCOUNT=$(sacct -X -n -P -j "$job_id" --format=State,ExitCode 2>/dev/null | head -n 1 || true)
    STATE=$(printf '%s' "$ACCOUNT" | cut -d'|' -f1 | xargs)
    EXIT_CODE=$(printf '%s' "$ACCOUNT" | cut -d'|' -f2 | xargs)
    MARKER_FILE="$BASE/$test_name/slurm-$job_id.out"
    MARKER=$(grep -Eo 'SMOKE_RESULT=(PASS|SKIP|FAIL)' "$MARKER_FILE" 2>/dev/null | tail -n 1 || true)
    [ -n "$STATE" ] || STATE=PENDING
    [ -n "$EXIT_CODE" ] || EXIT_CODE=-
    [ -n "$MARKER" ] || MARKER=PENDING_OR_NO_MARKER
    printf '%-18s %-12s %-14s %-8s %s\n' "$test_name" "$job_id" "$STATE" "$EXIT_CODE" "$MARKER"
done < "$TABLE"
