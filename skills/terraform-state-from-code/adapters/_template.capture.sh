#!/usr/bin/env bash
# TEMPLATE capture script. Copy to adapters/<provider>/<resource_type>.capture.sh and fill in.
#   <resource_type>.capture.sh <plan.json> <work-dir>      (run from the repo root, by capture.sh)
#
# READ-ONLY provider CLI calls only (get/list/show/describe). Never create, update, delete or import.
# Find the resources from the plan, not from another state:
#   jq -r '.resource_changes[] | select(.type=="<resource_type>" and .mode=="managed") | .change.after.name' "$PLAN"
# Write each result to <work-dir>/<prefix>-<name>.json, where gen_state.py's ctx.file("<prefix>", "<name>")
# will find it. Use a prefix that is unique to the type so adapters cannot collide.
# Credentials are already in the environment (capture.sh sources ./.env). Never echo them.
set -euo pipefail
PLAN=${1:?plan.json}; WORK=${2:?work-dir}

# jq -r '...' "$PLAN" | sort -u | while IFS= read -r name; do
#   <cli> ... --output json > "$WORK/<prefix>-$name.json"
# done
