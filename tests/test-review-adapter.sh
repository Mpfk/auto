#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")/.."
if [[ ! -x bin/auto-codex-review ]]; then
  echo 'FAIL: cannot verify a native review without a custom adapter'
  exit 1
fi
python3 -IB - <<'PY'
from pathlib import Path
import json
import runpy
import sys
sys.path.insert(0, str(Path('bin').resolve()))
verify = runpy.run_path("bin/auto-codex-review")["verified_source"]
rev = "f" * 40
bot = {"id": 199175422, "login": "chatgpt-codex-connector[bot]", "type": "Bot"}
url = "https://github.com/example/repo/pull/12#issuecomment-8"
def record(author=bot, **fields):
    state = dict(commit_sha=rev, status="completed", has_any_findings=False,
                 has_unresolved_findings=False)
    state.update(fields)
    data = json.dumps({"code_review": state})
    return {"user": author, "html_url":url, "body": "<!-- codex-pull-request-review-summary -->\n"
            f"<!-- codex-review-state:v1 {data} -->\n"}
source = verify([record()], rev)
assert source == url, source
for events in ([], [record(dict(bot, id=123))], [record(commit_sha="a"*40)],
               [record(status="running")], [record(status="error")],
               [record(has_unresolved_findings=True)], [record(has_any_findings=True)],
               [record(), record()], [dict(record(), body="PASS")]):
    try:
        verify(events, rev)
    except ValueError:
        continue
    raise SystemExit("FAIL: unauthenticated, stale or adverse native result accepted")
print("PASS: independent native review source, exact head, single complete verdict")
PY
