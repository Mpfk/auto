"""Exercise runner summary recognition through both direct validation providers."""

import unittest

from validation import Fixture


class EmptySummaries(Fixture):
    def test_summary_suffixes(self):
        empty = {
            "jest": "No tests found, exiting with code 0\nRun with `--watch` to watch for changes.",
            "mocha": "0 passing (12ms), 3 pending",
            "tap": "# tests 0 (filtered)\n# fail 0",
            "node-spec": "\x1b[32mℹ pass 0 (all skipped)\x1b[0m",
            "executed": "0 tests executed in 0.02s",
            "ran": "0 tests ran (all filtered)",
            "no-ran": "No tests ran. Check the test selection.",
            "no-found": "No tests found in the selected directory",
            "pytest-collected": "=== no tests collected in 0.01s ===",
            "pytest-skips": "=== 2 skipped, 1 warning in 60.01s (0:01:00) ===",
            "pytest-empty": "=== no tests ran in 0.01s ===",
            "pattern-empty": "No tests found, exiting with code 0\nREADY",
        }
        useful = {
            "mocha-positive": "10 passing (12ms)\n2 pending",
            "tap-positive": "# tests 10\n# pass 10",
            "executed-positive": "10 tests executed in 0.02s",
            "ran-positive": "10 tests ran",
            "pytest-mixed": "=== 1 passed, 2 skipped in 60.01s (0:01:00) ===",
            "pytest-warning": "=== 1 passed, 1 warning in 0.01s ===",
            "node-mixed": "ℹ tests 2\nℹ pass 1\nℹ skipped 1",
            "go-mixed": "? example.org/a [no test files]\nok example.org/b 0.014s",
            "static": "",
            "skip-text": "2 skipped optional assets\ncompiled successfully",
            "embedded": "Documentation mentions No tests found, exiting with code 0.",
            "word-boundary": "No tests foundry configuration changed",
            "pattern-good": "READY",
        }
        checks = {}
        for name, output in {**empty, **useful, "pattern-missing": "compiled"}.items():
            self.write(f"tests/{name}.txt", output)
            checks[name] = {"command": f"cat tests/{name}.txt"}
            if name.startswith("pattern-"):
                checks[name]["pass_pattern"] = "READY"
        self.setup(checks=checks)
        self.change()
        for runner in ("local", "workspace"):
            with self.subTest(runner=runner):
                report = self.validate("--runner", runner, ok=False)
                self.assertIn("jest", report["missing"], "Jest zero-test exit was accepted")
                self.assertCountEqual([*empty, "pattern-missing"], report["missing"])
                self.assertIsNone(report["overall"])
                self.assertCountEqual(useful, [
                    attempt["executed"][0]["check"] for attempt in report["attempts"]
                ])

    def test_nonzero_exit_remains_failure(self):
        self.setup(checks={"unit": {"command": "echo 'No tests found, exiting with code 0'; exit 1",
                                    "pass_pattern": "No tests found"}})
        self.change()
        for runner in ("local", "workspace"):
            with self.subTest(runner=runner):
                report = self.validate("--runner", runner, ok=False)
                self.assertEqual("FAIL", report["overall"])
                self.assertEqual(["unit"], report["missing"])
                self.assertEqual(1, report["attempts"][0]["executed"][0]["exit"])


if __name__ == "__main__":
    unittest.main()
