#!/usr/bin/env bash
# This early test is never accepted as preflight evidence.
set -eu
source "$(dirname "$0")/../lib/detect.sh"
detect_test_cmd
echo "Running configured tests before push..."
bash -eo pipefail -c "$TEST_CMD"
