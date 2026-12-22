#!/usr/bin/env bash
# Static check-context contract for Auto and its remote caller.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
python3 -B tests/protected_checks.py
