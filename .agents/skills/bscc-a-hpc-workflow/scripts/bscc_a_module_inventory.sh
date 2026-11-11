#!/usr/bin/env bash
# Read-only inventory for one requested module family/pattern. No job submission.
set -euo pipefail
if [[ $# -ne 1 || -z "$1" ]]; then
    echo "Usage: $0 MODULE_PATTERN" >&2
    echo "Example: $0 '*cp2k*'" >&2
    exit 2
fi
WORKDIR="$(pwd -P)"
case "$WORKDIR" in
    /public1|/public1/*) MODULE_INIT=/public1/soft/modules/module.sh ;;
    *) echo "ERROR: no verified module-init mapping for $WORKDIR" >&2; exit 2 ;;
esac
[[ -r "$MODULE_INIT" ]] || { echo "ERROR: cannot read $MODULE_INIT" >&2; exit 2; }
# shellcheck disable=SC1090
source "$MODULE_INIT"
type module >/dev/null 2>&1 || { echo "ERROR: module command unavailable" >&2; exit 2; }
echo "working_directory=$WORKDIR"
echo "module_init=$MODULE_INIT"
echo "pattern=$1"
module avail "$1" 2>&1
echo "MODULE_INVENTORY_COMPLETE"
