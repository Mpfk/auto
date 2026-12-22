#!/bin/bash
# Private Git clones and simulated GitHub only.
set -eu
cd "$(dirname "$0")/.."
for variable in $(git rev-parse --local-env-vars); do
  unset "$variable"
done
export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null GIT_TERMINAL_PROMPT=0
export GIT_ALLOW_PROTOCOL=file PYTHONDONTWRITEBYTECODE=1
exec python3 -B -u tests/cleanup_receipt.py "$@"
