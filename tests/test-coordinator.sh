#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ ! -x bin/auto-coordinate || ! -x bin/auto-bundle ]]; then
  echo "FAIL: no shared request routing or portable runtime"
  exit 1
fi
if [[ ! -x bin/auto-codex-review ]]; then
  echo "FAIL: independent review adapter missing"
  exit 1
fi
# Verify the actual command in the runtime under test without writing bytecode.
export PYTHONDONTWRITEBYTECODE=1
python3 tests/coordinator_test.py
