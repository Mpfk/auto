#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
for name in $(git rev-parse --local-env-vars); do unset "$name"; done
export PYTHONDONTWRITEBYTECODE=1
python3 -B - <<'PY'
import runpy
import sys
import unittest

sys.path.insert(0, "tests")
from coordinator_test import FakeGitHub, CLI

repair = runpy.run_path(str(CLI))["repair"]


class Host(FakeGitHub):
    def __init__(self):
        super().__init__()
        self.issue = dict(number=7, state="open", labels=[])
        self.parent["number"] = 4
        self.writes = []
        self.on_read = lambda path: None

    def get(self, path):
        self.on_read(path)
        return {"issues/4": self.parent, "issues/7": self.issue,
                **{f"issues/{t['number']}": t for t in self.tickets}}[path].copy()

    def all(self, path, **params):
        self.on_read(path)
        return super().all(path, **params)

    def write(self, method, path, data):
        self.writes.append((method, path))
        super().write(method, path, data)
        if path == "issues":
            self.tickets[-1]["labels"] = []


class RepairHolds(unittest.TestCase):
    def setUp(self):
        self.req = dict(repo="demo/project", issue=7, parent=4,
                        grant=dict(file_findings=True),
                        finding=dict(component="CSV", symptom="drops rows",
                                     reproduction="export rows", criteria="round trip",
                                     sensitive=False))

    def existing(self, host):
        ticket = dict(number=12, title="fix(CSV): drops rows", body="Other origin",
                      state="open", labels=[])
        host.tickets.append(ticket)
        return ticket

    def blocked(self, host):
        with self.assertRaisesRegex(ValueError, "held|hold"):
            repair(host, self.req, "sam", None)
        self.assertEqual(host.writes, [], "repair wrote despite explicit hold")

    def test_initial_hold_on_origin_or_parent(self):
        for placement in ("issue", "parent"):
            for existing in (False, True):
                with self.subTest(placement=placement, existing=existing):
                    host = Host()
                    if existing:
                        self.existing(host)
                    getattr(host, placement)["labels"].append({"name": "Do-NoT-MeRgE"})
                    self.blocked(host)

    def test_parent_only_origin(self):
        host = Host()
        self.req.pop("issue")
        host.parent["labels"].append({"name": "hold"})
        self.blocked(host)

    def test_late_hold_before_creation_or_link(self):
        for placement in ("issue", "parent", "target"):
            for existing in (False, True):
                if placement == "target" and not existing:
                    continue
                with self.subTest(placement=placement, existing=existing):
                    host = Host()
                    ticket = self.existing(host) if existing else None
                    target = ticket if placement == "target" else getattr(host, placement)
                    trigger = "issues/12/comments" if existing else "issues"
                    def hold(path):
                        if path == trigger:
                            target["labels"].append({"name": "hold"})
                    host.on_read = hold
                    self.blocked(host)

    def test_held_existing_target(self):
        host = Host()
        self.existing(host)["labels"].append({"name": "DO-NOT-MERGE"})
        self.blocked(host)

    def test_released_and_closed_origin(self):
        host = Host()
        host.issue.update(state="closed", state_reason="completed")
        host.parent.update(state="closed", state_reason="completed")
        host.issue["labels"].append({"name": "hold"})
        self.blocked(host)
        host.issue["labels"].clear()
        self.assertEqual(repair(host, self.req, "sam", None)["ticket"], "demo/project#12")
        self.assertEqual(host.writes, [("POST", "issues"), ("POST", "issues/7/comments")])
        repair(host, self.req, "sam", None)
        self.assertEqual(len(host.writes), 2)


unittest.main()
PY
