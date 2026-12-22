"""A trusted provider can send a complete history in either order."""

from copy import deepcopy
import unittest

from validation import CHECKS, Fixture


def observation(report, outcome, number, execution=None):
    changed = deepcopy(report)
    run = changed["attempts"][0]
    run.update(outcome=outcome, number=number)
    if execution:
        run["id"] = execution
    check = run["executed"][0]
    check["result"] = outcome
    if outcome in ("PASS", "FAIL"):
        check["exit"] = 0 if outcome == "PASS" else 1
    else:
        run.pop("finished_at")
        check.pop("exit")
    return changed


class Observations(Fixture):
    def source(self):
        self.setup(checks={"unit": CHECKS["unit"]})
        self.change()
        return self.validate("--runner", "workspace")

    def test_completed_supersedes_pending_in_both_orders(self):
        report = self.source()
        passed = observation(report, "PASS", 2)
        for status, number in (("pending", 1), ("running", 2), ("timeout", 1), ("cancelled", 1)):
            before = observation(report, status, number)
            for observations in ((passed, before), (before, passed)):
                with self.subTest(status=status, first=observations[0]["attempts"][0]["outcome"]):
                    result = self.validate(*self.history(*observations))
                    self.assertEqual(["unit"], result["reused"])
                    self.assertEqual(1, len(result["attempts"]))

    def test_newer_or_different_pending_stays_unresolved(self):
        report = self.source()
        passed = observation(report, "PASS", 2)
        for pending in (observation(report, "pending", 3), observation(report, "running", 1, "other"),
                        observation(report, "cancelled", 2), observation(report, "timeout", 2)):
            for observations in ((passed, pending), (pending, passed)):
                result = self.validate(*self.history(*observations), ok=False)
                self.assertEqual(["unit"], result["missing"])
                self.assertIsNone(result["overall"])

    def test_completion_cannot_clear_a_different_execution_failure(self):
        report = self.source()
        failed = observation(report, "FAIL", 1, "independent")
        failed["attempts"][0].update(started_at="2020-01-01T00:00:00+00:00", finished_at="2020-01-01T00:01:00+00:00")
        passed = observation(report, "PASS", 2)
        pending = observation(report, "pending", 1)
        for records in ((pending, failed, passed), (passed, failed, pending)):
            result = self.validate(*self.history(*records), ok=False)
            self.assertEqual("FAIL", result["overall"])
            self.assertIn("failed", str(result["errors"]))


if __name__ == "__main__":
    unittest.main()
