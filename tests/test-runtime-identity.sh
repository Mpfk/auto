#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")/.."
python3 -B tests/runtime.py Updates.test_identity_conflicts Updates.test_ineligible_builds Updates.test_default_policy
