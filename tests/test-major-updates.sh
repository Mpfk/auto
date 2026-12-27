#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
python3 -B tests/update_issue.py UpgradeIssue.test_major_advisories UpgradeIssue.test_never_activate_major
