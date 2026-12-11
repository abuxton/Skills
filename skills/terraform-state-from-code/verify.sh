#!/usr/bin/env bash
# Prove a hand-written terraform.tfstate has no drift. Read-only: never applies or destroys.
#
#   skills/terraform-state-from-code/verify.sh <module-dir> <work-dir>
#
# Pass criteria (all must hold, exit 0 only then):
#   1. terraform plan                 -detailed-exitcode == 0   (twice)
#   2. terraform plan -refresh-only   -detailed-exitcode == 0   (twice)
#   3. 0 delete/replace actions in the plan JSON
#   4. state serial is 1 and lineage is a fresh UUID (differs from other states in the repo)
#   5. the credentials identity (adapters/<provider>/whoami.sh) matches the one captured by capture.sh
# A plain `plan` passing is NOT enough: refresh-only catches null-vs-"" and ordering mismatches.
set -uo pipefail

MODULE=${1:?usage: verify.sh <module-dir> <work-dir>}
WORK=${2:?usage: verify.sh <module-dir> <work-dir>}
ROOT=$PWD
SKILL=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$WORK"
WORK=$(cd "$WORK" && pwd)
case "$WORK" in
  "$ROOT"/tmp/*) ;;
  *) echo "work dir must be under $ROOT/tmp (got $WORK)" >&2; exit 1 ;;
esac

if [ -f "$ROOT/.env" ]; then
  set -a; . "$ROOT/.env"; set +a
fi

STATE="$(cd "$MODULE" && pwd)/terraform.tfstate"
[ -f "$STATE" ] || { echo "FAIL: no $STATE" >&2; exit 1; }
if compgen -A variable TF_CLI_ARGS | grep -q .; then
  echo "FAIL: TF_CLI_ARGS variables may override state isolation" >&2; exit 1
fi
export TF_WORKSPACE=default
TF_DATA_DIR=$(mktemp -d "$WORK/terraform-data.XXXXXXXX") || exit 1
export TF_DATA_DIR
trap 'rm -rf "$TF_DATA_DIR"' EXIT

fail=0
ok()  { echo "PASS  $*"; }
bad() { echo "FAIL  $*"; fail=1; }

tf() { terraform -chdir="$MODULE" "$@"; }

tf init -backend=false -input=false -no-color >/dev/null 2>&1 || { echo "FAIL: terraform init" >&2; exit 1; }
tf validate -no-color >/dev/null 2>&1 && ok "terraform validate" || bad "terraform validate"

# 1 and 2: plan and refresh-only, twice each (stability)
for i in 1 2; do
  tf plan -input=false -no-color -lock=false -state="$STATE" -detailed-exitcode -out="$WORK/verify-plan.tfplan" > "$WORK/verify-plan-$i.txt" 2>&1
  rc=$?
  [ $rc -eq 0 ] && ok "plan run $i exit 0" || bad "plan run $i exit $rc (see $WORK/verify-plan-$i.txt)"

  tf plan -refresh-only -input=false -no-color -lock=false -state="$STATE" -detailed-exitcode -out="$WORK/verify-refresh.tfplan" > "$WORK/verify-refresh-$i.txt" 2>&1
  rc=$?
  if [ $rc -eq 0 ]; then
    ok "plan -refresh-only run $i exit 0"
  else
    bad "plan -refresh-only run $i exit $rc (see $WORK/verify-refresh-$i.txt)"
    if [ $rc -eq 2 ]; then
      tf show -json "$WORK/verify-refresh.tfplan" > "$WORK/verify-refresh-plan.json" 2>/dev/null
      echo "      differing attributes from resource_drift:"
      jq -r '.resource_drift[]? | . as $d | ($d.change.before // {}) as $b | ($d.change.after // {}) as $a
             | ([$b,$a] | add | keys[]) as $k | select(($b[$k]) != ($a[$k]))
             | "      \($d.address) .\($k)"' \
          "$WORK/verify-refresh-plan.json" 2>/dev/null | sort -u | head -40
      echo "      (null vs \"\", false vs null, and unsorted lists are the usual causes)"
    fi
  fi
done

# 3: no delete or replace actions
tf show -json "$WORK/verify-plan.tfplan" > "$WORK/verify-plan.json" 2>/dev/null
python3 "$SKILL/check_plan.py" "$WORK/verify-plan.json" || bad "unsupported plan configuration"
dels=$(jq '[.resource_changes[]? | select(.change.actions | index("delete"))] | length' "$WORK/verify-plan.json" 2>/dev/null || echo "?")
[ "$dels" = "0" ] && ok "0 delete/replace actions in plan" || bad "delete/replace actions in plan: $dels"

# 4: serial and lineage
serial=$(jq -r .serial "$STATE"); lineage=$(jq -r .lineage "$STATE")
[ "$serial" = "1" ] && ok "serial is 1" || bad "serial is $serial (terraform has rewritten the state, or it was not freshly generated)"
dup=$(find "$ROOT" -name '*.tfstate' -not -path "$STATE" -not -path '*/.terraform/*' -not -path "$ROOT/tmp/*" -print0 2>/dev/null \
      | xargs -0 -I{} jq -r '.lineage // empty' {} 2>/dev/null | grep -cx "$lineage" || true)
[ "$dup" = "0" ] && ok "lineage $lineage is unique in the repo" || bad "lineage $lineage also appears in another state file"

# 5: credentials identity, per provider captured by capture.sh
shopt -s nullglob
whoamis=("$WORK"/whoami-*.txt)
[ ${#whoamis[@]} -gt 0 ] || bad "no whoami-<provider>.txt in $WORK (run capture.sh)"
for f in "${whoamis[@]}"; do
  p=$(basename "$f" .txt); p=${p#whoami-}
  want=$(cat "$f")
  now=$(bash "$SKILL/adapters/$p/whoami.sh" "$WORK/verify-plan.json" 2>/dev/null || echo "")
  [ -n "$now" ] && [ "$now" = "$want" ] && ok "$p identity matches ($now)" || bad "$p identity mismatch: current '$now' vs captured '$want'"
done

if [ $fail -eq 0 ]; then
  echo "RESULT: NO DRIFT"
  exit 0
fi
echo "RESULT: FAILED"
exit 1
