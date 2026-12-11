#!/usr/bin/env bash
# UNTESTED. Prints the Azure subscription id the credentials resolve to. One line, nothing else.
# azurerm resource IDs embed the subscription id, so adapters should use ctx.whoami() for it.
set -euo pipefail
if [ -n "${ARM_SUBSCRIPTION_ID:-}" ]; then
  printf '%s\n' "$ARM_SUBSCRIPTION_ID"
else
  az account show --query id --output tsv
fi
