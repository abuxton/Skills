#!/usr/bin/env bash
# Capture everything gen_state.py needs. Provider-agnostic; all provider knowledge is in adapters/.
#
#   skills/terraform-state-from-code/capture.sh <module-dir> <work-dir>
#
# Run from the repository root. <work-dir> must be under ./tmp.
# Produces in <work-dir>:
#   schema.json          terraform providers schema -json
#   plan.json            plan of the code against an EMPTY state, as JSON
#   whoami-<provider>.txt  adapters/<provider>/whoami.sh output (account / subscription / project)
#   <per-type data>      written by adapters/<provider>/<resource_type>.capture.sh
#
# Never runs apply, destroy, import, or touches an existing terraform.tfstate.
set -euo pipefail

MODULE=${1:?usage: capture.sh <module-dir> <work-dir>}
WORK=${2:?usage: capture.sh <module-dir> <work-dir>}

ROOT=$PWD
SKILL=$(cd "$(dirname "$0")" && pwd)
[ -d "$MODULE" ] || { echo "no such module dir: $MODULE" >&2; exit 1; }
mkdir -p "$WORK"
WORK=$(cd "$WORK" && pwd)
case "$WORK" in
  "$ROOT"/tmp/*) ;;
  *) echo "work dir must be under $ROOT/tmp (got $WORK)" >&2; exit 1 ;;
esac

# Credentials for any provider (AWS_*, ARM_*, GOOGLE_*, ...) come from .env. Never printed.
if [ -f "$ROOT/.env" ]; then
  set -a; . "$ROOT/.env"; set +a
fi

command -v jq >/dev/null || { echo "jq is required" >&2; exit 1; }
if compgen -A variable TF_CLI_ARGS | grep -q .; then
  echo "TF_CLI_ARGS variables are unsupported; they may override state isolation" >&2; exit 1
fi
export TF_WORKSPACE=default
TF_DATA_DIR=$(mktemp -d "$WORK/terraform-data.XXXXXXXX")
export TF_DATA_DIR
trap 'rm -rf "$TF_DATA_DIR"' EXIT

echo "== terraform init + provider schema"
terraform -chdir="$MODULE" init -backend=false -input=false -no-color > "$WORK/init.txt"
terraform -chdir="$MODULE" providers schema -json > "$WORK/schema.json"

echo "== plan against an empty state (-refresh=false, no state read or written)"
rm -f "$WORK/empty.tfstate" "$WORK/empty.tfplan"
terraform -chdir="$MODULE" plan -input=false -no-color -lock=false -refresh=false \
  -state="$WORK/empty.tfstate" -out="$WORK/empty.tfplan" > "$WORK/empty-plan.txt"
terraform -chdir="$MODULE" show -json "$WORK/empty.tfplan" > "$WORK/plan.json"
python3 "$SKILL/check_plan.py" "$WORK/plan.json"
[ ! -e "$MODULE/terraform.tfstate" ] || echo "note: $MODULE/terraform.tfstate already exists; gen_state.py will refuse to overwrite it"

# provider<TAB>type for every managed resource the code declares (provider = last path part of the source)
pairs=$(jq -r '.resource_changes[] | select(.mode=="managed") | [(.provider_name | split("/") | last), .type] | @tsv' "$WORK/plan.json" | sort -u)
[ -n "$pairs" ] || { echo "the plan declares no managed resources" >&2; exit 1; }

echo "== identity of the credentials"
for p in $(printf '%s\n' "$pairs" | cut -f1 | sort -u); do
  if [ -x "$SKILL/adapters/$p/whoami.sh" ] || [ -f "$SKILL/adapters/$p/whoami.sh" ]; then
    bash "$SKILL/adapters/$p/whoami.sh" "$WORK/plan.json" > "$WORK/whoami-$p.txt"
    [ -s "$WORK/whoami-$p.txt" ] || { echo "adapters/$p/whoami.sh printed nothing" >&2; exit 1; }
    echo "   $p: identity captured"
  else
    echo "   WARNING: no adapters/$p/whoami.sh; add one (see adapters/_template.capture.sh and SKILL.md)" >&2
  fi
done

echo "== live data per resource type"
printf '%s\n' "$pairs" | while IFS=$'\t' read -r p t; do
  if [ -f "$SKILL/adapters/$p/$t.capture.sh" ]; then
    echo "   $p/$t"
    bash "$SKILL/adapters/$p/$t.capture.sh" "$WORK/plan.json" "$WORK"
  elif [ -f "$SKILL/adapters/$p/$t.py" ]; then
    echo "   $p/$t: adapter has no capture script (assumed to reuse another type's data)"
  else
    echo "   NOTE: no adapter for $p/$t; gen_state.py will write a skeleton to start one" >&2
  fi
done

echo "captured into $WORK"
