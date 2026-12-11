#!/usr/bin/env bash
# Capture live data for aws_route53_zone. READ-ONLY AWS calls.
#   aws_route53_zone.capture.sh <plan.json> <work-dir>      (run from the repo root)
# Writes, for each zone name the plan declares:
#   r53-zone-<name>.json    get-hosted-zone
#   r53-tags-<name>.json    list-tags-for-resource
#   r53-rrsets-<name>.json  list-resource-record-sets   (also used by aws_route53_record)
set -euo pipefail
PLAN=${1:?plan.json}; WORK=${2:?work-dir}
export AWS_DEFAULT_REGION=${AWS_DEFAULT_REGION:-us-east-1}   # Route 53 is global; the API lives here

jq -r '.resource_changes[] | select(.type=="aws_route53_zone" and .mode=="managed") | .change.after.name' "$PLAN" | sort -u |
while IFS= read -r name; do
  [ -n "$name" ] || continue
  echo "   route53 zone $name"
  matches=$(aws route53 list-hosted-zones-by-name --dns-name "$name" --output json |
    jq -r --arg name "${name%.}." '.HostedZones[] | select(.Name == $name) | .Id')
  count=$(printf '%s\n' "$matches" | grep -c . || true)
  [ "$count" = 1 ] || { echo "expected one hosted zone named $name, found $count" >&2; exit 1; }
  zid=$matches
  zid=${zid#/hostedzone/}
  aws route53 get-hosted-zone --id "$zid" --output json > "$WORK/r53-zone-$name.json"
  aws route53 list-tags-for-resource --resource-type hostedzone --resource-id "$zid" --output json > "$WORK/r53-tags-$name.json"
  aws route53 list-resource-record-sets --hosted-zone-id "$zid" --output json > "$WORK/r53-rrsets-$name.json"
done
