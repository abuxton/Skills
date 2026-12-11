#!/usr/bin/env bash
# UNTESTED. Prints the Azure subscription id the credentials resolve to. One line, nothing else.
# azurerm resource IDs embed the subscription id, so adapters should use ctx.whoami() for it.
set -euo pipefail
az account show --query id --output tsv
