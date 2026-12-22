#!/usr/bin/env bash
# Keep hooks and hosted callers on the verifier's read-only detection rules.
detect_test_cmd() {
  local program
  program="$(dirname "${BASH_SOURCE[0]}")/../../bin/auto_validation/__main__.py"
  TEST_CMD="$(python3 -IB "$program" detect)" || return 1
  export TEST_CMD
}
