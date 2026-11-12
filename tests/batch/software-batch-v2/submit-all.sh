#!/usr/bin/env bash
# Login-node dispatcher only: submits child jobs; no calculation runs here.
# Mirrors the user's proven sibling-directory -> sbatch sub.sh pattern.

set -eo pipefail
WCL=/public1/home/sc50837/wcl
BASE="$WCL/.hpc/software-batch-v2"

[ -d "$WCL" ] || { echo "ERROR: wcl workspace is missing"; exit 10; }
[ ! -L "$WCL/.hpc" ] || { echo "ERROR: .hpc must not be a symlink"; exit 11; }
[ -d "$BASE" ] || { echo "ERROR: software-batch-v2 directory is missing"; exit 12; }
[ ! -L "$BASE" ] || { echo "ERROR: test bundle must not be a symlink"; exit 13; }
[ "$(realpath "$BASE")" = "$BASE" ] || { echo "ERROR: non-canonical bundle path"; exit 14; }

cd "$BASE"
LOCK="$BASE/.submission.lock"
TABLE="$BASE/submission.tsv"

if [ -e "$LOCK" ] || [ -e "$TABLE" ]; then
    echo "ERROR: this bundle was already submitted or submission was interrupted."
    echo "Inspect lock and submission.tsv; do not run this dispatcher again."
    [ ! -f "$LOCK/state" ] || cat "$LOCK/state"
    [ ! -f "$TABLE" ] || cat "$TABLE"
    exit 20
fi

mkdir "$LOCK"
printf 'state=SUBMITTING\n' > "$LOCK/state"
printf 'test\tjob_id\tstate\tsbatch_output\n' > "$TABLE"

SUBMITTED=0
FAILED=0

for DIR in "$BASE"/*/; do
    [ -f "$DIR/sub.sh" ] || continue
    NAME=$(basename "$DIR")
    echo
    echo "========== SUBMIT $NAME =========="

    if OUTPUT=$(cd "$DIR" && sbatch sub.sh 2>&1); then
        JOB_ID=$(printf '%s\n' "$OUTPUT" | sed -nE 's/^Submitted batch job ([0-9]+)$/\1/p')
        if [ -n "$JOB_ID" ]; then
            printf '%s\t%s\tSUBMITTED\t%s\n' "$NAME" "$JOB_ID" "$OUTPUT" >> "$TABLE"
            echo "JOB_ID=$JOB_ID"
            SUBMITTED=$((SUBMITTED + 1))
        else
            printf '%s\tUNKNOWN\tAMBIGUOUS\t%s\n' "$NAME" "$OUTPUT" >> "$TABLE"
            printf 'state=AMBIGUOUS test=%s\n' "$NAME" > "$LOCK/state"
            echo "ERROR: unparsed sbatch response; stopping to avoid duplicate submission."
            exit 21
        fi
    else
        printf '%s\t-\tSBATCH_FAILED\t%s\n' "$NAME" "$OUTPUT" >> "$TABLE"
        echo "$OUTPUT"
        FAILED=$((FAILED + 1))
    fi
done

if [ "$SUBMITTED" -eq 0 ]; then
    printf 'state=FAILED submitted=0 failed=%s\n' "$FAILED" > "$LOCK/state"
    echo "ERROR: no child job was submitted."
    exit 22
fi

if [ "$FAILED" -eq 0 ]; then
    printf 'state=SUBMITTED submitted=%s failed=0\n' "$SUBMITTED" > "$LOCK/state"
else
    printf 'state=PARTIAL submitted=%s failed=%s\n' "$SUBMITTED" "$FAILED" > "$LOCK/state"
fi

echo
echo "========== SUBMISSION SUMMARY =========="
cat "$TABLE"
echo "SUBMITTED=$SUBMITTED"
echo "SUBMIT_FAILED=$FAILED"
echo "LOCK_STATE=$(cat "$LOCK/state")"
[ "$FAILED" -eq 0 ]
