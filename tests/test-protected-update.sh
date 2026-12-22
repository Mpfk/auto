#!/bin/bash
# Exercise native and exported runtimes with private Git and GitHub fixtures.
set -eu
cd "$(dirname "$0")/.."
for variable in $(git rev-parse --local-env-vars); do
  unset "$variable"
done
export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null GIT_TERMINAL_PROMPT=0
export GIT_ALLOW_PROTOCOL=file PYTHONDONTWRITEBYTECODE=1
runtime=$(mktemp -d)
trap 'rm -rf "$runtime"' EXIT
bin/auto-bundle build "$runtime/bundle"
status=0
python3 -B -u tests/protected_update.py || status=1
AUTO_LIVE_BASE_RUNTIME="$runtime/bundle/bin" python3 -B -u tests/protected_update.py || status=1
exit "$status"
