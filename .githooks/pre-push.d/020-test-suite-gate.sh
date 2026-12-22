#!/usr/bin/env bash
# This early test is never accepted as preflight evidence.
set -eu
source "$(dirname "$0")/../lib/detect.sh"
# Git exports the pushing worktree's directory and index. Let nested test repos
# resolve their own metadata instead of writing to the caller's shared config.
unset $(git rev-parse --local-env-vars)
root="$(git rev-parse --show-toplevel)"
detect_test_cmd
cd "$root"
echo "Running configured tests before push..."
bash -eo pipefail -c "$TEST_CMD"
