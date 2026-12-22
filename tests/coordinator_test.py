"""Contract tests. No network, installed plugin or personal authority needed."""
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "bin/auto-coordinate"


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

    def test_packaged_and_native_rules_match_without_writing_to_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp)
            bundle = src / "portable"
            target = src / "target"
            target.mkdir()
            req = src / "request.json"
            req.write_text(json.dumps(self.request))
            subprocess.run([ROOT / "bin/auto-bundle", "build", bundle], check=True)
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
            (bundle / "docs/auto/playbooks/core.md").write_text("changed")
            result = run(bundle, "route", "--request", req)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("incompatible", (result.stdout+result.stderr).lower())
            local = target / "request.json"
            local.write_text(req.read_text())
            self.assertNotEqual(run(ROOT, "route", "--request", local).returncode, 0)


if __name__ == "__main__":
    unittest.main()
