"""Boundary cases for revisions, test execution, recovery and command selection."""

import unittest

from validation import CHECKS, Fixture, HOOKS


class Boundaries(Fixture):
    def test_explicit_check_inputs_preserve_only_unchanged_work(self):
        self.setup(checks={
            "unit": dict(CHECKS["unit"], inputs=["src/*", "tests/unit.sh"]),
            "browser/chromium": dict(CHECKS["browser/chromium"], inputs=["src/*", "tests/browser.sh", "browser/*"]),
            "static": CHECKS["static"],
        })
        self.change()
        previous = self.validate("--runner", "workspace")
        self.change("browser/config.json")
        resumed = self.validate(*self.history(previous))
        self.assertEqual(["unit"], resumed["reused"])
        self.change("yarn.lock")
        self.assertFalse(self.validate(*self.history(previous))["reused"])

    def test_environment_mismatch_invalidates_an_attempt(self):
        self.setup(checks={"unit": dict(CHECKS["unit"], environment="^Darwin|^Linux")})
        self.change()
        original = self.validate()
        original["attempts"][0]["environment"] = "foreign runtime"
        self.assertFalse(self.validate(*self.history(original))["reused"])

    def test_skipped_check_is_a_gap_even_on_successful_exit(self):
        self.setup()
        self.write("tests/static.sh", 'echo "1 skipped"\n')
        self.change()
        result = self.validate(ok=False)
        self.assertIn("static", result["missing"], "skipped required check was accepted")

    def test_bad_red_does_not_count_a_runtime_setup_failure(self):
        self.setup(config="TDD_REPLAY=required\n")
        self.write("tests/no-runtime.sh", "echo 'command not found'; exit 1\n")
        self.commit("test: missing runtime", "-m", "Auto-Red: tests/no-runtime.sh | command not found")
        self.write("tests/no-runtime.sh", "exit 0\n")
        self.change()
        self.validate(preflight=True, ok=False)

    def test_held_issue_overrides_in_progress(self):
        tool = self.root / "gh"
        tool.write_text("#!/bin/sh\nprintf 'status/blocked\\nstatus/in-progress\\n'")
        tool.chmod(0o755)
        self.env["PATH"] = str(self.root) + ":" + self.env["PATH"]
        self.setup()
        self.git("switch", "-qc", "issue/9")
        result = self.call(HOOKS / "pre-push.d/010-issue-status-consistency.sh", ok=False)
        self.assertNotEqual(result.returncode, 0, "explicit hold was ignored")


if __name__ == "__main__":
    unittest.main()
