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
from unittest.mock import patch
entry = runpy.run_path("bin/auto-codex-review")["review"]
evt = dict(record(), node_id="node")
with patch.dict(entry.__globals__, {}) as _:
    with patch.object(entry.__globals__["GitHub"], "get", return_value={"state":"open","head":{"sha":rev}}), \
         patch.object(entry.__globals__["GitHub"], "all", return_value=[evt]), \
         patch.object(entry.__globals__["GitHub"], "graph") as graph:
        identity = {"login":"chatgpt-codex-connector","__typename":"Bot"}
        graph.return_value = {"node":{"author":identity,"editor":{"login":"other","__typename":"User"},
                             "lastEditedAt":"2026-01-01T00:00:00Z","url":url,"body":evt["body"]}}
        request = {"schema":"auto.review/v1","repo":"example/repo","pr":12,"head":rev}
        try:
            entry(request)
        except ValueError:
            pass
        else:
            raise SystemExit("FAIL: review edited by a different user accepted")
        graph.return_value["node"]["editor"] = identity
        assert entry(request)["source"] == url
print("PASS: independent native review source, exact head, single complete verdict")
PY
