#!/usr/bin/env bash
# UNTESTED. Prints the Google Cloud project the credentials resolve to. One line, nothing else.
# google resource IDs embed the project, so adapters should use ctx.whoami() for it.
# If the code sets the project on the provider or resource, prefer that value in the adapter.
set -euo pipefail
gcloud config get-value project 2>/dev/null
