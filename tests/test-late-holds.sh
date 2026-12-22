#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
for name in $(git rev-parse --local-env-vars); do unset "$name"; done
export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null GIT_TERMINAL_PROMPT=0
export GIT_ALLOW_PROTOCOL=file PYTHONDONTWRITEBYTECODE=1
exec python3 -B -u tests/late_holds.py
