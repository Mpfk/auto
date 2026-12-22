"""Exercise the Cloud transport against a paginated, least-privilege GitHub double."""
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PORTABLE = len(sys.argv) == 2
sys.path.insert(0, sys.argv.pop() if PORTABLE else str(ROOT / "bin"))
from auto_validation.actions import Actions, FailedRun, Unavailable, WORKFLOW_PATH
from auto_validation.validation import Validation


class CloudDispatch(unittest.TestCase):
    def setUp(self):
        self.identity = dict(repo="org/project", pr=2, base="a"*40, head="b"*40,
                             policy="c"*64, risk="high")
        self.client = Actions(self.identity)
        self.posts = []
        self.comments = []
        self.runs = []
        self.denied = {}
        self.state = "active"
        self.old_cli = False
        self.admin_reads = 0
        self.branch = self.identity["base"]
        self.start = "2026-12-22T07:39:13Z"
        self.changed_attempt = False
        self.legacy_response = False
        self.truncated = False
        self.transport = patch("subprocess.run", side_effect=self.gh)
        self.transport.start()
        self.addCleanup(self.transport.stop)

    def intent(self, number=101):
        return dict(id=number, body=self.client.intent + "\nRequested", created_at=self.start, user={"id": 19})

    def run_record(self, number=41, title=None, conclusion="failure"):
        return dict(id=number, workflow_id=29, head_branch="main", head_sha=self.identity["base"],
                    event="workflow_dispatch", path=WORKFLOW_PATH, repository={"full_name": "org/project"},
                    name="Auto validation", actor={"id": 19}, created_at="2026-12-22T07:39:15Z",
                    display_title=title if title is not None else "Auto validation " + self.client.key,
                    status="completed" if conclusion else "queued", conclusion=conclusion, run_attempt=1)

    def gh(self, args, input=None, **kwargs):
        self.assertEqual(args[:2], ["gh", "api"])
        url = urlsplit(args[2])
        route = url.path.removeprefix("repos/org/project")
        query = parse_qs(url.query)

        def error(code):
            return subprocess.CompletedProcess(args, 1, b"", f"gh: private-diagnostic (HTTP {code})".encode())

        def pages(rows, key=None):
            n = int(query.get("page", ["1"])[0])
            size = int(query.get("per_page", ["30"])[0])
            subset = [] if self.truncated and n == 2 else rows[(n-1)*size:n*size]
            return {key: subset, "total_count": len(rows)} if key else subset

        if self.old_cli and "--slurp" in args:
            return subprocess.CompletedProcess(args, 1, b"", b"unknown flag: --slurp")
        if route == "/actions/permissions":
            self.admin_reads += 1
            return error(403)
        if route in self.denied:
            return error(self.denied[route])
        if route == "":
            # An Actions grant need not include write access to Git refs.
            result = dict(full_name="org/project", default_branch="main", permissions={"push": False})
        elif route == f"/pulls/{self.identity['pr']}":
            result = dict(state="open", head=dict(repo={"full_name": "org/project"}, sha=self.identity["head"]),
                          base=dict(repo={"full_name": "org/project"}, ref="main", sha=self.identity["base"]))
        elif route == "/branches/main":
            result = {"commit": {"sha": self.branch}}
        elif route == self.client.workflow:
            result = dict(id=29, path=WORKFLOW_PATH, state=self.state)
        elif route == self.client.comments:
            if input:
                result = dict(self.intent(), body=json.loads(input)["body"])
                self.comments.append(result)
            else:
                result = pages(self.comments)
        elif route == self.client.workflow + "/runs":
            result = pages(self.runs, "workflow_runs")
        elif route == self.client.workflow + "/dispatches":
            self.posts.append(json.loads(input))
            if self.legacy_response:
                return subprocess.CompletedProcess(args, 0, b"", b"")
            result = {"workflow_run_id": 41}
        elif route == "/actions/runs/41/attempts/1/jobs":
            result = pages([dict(id=7, name="validate", run_attempt=1, conclusion="success")], "jobs")
        elif route == "/actions/runs/41/artifacts":
            result = pages([dict(id=9, name=f"auto-validation-{self.client.key}-1", expired=False)], "artifacts")
        elif route == "/actions/artifacts/9/zip":
            report = dict(self.identity, overall="PASS", attempts=[dict(provider="github-actions", id="41", number=1)])
            data = io.BytesIO()
            with zipfile.ZipFile(data, "w") as archive:
                archive.writestr("evidence.json", json.dumps(report))
            return subprocess.CompletedProcess(args, 0, data.getvalue(), b"")
        elif route == "/actions/runs/41":
            result = dict(self.runs[-1], run_attempt=2 if self.changed_attempt else 1)
        else:
            self.fail("Unexpected endpoint " + route)
        if "--slurp" in args:
            result = [result]
        return subprocess.CompletedProcess(args, 0, json.dumps(result).encode(), b"")

    def lookup(self):
        self.client.authorize()
        return self.client.lookup()

    def dispatch(self):
        self.assertIsNone(self.lookup())
        return self.client.dispatch({"linux-csv"})

    def test_legacy_cli_reads_later_failure(self):
        self.old_cli = True
        self.runs = [self.run_record(1000+i, "Auto validation " + str(i)) for i in range(100)]
        self.runs.append(self.run_record())
        with self.assertRaisesRegex(FailedRun, "41"):
            self.lookup()

    def test_truncated_run_list_must_not_dispatch(self):
        self.runs = [self.run_record(i+1000, "Auto validation " + str(i)) for i in range(101)]
        self.truncated = True
        with self.assertRaisesRegex(ValueError, "incomplete|[Ii]nconsistent|truncated"):
            self.dispatch()
        self.assertFalse(self.posts or self.comments)

    def test_identical_titles_are_ambiguous(self):
        self.runs = [self.run_record(i) for i in (41, 42)]
        with self.assertRaisesRegex(ValueError, "[Aa]mbiguous"):
            self.lookup()

    def test_unrelated_unexpanded_run_does_not_claim_current_request(self):
        self.runs = [self.run_record(title="Auto validation", conclusion="startup_failure")]
        self.assertIsNone(self.lookup())
        self.assertFalse(self.posts or self.comments)

    def test_hidden_authorization_error_must_not_look_like_an_empty_list(self):
        self.denied[self.client.workflow + "/runs"] = 403
        with self.assertRaisesRegex(Unavailable, "403"):
            self.dispatch()
        self.assertFalse(self.comments or self.posts)

    def test_intent_on_later_page_blocks_duplicate(self):
        self.old_cli = True
        self.comments = [dict(id=i+1, body="other") for i in range(100)] + [self.intent()]
        with self.assertRaisesRegex(ValueError, "intent"):
            self.dispatch()
        self.assertFalse(self.posts)
        self.assertEqual(101, len(self.comments))

    def test_dispatch_does_not_require_administration_or_contents_write(self):
        result = self.dispatch()
        self.assertEqual(result["run_id"], 41)
        self.assertEqual(self.admin_reads, 0)
        self.assertEqual(len(self.posts), 1)
        self.assertEqual(self.posts[0]["ref"], "main")
        self.assertEqual(json.loads(self.posts[0]["inputs"]["checks"]), ["linux-csv"])
        self.assertIn(self.client.intent, self.comments[0]["body"])
        with self.assertRaisesRegex(ValueError, "intent"):
            self.dispatch()
        self.assertEqual(len(self.posts), 1)

    def test_no_content_response_still_reserves_intent(self):
        self.legacy_response = True
        self.assertIsNone(self.dispatch()["run_id"])
        with self.assertRaisesRegex(ValueError, "intent"):
            self.dispatch()
        self.assertEqual(len(self.posts), 1)

    def test_denied_missing_and_disabled_are_distinct(self):
        for code, diagnostic in ((401, "401"), (403, "403"), (404, "404")):
            self.denied[self.client.workflow] = code
            with self.assertRaisesRegex(Unavailable, diagnostic) as caught:
                self.lookup()
            self.assertNotIn("private-diagnostic", str(caught.exception))
        self.denied.clear()
        self.state = "disabled_manually"
        with self.assertRaisesRegex(ValueError, "disabled"):
            self.dispatch()
        self.assertFalse(self.posts or self.comments)

    def test_denied_dispatch_retains_intent(self):
        self.denied[self.client.workflow + "/dispatches"] = 403
        with self.assertRaisesRegex(Unavailable, "403"):
            self.dispatch()
        self.assertEqual(len(self.comments), 1)
        self.denied.clear()
        with self.assertRaisesRegex(ValueError, "intent"):
            self.dispatch()
        self.assertFalse(self.posts)

    def test_lost_response_with_startup_failure(self):
        self.comments = [self.intent()]
        self.runs = [self.run_record(title="Auto validation", conclusion="startup_failure")]
        with self.assertRaisesRegex(FailedRun, "41.*startup_failure"):
            self.lookup()
        self.assertFalse(self.posts)

    def test_shared_actor_and_base_do_not_prove_which_request_failed(self):
        # Both PRs have an intent from the same app, but only one run started.
        run = self.run_record(title="Auto validation", conclusion="startup_failure")
        self.runs = [run]
        repo = SimpleNamespace(config={"ACTIONS_DISPATCH": "last-resort"}, exists=lambda _: True,
                               base=self.branch, tree="d"*40, inputs=lambda _: "d"*40)
        for pr, head in ((2, "b"*40), (3, "e"*40)):
            with self.subTest(pr=pr):
                self.identity.update(pr=pr, head=head)
                self.client = Actions(self.identity)
                self.comments = [self.intent()]
                repo.head = head
                args = SimpleNamespace(**self.identity, issue=1, expected_policy=None, only_actions=False,
                                       adapter=None, plan=False, runner="workspace")
                result = dict(overall=None, errors=[])
                policy = dict(policy=self.identity["policy"], risk="high")
                checks = {"linux-csv": {"providers": ["github-actions"]}}
                with patch("auto_validation.validation.policy_for", return_value=(policy, checks)):
                    Validation(args, repo, result).run()
                self.assertIsNone(result["overall"], "Unknown request must remain pending")
                self.assertEqual(result["missing"], ["linux-csv"])
                self.assertRegex(str(result["errors"]), "41.*startup_failure.*Do not redispatch")
                self.assertFalse(result["attempts"] or self.posts)
                self.assertEqual(len(self.comments), 1)

    def test_generic_title_is_never_proof(self):
        self.comments = [self.intent()]
        self.runs = [self.run_record(title="Auto validation", conclusion="success")]
        with self.assertRaisesRegex(ValueError, "intent|[Aa]mbiguous"):
            self.dispatch()
        self.assertFalse(self.posts)

    def test_other_actor_or_older_run_cannot_be_attributed(self):
        self.comments = [self.intent()]
        for change in (dict(actor={"id": 111}), dict(created_at="2026-12-21T00:00:00Z"),
                       dict(head_branch="other"), dict(workflow_id=99)):
            self.runs = [dict(self.run_record(title="Auto validation", conclusion="startup_failure"), **change)]
            with self.assertRaisesRegex(ValueError, "intent|[Aa]mbiguous") as result:
                self.dispatch()
            self.assertNotIsInstance(result.exception, FailedRun)
        self.assertFalse(self.posts)

    def test_ambiguous_startups_cannot_be_attributed(self):
        self.comments = [self.intent()]
        self.runs = [self.run_record(i, "Auto validation", "startup_failure") for i in (41, 42)]
        with self.assertRaisesRegex(ValueError, "[Aa]mbiguous"):
            self.lookup()

    def test_exact_pending_and_failure(self):
        self.runs = [self.run_record(conclusion=None)]
        with self.assertRaisesRegex(ValueError, "Waiting"):
            self.lookup()
        self.runs = [self.run_record(conclusion="startup_failure")]
        with self.assertRaisesRegex(FailedRun, "startup_failure"):
            self.lookup()

    def test_attempt_must_still_be_current_after_download(self):
        self.runs = [self.run_record(conclusion="success")]
        self.assertEqual("PASS", self.lookup()["overall"])
        self.changed_attempt = True
        with self.assertRaisesRegex(ValueError, "attempt|changed"):
            self.lookup()

    def test_moved_default_branch_blocks_writes(self):
        self.branch = "d"*40
        with self.assertRaisesRegex(ValueError, "base|branch|target"):
            self.dispatch()
        self.assertFalse(self.posts or self.comments)

    def test_unavailable_cli(self):
        self.transport.stop()
        with patch("subprocess.run", side_effect=FileNotFoundError):
            with self.assertRaisesRegex(Unavailable, "unavailable"):
                self.lookup()


if __name__ == "__main__":
    if PORTABLE:
        unittest.main()
    else:
        with tempfile.TemporaryDirectory() as tmp:
            runtime = Path(tmp) / "portable"
            subprocess.run([ROOT / "bin/auto-bundle", "build", runtime], check=True)
            native = unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(CloudDispatch))
            portable = subprocess.run([sys.executable, "-B", __file__, runtime / "bin"])
            sys.exit(0 if native.wasSuccessful() and not portable.returncode else 1)
