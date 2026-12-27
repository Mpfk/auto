#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if ! bin/auto-coordinate --help | grep -q runtime; then
  echo 'FAIL: new issue tasks cannot select and pin a verified runtime'
  exit 1
fi
python3 -B tests/runtime.py
