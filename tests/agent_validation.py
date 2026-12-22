"""Agent validation has no dependency on Actions, even in a former on-demand project."""

import hashlib
import json
import os
import platform
import unittest

from observations import observation
from validation import BIN, CHECKS, Fixture


class AgentValidation(Fixture):
    def setUp(self):
        super().setUp()
        gh = self.root / "gh"
        gh.write_text('#!/bin/sh\ntouch "$(dirname "$0")/github-called"\nexit 91\n')
        gh.chmod(0o755)
        self.env["PATH"] = str(self.root) + os.pathsep + self.env["PATH"]
        self.write(".github/workflows/auto-validate.yml", "on: workflow_dispatch\n")

    def tearDown(self):
        self.assertFalse((self.root / "github-called").exists(), "agent validation contacted GitHub")

    def test_default_chooses_only_agent_providers(self):
        self.setup(config="ACTIONS_DISPATCH=disabled\n")
        self.change()
        report = self.validate("--runner", "workspace", *self.history())
        request, = (self.root / "requests").read_text().splitlines()
        for check in json.loads(request)["checks"].values():
            self.assertEqual(["local", "workspace"], check["providers"],
                             "unexpected validation provider in agent mode")
        self.assertEqual("complete", report["coverage"])
        self.assertEqual(["workspace"] * 3, [a["provider"] for a in report["attempts"]])
        self.assertNotIn("dispatch", report)

    def test_no_workflow_flags_or_runner(self):
        self.setup()
        self.change()
        for tool in ("auto-validate", "auto-review-preflight"):
            help_text = self.call(BIN / tool, "--help").stdout
            for option in ("github-actions", "--only-actions", "--checks", "--expected-policy"):
                self.assertNotIn(option, help_text)

    def test_retired_profile_cannot_create_snapshot(self):
        dest = self.root / "snapshot"
        result = self.call(BIN / "publish-template", "--profile", "on-demand", "--out", dest, ok=False)
        self.assertNotEqual(0, result.returncode)
        self.assertFalse(dest.exists())
        self.assertIn("github-native", result.stderr)

    def test_obsolete_dispatch_stops_before_execution(self):
        self.setup(config="ACTIONS_DISPATCH=last-resort\n")
        self.change()
        error = self.validate("--runner", "workspace", ok=False)
        self.assertIsNone(error["overall"])
        self.assertIn("ACTIONS_DISPATCH", str(error["errors"]))
        self.assertFalse(error.get("attempts"))

    def test_pinned_mode_cannot_silently_switch(self):
        self.setup(mode="github-actions")
        self.change()
        self.assertIn("github-actions", str(self.validate(ok=False)["errors"]))

    def test_explicit_action_assignment_cannot_silently_switch(self):
        self.setup(checks={"unit": dict(CHECKS["unit"], providers=["github-actions", "workspace"])})
        self.change()
        self.assertIn("unit", str(self.validate("--runner", "workspace", ok=False)["errors"]))

    def test_hybrid_rejects_retired_provider_even_on_lower_risk_changes(self):
        self.setup(mode="hybrid", routine=["src/*"], hybrid={
            "unit": ["local"], "static": ["workspace"], "browser/chromium": ["github-actions"]})
        self.change()
        result = self.validate(ok=False)
        self.assertIn("browser/chromium", str(result["errors"]))
        self.assertFalse(result.get("attempts"))

    def test_use_approved_workspace_for_missing_check_only(self):
        self.setup(checks={"unit": dict(CHECKS["unit"], providers=["workspace"]),
                           "static": CHECKS["static"]})
        self.change()
        earlier = self.validate("--runner", "workspace")
        # Offer a workspace in the host adapter. Return its verified check only on execution.
        earlier["attempts"] = [a for a in earlier["attempts"] if a["executed"][0]["check"] == "unit"]
        lookup = {"schema": "auto.provider/v1", "reports": [], "available": {"workspace": ["static", "unit"]}}
        (self.root / "lookup").write_text(json.dumps(lookup))
        res = self.validate(*self.history(earlier))
        lookup, run = map(json.loads, (self.root / "requests").read_text().splitlines())
        self.assertEqual("lookup", lookup["operation"])
        self.assertEqual(("run", "workspace", ["unit"]), (run["operation"], run["provider"], run["selected"]))
        self.assertEqual({"local", "workspace"}, {a["provider"] for a in res["attempts"]})

    def test_capability_determines_coverage(self):
        self.setup(checks={"compatible": dict(CHECKS["unit"], environment="^" + platform.system() + "-"),
                           "foreign": dict(CHECKS["unit"], environment="^UnavailableOS-")})
        self.change()
        result = self.validate("--runner", "workspace", ok=False)
        self.assertIsNone(result["overall"])
        self.assertEqual(["foreign"], result["missing"])
        self.assertIn("Unsupported environment", result["availability"]["foreign"])
        self.assertEqual(["compatible"], [a["executed"][0]["check"] for a in result["attempts"]])

    def test_retired_provider_cannot_supply_a_pass(self):
        self.setup(checks={"unit": CHECKS["unit"]})
        self.change()
        report = self.validate("--runner", "workspace")
        report["attempts"][0].update(provider="github-actions", runner="github-actions")
        fresh = self.validate(*self.history(report))
        self.assertEqual([], fresh["reused"])
        self.assertEqual("local", fresh["attempts"][0]["provider"])

    def test_old_default_inputs_keep_failures_and_pending_without_reusing_success(self):
        self.setup(checks={"unit": CHECKS["unit"]})
        self.change()
        previous = self.validate("--runner", "workspace")
        spec = dict(CHECKS["unit"], providers=["github-actions", "local", "workspace"])
        key = ["execution-proof/v2", "unit", spec, previous["tested_tree"], previous["base"], previous["policy"]]
        previous["attempts"][0]["executed"][0]["inputs"] = hashlib.sha256(
            json.dumps(key, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        for provider in ("workspace", "github-actions"):
            for status, expected in (("FAIL", "FAIL"), ("pending", None), ("PASS", "PASS")):
                with self.subTest(provider=provider, status=status):
                    report = observation(previous, status, 1)
                    report["attempts"][0].update(provider=provider, runner=provider)
                    result = self.validate(*self.history(report), ok=status == "PASS")
                    self.assertEqual(expected, result["overall"])
                    self.assertFalse(result["reused"])


if __name__ == "__main__":
    unittest.main()
