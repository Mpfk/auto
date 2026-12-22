#!/usr/bin/env bash
# Use only the exported template and fresh local repositories.
set -euo pipefail
cd "$(dirname "$0")/.."
unset $(git rev-parse --local-env-vars)
export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null GIT_ALLOW_PROTOCOL=file
exec python3 -B tests/bootstrap.py
