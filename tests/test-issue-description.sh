#!/usr/bin/env bash
# Run against both the checkout and the exact portable distribution.
set -eu
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
bin/auto-bundle build "$tmp/runtime"
python3 -B tests/issue_description.py
AUTO_ISSUE_RUNTIME="$tmp/runtime/bin" python3 -B tests/issue_description.py
