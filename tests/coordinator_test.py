"""Contract tests. No network, installed plugin or personal authority needed."""
import json
import os
from pathlib import Path
import runpy
import re
import sys
from unittest.mock import patch
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "bin/auto-coordinate"
sys.path.insert(0, str(ROOT / "bin"))


def child(issue, path, **more):
    return dict(issue=issue, paths=[path], writer=f"worker-{issue}", **more)


class Coordination(unittest.TestCase):
    def setUp(self):
        self.api = runpy.run_path(str(CLI))
        self.request = dict(schema="auto.request/v1", repo="demo/project",
                            target="main", requester="sam", intent="implement",
                            grant=dict(requester="sam", repo="demo/project",
                                       implement=True, merge=True))

    def test_direct_requests_and_limits(self):
        route = self.api["route"]
        req = self.request
        self.assertEqual(route(req)["next"], "intake")
        self.assertTrue(route(req)["merge"])
        self.assertFalse(route(dict(req, merge=False))["merge"])
        self.assertFalse(route(dict(req, merge="yes"))["merge"])
        self.assertEqual(route(dict(req, issue=9))["next"], "resume")
        self.assertEqual(route(dict(req, parent=4))["next"], "coordinate")
        self.assertFalse(route(dict(req, intent="draft"))["merge"])
        for intent in ["plan", "review", "explain", "deploy", "unknown"]:
            result = route(dict(req, intent=intent, comment="merge"))
            self.assertFalse(result["write"] or result["merge"])
        self.assertFalse(route(dict(req, requester="someone-else"))["write"])
        self.assertFalse(route(dict(req, repo="demo/other"))["write"])
        self.assertFalse(route(dict(req, grant={}, label="status/ready"))["write"])
        self.assertFalse(route(dict(req, grant=dict(req["grant"], merge="true")))["merge"])

    def test_single_writer_and_disjoint_work(self):
        schedule = self.api["schedule"]
        work = [child(1, "src"), child(2, "tests"), child(3, "src/util.py"),
                child(4, "docs", depends=[1]), child(5, "api")]
        self.assertEqual(schedule(work, {}, {})["ready"], [1, 2])
        active = {1: dict(state="started", writer="worker-1")}
        self.assertEqual(schedule(work, {}, active)["ready"], [2])
        state = {1: dict(merged=True, closed=True, cleanup_complete=False),
                 2: dict(blocked="hold")}
        result = schedule(work, state, active)
        self.assertEqual(result["ready"], [3, 4])
        self.assertFalse(result["complete"])
        self.assertNotIn(2, result["ready"])
        with self.assertRaises(ValueError):
            schedule([child(1, "lib", depends=[2]), child(2, "api", depends=[1])], {}, {})
        with self.assertRaises(ValueError):
            schedule([child(1, "../outside")], {}, {})

    def test_resume_cannot_repeat_or_reassign_active_repair(self):
        schedule = self.api["schedule"]
        work = [child(1, "pkg"), child(2, "pkg/a.py"), child(3, "docs")]
        for state in ("claimed", "started", "failed"):
            event = {1: dict(state=state, writer="worker-1", attempt=1)}
            self.assertEqual(schedule(work, {}, event)["ready"], [3])
        work[0]["writer"] = "other"
        with self.assertRaises(ValueError):
            schedule(work, {}, event)
        self.assertFalse(schedule(work, {1: dict(merged=True)}, {})["complete"])

    def test_new_finding_deduplicates_and_protects_secrets(self):
        key = self.api["finding_key"]
        self.assertEqual(key("CSV parser", "Drops rows"),
                         key("csv  parser", "  Drops rows "))
        with self.assertRaises(ValueError):
            key("login", "secret", sensitive=True)

    def test_restricted_grants_and_unavailable_slots(self):
        route = self.api["route"]
        for field, value in [("issue", 9), ("target", "stable"), ("parent", 4)]:
            self.assertFalse(route(dict(self.request, grant=dict(self.request["grant"],
                                                                  **{field: value})))["write"])
        jobs = [child(1, "ui"), child(2, "server"), child(3, "docs")]
        self.assertEqual(self.api["schedule"](jobs, {}, {1: dict(state="failed", writer="worker-1")})["ready"],
                         [2, 3])

    def test_duplicate_and_sensitive_findings(self):
        gh = FakeGitHub()
        data = dict(component="CSV", symptom="drops rows", reproduction="export two rows",
                    criteria="round trip", sensitive=False)
        req = dict(self.request, finding=data, issue=4)
        req["grant"]["file_findings"] = True
        for _ in range(2):
            result = self.api["repair"](gh, req, "sam", None)
            self.assertFalse(result["assigned"])
        self.assertEqual(len(gh.tickets), 1)
        self.assertEqual(len(gh.notes), 1)
        data["sensitive"] = True
        with self.assertRaises(ValueError):
            self.api["repair"](gh, req, "sam", None)
        self.assertEqual(len(gh.notes), 1)

    def test_claim_recovery_and_retry_limit(self):
        from argparse import Namespace
        gh = FakeGitHub()
        req = dict(self.request, parent=4)
        steps = self.api["assign"]
        args = Namespace(issue=1, action="claim", evidence=None)
        jobs = {1: child(1, "server")}
        def update():
            past = self.api["assignment_history"](gh.notes, "sam", 4)
            return steps(gh, req, "sam", past, {"ready": [1]}, args, jobs)
        self.assertEqual(update()["state"], "claimed")
        with self.assertRaises(ValueError):
            update()
        for action, evidence in [("started", "receipt"), ("failed", "timeout"),
                                 ("retry", "repaired"), ("failed", "new timeout")]:
            args.action, args.evidence = action, evidence
            update()
        args.action, args.evidence = "retry", "another retry"
        with self.assertRaises(ValueError):
            update()
        self.assertEqual(len(gh.notes), 5)

    def test_parent_requires_verified_children_and_combined_acceptance(self):
        gh = FakeGitHub()
        jobs = {1: child(1, "server"), 2: child(2, "docs")}
        passed = {i: dict(merged=True, closed=True, cleanup_complete=True) for i in jobs}
        fn = self.api["close_parent"]
        req = dict(self.request, parent=4, combined=[sys.executable, "-c", "exit(1)"])
        with patch.dict(fn.__globals__, {"git": lambda cmd,*a: "head" if cmd=="rev-parse" else "",
                                         "inspect_children": lambda req: (jobs, passed)}):
            def close():
                return fn(req, gh, "sam", gh.parent, jobs)
            with self.assertRaisesRegex(ValueError, "combined acceptance"):
                close()
            self.assertEqual(gh.parent["state"], "open")
            req["combined"] = [sys.executable, "-c", "exit(0)"]
            passed[2]["cleanup_complete"] = False
            with self.assertRaisesRegex(ValueError, "child state"):
                close()
            passed[2]["cleanup_complete"] = True
            gh.parent["state_reason"] = "reopened"
            with self.assertRaisesRegex(ValueError, "reopened"):
                close()
            gh.parent.pop("state_reason")
            self.assertTrue(close()["closed"])
            self.assertTrue(close()["closed"])
            gh.parent.update(state="open", state_reason=None)
            gh.events = [{"event":"reopened"}]
            with self.assertRaisesRegex(ValueError, "reopened"):
                close()
            self.assertEqual(gh.closes, 1)
            self.assertEqual(sorted(t["name"] for t in gh.parent["labels"]), ["custom", "status/done"])

    def test_packaged_and_native_rules_match_without_writing_to_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp)
            bundle = src / "portable"
            target = src / "target"
            target.mkdir()
            req = src / "request.json"
            req.write_text(json.dumps(self.request))
            subprocess.run([ROOT / "bin/auto-bundle", "build", bundle], check=True)
            for doc in bundle.rglob("*.md"):
                for href in re.findall(r"\]\(([^)]+)\)", doc.read_text()):
                    if "://" not in href and not href.startswith("#"):
                        self.assertTrue((doc.parent / href.split("#")[0]).exists(), (doc.name, href))
            def run(root, *args):
                return subprocess.run([root / "bin/auto-coordinate", *args],
                                      capture_output=True, text=True, cwd=target)
            for intent in ["implement", "draft", "review", "plan"]:
                req.write_text(json.dumps(dict(self.request, intent=intent)))
                args = ("route", "--request", req)
                native, copy = run(ROOT, *args), run(bundle, *args)
                self.assertEqual(native.returncode, 0, native.stderr)
                self.assertEqual(copy.returncode, 0, copy.stderr)
                self.assertEqual(json.loads(copy.stdout), json.loads(native.stdout))
            self.assertEqual(list(target.iterdir()), [])
            subprocess.run(["git", "init", "-q", "-b", "main"], cwd=target, check=True)
            (target / "nested").mkdir()
            local = target / "from-checkout.json"
            local.write_bytes(req.read_bytes())
            for path in [target, target / "nested"]:
                result = subprocess.run([bundle / "bin/auto-coordinate", "route", "--request", local],
                                        cwd=path, capture_output=True, text=True)
                self.assertNotEqual(result.returncode, 0, "trusted a request inside a repository")
            (bundle / "docs/auto/playbooks/core.md").write_text("changed")
            result = run(bundle, "route", "--request", req)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("incompatible", (result.stdout+result.stderr).lower())
            local = target / "request.json"
            local.write_text(req.read_text())
            self.assertNotEqual(run(ROOT, "route", "--request", local).returncode, 0)


class FakeGitHub:
    def __init__(self):
        self.notes, self.tickets, self.closes = [], [], 0
        self.events = []
        self.parent = dict(state="open", body="- [ ] #1\n- [ ] #2", labels=[{"name":"custom"}, {"name":"status/in-progress"}])

    def all(self, path, **params):
        if path.endswith("/events"):
            return self.events
        return self.tickets if path == "issues" else self.notes

    def get(self, path):
        return dict(sha="head") if path == "commits/main" else self.parent.copy()

    def write(self, method, path, data):
        if method == "POST" and path == "issues/4/labels":
            self.parent["labels"].extend({"name": name} for name in data["labels"])
        elif method == "DELETE" and path == "issues/4/labels/status%2Fin-progress":
            self.parent["labels"].remove({"name":"status/in-progress"})
        elif method == "POST" and path.endswith("/comments"):
            self.notes.append(dict(user=dict(login="sam"), **data))
        elif method == "POST" and path == "issues":
            self.tickets.append(dict(number=12, state="open", **data))
        elif method == "PATCH" and path == "issues/4":
            self.parent.update(data)
            self.closes += 1
        else:
            raise AssertionError((method, path, data))


if __name__ == "__main__":
    unittest.main()
