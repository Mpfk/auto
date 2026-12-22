"""Execution proof must distinguish empty suites from useful checks."""

import hashlib
import json
import unittest

from validation import Fixture


class Execution(Fixture):
    def test_runner_summaries(self):
        outputs = {
            "node-info": "ℹ tests 0\nℹ pass 0\nℹ fail 0\nℹ skipped 0",
            "node-color": "\x1b[34mℹ tests 0\x1b[0m\n\x1b[32mℹ pass 0\x1b[0m",
            "node-tap": "TAP version 13\n1..0\n# tests 0\n# pass 0\n# fail 0",
            "node-skipped": "ℹ tests 2\nℹ pass 0\nℹ fail 0\nℹ skipped 2",
            "go-empty": "?   example.org/a [no test files]\n?   example.org/b [no test files]",
            "pytest-skipped": "================ 2 skipped in 0.01s ================",
            "pytest-skip-warning": "========= 1 skipped, 2 warnings in 0.01s =========",
            "pytest-empty": "================ no tests ran in 0.01s ================",
            "pytest-mixed": "================ 1 passed, 2 skipped in 0.01s ================",
            "node-mixed": "ℹ tests 2\nℹ pass 1\nℹ fail 0\nℹ skipped 1",
            "go-mixed": "?   example.org/a [no test files]\nok  example.org/b 0.014s",
            "unrelated": "1 skipped optional asset\ncompiled successfully",
            "static": "",
            "plain-skipped": "1 skipped",
            "pattern-missing": "compiled successfully",
            "pattern-empty": "ℹ tests 0\nℹ pass 0\nREADY",
            "pattern-good": "READY",
        }
        checks = {}
        for name, output in outputs.items():
            self.write(f"tests/{name}.txt", output)
            checks[name] = {"command": f"cat tests/{name}.txt"}
            if name.startswith("pattern-"):
                checks[name]["pass_pattern"] = "READY"
        self.write("tests/test_skip.py", """
import unittest

class Example(unittest.TestCase):
    @unittest.skip("not available")
    def test_skip(self):
        pass
""")
        checks["unittest-skipped"] = {"command": "python3 -B -m unittest discover -s tests -p test_skip.py"}
        self.write("tests/test_mixed.py", """
from test_skip import Example

class Mixed(Example):
    def test_pass(self):
        self.assertTrue(True)
""")
        checks["unittest-mixed"] = {"command": "python3 -B -m unittest discover -s tests -p test_mixed.py"}
        self.setup(checks=checks)
        self.change()
        expected = sorted([
            "node-info", "node-color", "node-tap", "node-skipped", "go-empty",
            "pytest-skipped", "pytest-empty", "pytest-skip-warning", "plain-skipped", "pattern-missing",
            "pattern-empty", "unittest-skipped",
        ])
        for runner in ("local", "workspace"):
            with self.subTest(runner=runner):
                report = self.validate("--runner", runner, ok=False)
                self.assertEqual(expected, report["missing"], "empty or fully skipped suite accepted")
                self.assertIsNone(report["overall"])
                self.assertEqual(set(checks) - set(expected), {
                    attempt["executed"][0]["check"] for attempt in report["attempts"]
                })

    def test_failure_remains_failure(self):
        self.setup(checks={"unit": {"command": "echo 'ℹ tests 0'; exit 1"}})
        self.change()
        result = self.validate(ok=False)
        self.assertEqual("FAIL", result["overall"])
        self.assertEqual(["unit"], result["missing"])
        self.assertEqual(1, result["attempts"][0]["executed"][0]["exit"])

    def test_legacy_success_is_not_execution_proof(self):
        spec = {"command": "bash tests/unit.sh"}
        self.setup(checks={"unit": spec})
        self.change()
        report = self.validate("--runner", "workspace")
        old_inputs = ["unit", {**spec, "providers": ["github-actions", "local", "workspace"]},
                      report["tested_tree"], report["base"], report["policy"]]
        report["attempts"][0]["executed"][0]["inputs"] = hashlib.sha256(
            json.dumps(old_inputs, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        result = self.validate(*self.history(report))
        self.assertEqual([], result["reused"], "obsolete execution proof was reused")
        attempt = report["attempts"][0]
        attempt["outcome"] = "FAIL"
        attempt["executed"][0].update(result="FAIL", exit=1)
        result = self.validate(*self.history(report), ok=False)
        self.assertEqual("FAIL", result["overall"], "legacy failure was lost")
        self.assertEqual(["unit"], result["missing"])


if __name__ == "__main__":
    unittest.main()
