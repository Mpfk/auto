#!/bin/bash
# Use a private bare origin and fixture GitHub. Never reach a live service.
set -eu
cd "$(dirname "$0")/.."
if [ ! -x bin/auto-work ]; then
  echo "FAIL: read-only routing unavailable"
  exit 1
fi
unset GIT_DIR GIT_COMMON_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_OBJECT_DIRECTORY GIT_ALTERNATE_OBJECT_DIRECTORIES
export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null GIT_TERMINAL_PROMPT=0
export GIT_ALLOW_PROTOCOL=file PYTHONDONTWRITEBYTECODE=1
exec python3 -B -u tests/lifecycle.py "$@"
