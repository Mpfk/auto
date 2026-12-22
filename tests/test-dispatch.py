"""Exercise an exported workflow with simulated GitHub and Docker boundaries."""

import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(sys.argv.pop(1))
WORKFLOW = ROOT / ".github/workflows/auto-validate.yml"
SPEC = importlib.util.spec_from_file_location("dispatch", ROOT / ".github/auto/dispatch.py")
dispatch = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(dispatch)


class DispatchTest(unittest.TestCase):
    def setUp(self):
        head, base, policy = "1" * 40, "2" * 40, "a" * 64
        identity = {"repo": "owner/project", "pr": 7, "base": base, "head": head,
                    "policy": policy, "risk": "high", "workflow": "auto-validate.yml"}
        encoded = json.dumps(identity, sort_keys=True, separators=(",", ":")).encode()
        self.env = {
            "GITHUB_REPOSITORY": "Owner/project", "GITHUB_REF": "refs/heads/trunk",
            "GITHUB_SHA": base, "DEFAULT_BRANCH": "trunk", "PR": "7",
            "BASE": base, "HEAD_SHA": head, "POLICY": policy,
            "REQUEST_ID": hashlib.sha256(encoded).hexdigest(),
            "CHECKS": '["unit","browser/chromium"]', "RISK": "high",
            "GITHUB_RUN_ID": "54", "GITHUB_RUN_ATTEMPT": "2",
        }
        self.pr = {
            "number": 7, "state": "open",
            "head": {"sha": head, "repo": {"full_name": "Owner/project"}},
            "base": {"sha": base, "ref": "trunk", "repo": {"full_name": "Owner/project"}},
        }

    def test_only_manual_read_only_trigger(self):
        text = WORKFLOW.read_text()
        events = re.search(r"^on:\n((?:[ \t].*\n|\n)*)", text, re.M)[1]
        self.assertEqual(re.findall(r"^  (\w+):", events, re.M), ["workflow_dispatch"])
        self.assertEqual(set(re.findall(r"^      (\w+):", events, re.M)),
                         {"pr", "head", "base", "policy", "request_id", "checks", "risk"})
        self.assertIn("RISK: ${{ inputs.risk }}", text)
        self.assertIn("run-name: Auto validation ${{ inputs.request_id }}", text)
        self.assertIn("name: auto-validation-${{ inputs.request_id }}-${{ github.run_attempt }}", text)
        self.assertNotIn(": write", text)
        self.assertNotIn("secrets.", text)
        self.assertEqual(text.count("persist-credentials: false"), 2)
        self.assertIn("ref: ${{ github.sha }}", text)
        self.assertIn("ref: ${{ inputs.head }}", text)
        self.assertEqual(text.count("dispatch.py verify"), 2)
        self.assertEqual(text.count("dispatch.py run"), 1)
        self.assertNotRegex(text, r"run:.*\$\{\{")
        for action in re.findall(r"uses: (\S+)", text):
            self.assertRegex(action, r"@[\da-f]{40}$")

    def test_pr_lookup_rejects_moved_branches_forks_and_closed_prs(self):
        with patch.object(subprocess, "check_output", return_value=json.dumps(self.pr)) as lookup:
            dispatch.verify(self.env)
            self.assertEqual(lookup.call_args.args[0], ["gh", "api", "repos/Owner/project/pulls/7"])
        for field, value in [
            ("number", 9), ("state", "closed"), ("head.sha", self.env["BASE"]),
            ("base.sha", self.env["HEAD_SHA"]), ("base.ref", "other"),
            ("head.repo.full_name", "fork/project"), ("base.repo.full_name", "other/project"),
            ("head.repo", None),
        ]:
            with self.subTest(field=field):
                pr = copy.deepcopy(self.pr)
                keys, entry = field.split("."), pr
                for key in keys[:-1]:
                    entry = entry[key]
                entry[keys[-1]] = value
                with patch.object(subprocess, "check_output", return_value=json.dumps(pr)):
                    with self.assertRaises(ValueError):
                        dispatch.verify(self.env)

    def test_untrusted_inputs_never_reach_github(self):
        for key, value in [("GITHUB_REF", "refs/heads/issue/7"), ("GITHUB_SHA", "0" * 40),
                           ("PR", "../secrets"), ("HEAD_SHA", "a" * 39), ("BASE", "b" * 40),
                           ("POLICY", "b" * 64), ("REQUEST_ID", "0" * 64), ("RISK", "routine"),
                           ("CHECKS", "{}"), ("CHECKS", "[]"), ("CHECKS", '["unit","unit"]')]:
            with self.subTest(key=key), patch.object(subprocess, "check_output") as lookup:
                with self.assertRaises(ValueError):
                    dispatch.verify({**self.env, key: value})
                lookup.assert_not_called()

    def test_run_requires_exact_checkout_and_propagates_failed_checks(self):
        with tempfile.TemporaryDirectory() as out:
            env = {**self.env, "RUNNER_TEMP": out, "GH_TOKEN": "must-never-reach-runner"}
            with patch.object(subprocess, "check_output", return_value="f" * 40), \
                    patch.object(subprocess, "run") as docker:
                with self.assertRaises(ValueError):
                    dispatch.run(env)
                docker.assert_not_called()

            def fake_runner(cmd, **options):
                self.assertEqual(cmd[:2], ["docker", "run"])
                self.assertIn("--network=none", cmd)
                self.assertIn("--read-only", cmd)
                self.assertTrue(any(arg.endswith("target=/trusted,readonly") for arg in cmd))
                self.assertTrue(any(arg.endswith("target=/work,readonly") for arg in cmd))
                self.assertNotIn("must-never-reach-runner", str(cmd))
                self.assertNotIn("GH_TOKEN", str(cmd))
                self.assertIn("/trusted/bin/auto-validate", cmd)
                self.assertIn("--only-actions", cmd)
                for flag, key in [("--base", "BASE"), ("--expected-head", "HEAD_SHA"),
                                  ("--expected-policy", "POLICY"), ("--checks", "CHECKS"),
                                  ("--risk", "RISK")]:
                    self.assertEqual(cmd[cmd.index(flag) + 1], env[key])
                options["stdout"].write(b'{"overall":"FAIL"}')
                raise subprocess.CalledProcessError(1, cmd)

            with patch.object(subprocess, "check_output", return_value=env["HEAD_SHA"]), \
                    patch.object(subprocess, "run", side_effect=fake_runner):
                with self.assertRaises(subprocess.CalledProcessError):
                    dispatch.run(env)
            self.assertEqual(json.loads((Path(out) / "evidence.json").read_bytes())["overall"], "FAIL")


if __name__ == "__main__":
    unittest.main()
