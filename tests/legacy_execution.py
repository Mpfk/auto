"""Legacy executions can finish without establishing current coverage."""

import hashlib
import json
import unittest

from observations import observation
from validation import BIN, CHECKS, Fixture


class LegacyExecution(Fixture):
    def source(self):
        self.setup(checks={"unit": CHECKS["unit"]})
        self.change()
        current = self.validate("--runner", "workspace")
        legacy = observation(current, "PASS", 1)
        inputs = ["unit", {**CHECKS["unit"], "providers": ["github-actions", "local", "workspace"]},
                  current["tested_tree"], current["base"], current["policy"]]
        legacy["attempts"][0]["executed"][0]["inputs"] = hashlib.sha256(
            json.dumps(inputs, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        return current, legacy

    def check_history(self, *reports):
        proc = self.call(BIN / "auto-validate", "--base", "main",
                         "--expected-head", self.git("rev-parse", "HEAD"),
                         "--expected-base", self.git("rev-parse", "main"),
                         "--json", "--repo", "org/test", "--pr", "11", "--issue", "9",
                         *self.history(*reports), ok=False)
        return json.loads(proc.stdout)

    def test_completed_legacy_attempt_releases_pending(self):
        _, legacy = self.source()
        passed = observation(legacy, "PASS", 2)
        for status, number in (("pending", 1), ("running", 2), ("timeout", 1), ("cancelled", 1)):
            pending = observation(legacy, status, number)
            for records in ((pending, passed), (passed, pending)):
                with self.subTest(status=status, first=records[0]["attempts"][0]["outcome"]):
                    result = self.check_history(*records)
                    self.assertEqual("PASS", result["overall"],
                                     "legacy completion must release pending for fresh execution")
                    self.assertEqual([], result["reused"])
                    self.assertEqual(["local"], [a["provider"] for a in result["attempts"]])

    def test_unresolved_pending_still_blocks(self):
        _, legacy = self.source()
        passed = observation(legacy, "PASS", 2)
        for pending in (observation(legacy, "pending", 3), observation(legacy, "running", 1, "other"),
                        observation(legacy, "timeout", 2), observation(legacy, "cancelled", 2)):
            for records in ((pending, passed), (passed, pending)):
                result = self.validate(*self.history(*records), ok=False)
                self.assertIsNone(result["overall"])
                self.assertIn("Reconcile pending checks", str(result["errors"]))

    def test_legacy_completion_cannot_erase_failure(self):
        current, legacy = self.source()
        passed = observation(legacy, "PASS", 2)
        pending = observation(legacy, "pending", 1)
        for failed in (observation(legacy, "FAIL", 1), observation(legacy, "FAIL", 2),
                       observation(current, "FAIL", 1), observation(legacy, "FAIL", 1, "other")):
            for records in ((pending, failed, passed), (passed, failed, pending)):
                result = self.validate(*self.history(*records), ok=False)
                self.assertEqual("FAIL", result["overall"])
                self.assertEqual(["unit"], result["missing"])

    def test_malformed_completion_cannot_release_pending(self):
        _, legacy = self.source()
        pending = observation(legacy, "pending", 1)
        for field in ("log", "exit", "duration_ms"):
            passed = observation(legacy, "PASS", 2)
            del passed["attempts"][0]["executed"][0][field]
            for records in ((pending, passed), (passed, pending)):
                result = self.validate(*self.history(*records), ok=False)
                self.assertIn("Reconcile pending checks", str(result["errors"]))

    def test_superseding_current_completion_proves_coverage(self):
        current, legacy = self.source()
        pending = observation(legacy, "timeout", 1)
        passed = observation(current, "PASS", 2)
        for records in ((pending, passed), (passed, pending)):
            result = self.validate(*self.history(*records))
            self.assertEqual(["unit"], result["reused"])

    def test_newer_legacy_success_requires_fresh_execution(self):
        current, legacy = self.source()
        passed = observation(legacy, "PASS", 2)
        for records in ((current, passed), (passed, current)):
            result = self.validate(*self.history(*records))
            self.assertEqual([], result["reused"], "superseded current success was reused")
            self.assertEqual(["local"], [a["provider"] for a in result["attempts"]])


if __name__ == "__main__":
    unittest.main()
