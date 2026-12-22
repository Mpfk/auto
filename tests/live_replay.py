"""Require the original proof and the candidate's live delegated tests."""
import json
import unittest

from validation import BIN, Fixture


class LiveReplay(Fixture):
    helper = "tests/check.sh"
    wrapper = "tests/proof.sh"
    assertion = "expected delegated product value"
    check = f'grep -qx after src/file || {{ echo "{assertion}"; exit 1; }}\n'

    def red(self):
        self.write(self.wrapper, "bash tests/check.sh\n")
        self.commit("test: require delegated product value", "-m",
                    f"Auto-Red: {self.wrapper} | {self.assertion}")

    def setup_proof(self):
        self.write(self.helper, self.check)
        # The approved suite deliberately does not invoke the named wrapper.
        self.setup(checks={"unit": {"command": "bash tests/unit.sh"}})
        self.red()

    def rejected(self, message):
        result = self.call(BIN / "auto-review-preflight", "--base", "main",
                           "--expected-head", self.git("rev-parse", "HEAD"),
                           "--json", ok=False)
        report = json.loads(result.stdout)
        self.assertNotEqual(result.returncode, 0, message)
        self.assertEqual(report["preflight"], "FAIL", report)
        self.assertTrue(any(self.wrapper in error and "TDD:" in error
                            for error in report["errors"]), report)

    def test_helper_deleted_at_green(self):
        self.setup_proof()
        self.git("rm", self.helper)
        self.change()
        self.assertNotEqual(self.call("bash", self.wrapper, ok=False).returncode, 0)
        self.rejected("preflight resurrected a helper deleted at green")

    def test_helper_broken_at_green(self):
        self.setup_proof()
        self.write(self.helper, "exit 1\n")
        self.change()
        self.assertNotEqual(self.call("bash", self.wrapper, ok=False).returncode, 0)
        self.rejected("preflight masked a helper broken at green")

    def test_helper_missing_only_at_integration(self):
        self.setup_proof()
        self.change()
        self.call("bash", self.wrapper)
        self.git("switch", "-q", "main")
        self.git("rm", self.helper)
        self.commit("test: retire delegated helper")
        self.git("switch", "-q", "cloud/task")
        self.call("bash", self.wrapper)
        self.rejected("preflight resurrected a helper missing only at integration")

    def test_replacement_cannot_bypass_original_proof(self):
        self.setup_proof()
        self.write(self.helper, "true\n")
        self.change("src/other")
        self.call("bash", self.wrapper)
        self.rejected("preflight accepted a replacement bypassing the original proof")

    def test_unchanged_helper_passes(self):
        self.setup_proof()
        self.change()
        self.assertEqual("PASS", self.validate(preflight=True)["preflight"])

    def test_changed_helper_passes_both_proofs(self):
        self.setup_proof()
        self.write(self.helper, "# documented assertion\n" + self.check)
        self.change()
        self.assertEqual("PASS", self.validate(preflight=True)["preflight"])


if __name__ == "__main__":
    unittest.main()
