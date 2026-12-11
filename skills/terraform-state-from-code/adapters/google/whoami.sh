#!/usr/bin/env bash
# UNTESTED. Print the effective Google provider project, not the gcloud CLI selection.
set -euo pipefail
PLAN=${1:?plan.json is required}
project=$(jq -er '
  [.configuration.provider_config[] | select(.full_name == "registry.terraform.io/hashicorp/google")
   | .expressions.project // empty] |
  if length == 0 then ""
  elif length == 1 and (.[0] | has("constant_value")) and (.[0].constant_value | type == "string" and length > 0)
  then .[0].constant_value
  else error("Google provider project must be a known constant")
  end' "$PLAN")
project=${project:-${GOOGLE_PROJECT:-${GOOGLE_CLOUD_PROJECT:-${GCLOUD_PROJECT:-${CLOUDSDK_CORE_PROJECT:-}}}}}
[ -n "$project" ] || { echo "Google provider project cannot be determined" >&2; exit 1; }
printf '%s\n' "$project"
