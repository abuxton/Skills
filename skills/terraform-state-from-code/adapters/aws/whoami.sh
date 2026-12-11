#!/usr/bin/env bash
# Prints the identity the AWS credentials resolve to (the account id). One line, nothing else.
# capture.sh stores it as whoami-aws.txt; verify.sh runs this again and compares.
set -euo pipefail
export AWS_DEFAULT_REGION=${AWS_DEFAULT_REGION:-us-east-1}
aws sts get-caller-identity --query Account --output text
