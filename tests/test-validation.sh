#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
python3 -B tests/validation.py
python3 -B tests/boundaries.py
python3 -B tests/last_resort.py
python3 -B tests/observations.py
python3 -B tests/clean_checks.py
