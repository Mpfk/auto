"""Exercise optional and pinned hosted validation using an offline API double."""

import hashlib
import json
import os
import shutil
import unittest

from validation import BIN, CHECKS, Fixture


class LastResort(Fixture):
    def prepare(self, mode="automatic", checks=CHECKS):
        self.fake = self.root / "gh"
        self.fake.write_bytes((BIN.parent / "tests/fake-gh").read_bytes())
        self.fake.chmod(0o755)
        self.env["PATH"] = str(self.root) + os.pathsep + self.env["PATH"]
        self.write(".github/workflows/auto-validate.yml", "on: workflow_dispatch")
        self.setup(mode, checks=checks, routine=["src/*"], config="ACTIONS_DISPATCH=last-resort\n")
        self.change()
        (self.root / "head").write_text(self.git("rev-parse", "HEAD"))
        (self.root / "base").write_text(self.git("rev-parse", "main"))
        self.mode = self.root / "mode"
        self.submissions = self.root / "submissions"

    def test_disabled_workflow_allows_workspace(self):
        self.prepare()
        self.mode.write_text("disabled_manually")
        result = self.validate("--runner", "workspace")
        self.assertIn("github-actions", result["availability"])
        self.assertEqual(2, len(result["attempts"]))
        self.assertFalse(self.submissions.exists())

    def test_missing_cli_allows_workspace(self):
        self.prepare()
        path = self.root / "without-gh"
        path.mkdir()
        for tool in ("bash", "dirname", "git", "python3"):
            (path / tool).symlink_to(shutil.which(tool))
        self.env["PATH"] = str(path)
        result = self.validate("--runner", "workspace")
        self.assertEqual(2, len(result["attempts"]))
        self.assertFalse(self.submissions.exists())

    def test_unavailable_cannot_clear_a_pinned_check(self):
        self.prepare("github-actions")
        self.mode.write_text("disabled_manually")
        report = self.validate("--runner", "workspace", ok=False)
        self.assertTrue(report["missing"])
        self.assertEqual([], report["attempts"])
        self.assertFalse(self.submissions.exists())

    def test_prior_failure_prevents_workspace_bypass(self):
        self.prepare()
        # Derive the actual request identity from a prior successful local observation.
        self.mode.write_text("disabled")
        report = self.validate("--runner", "workspace")
        request = {key: report[key] for key in ("repo", "pr", "head", "base", "policy", "risk")}
        request["workflow"] = "auto-validate.yml"
        request_id = hashlib.sha256(json.dumps(request, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        self.submissions.write_text(json.dumps({"inputs": {"request_id": request_id}}))
        self.mode.write_text("disabled_failure")
        blocked = self.validate("--runner", "workspace", ok=False)
        self.assertIn("failure", str(blocked["errors"]))
        self.assertEqual("FAIL", blocked["overall"])

    def test_elevated_risk_survives_the_dispatch_boundary(self):
        self.prepare(checks={"unit": CHECKS["unit"],
                             "browser/chromium": dict(CHECKS["browser/chromium"], providers=["github-actions"])})
        self.mode.write_text("lost")
        report = self.validate("--runner", "workspace", "--risk", "high", ok=False)
        inputs = json.loads(self.submissions.read_text())["inputs"]
        self.assertEqual(inputs["risk"], "high")
        identity = {key: report[key] for key in ("repo", "pr", "head", "base", "policy", "risk")}
        identity["workflow"] = "auto-validate.yml"
        encoded = json.dumps(identity, sort_keys=True, separators=(",", ":")).encode()
        self.assertEqual(inputs["request_id"], hashlib.sha256(encoded).hexdigest())
        self.env.update(GITHUB_RUN_ID="1", GITHUB_RUN_ATTEMPT="1", GITHUB_ACTIONS="true")
        run = self.validate("--runner", "github-actions", "--only-actions", "--risk", inputs["risk"],
                            "--expected-policy", inputs["policy"], "--checks", inputs["checks"])
        self.assertEqual(["browser/chromium"], run["required"])


if __name__ == "__main__":
    unittest.main()
