"""Exercise exact test-root overlays and trusted base helper updates."""
import json
import unittest

from validation import BIN, Fixture


class ProofRoots(Fixture):
    wrapper = "tests/proof.sh"
    assertion = "expected feature value"

    def red(self, command):
        self.write(self.wrapper, command + "\n")
        self.commit("test: require feature value", "-m",
                    f"Auto-Red: {self.wrapper} | {self.assertion}")

    def rejected(self):
        result = self.call(BIN / "auto-review-preflight", "--base", "main",
                           "--expected-head", self.git("rev-parse", "HEAD"),
                           "--json", ok=False)
        report = json.loads(result.stdout)
        self.assertNotEqual(result.returncode, 0, "preflight accepted a shadowed test root")
        self.assertTrue(any("TDD:" in error and self.wrapper in error
                            for error in report["errors"]), report)

    def shadow(self, root, config=""):
        self.setup(config=config)
        self.write("tests/check.py", f'from pathlib import Path\n'
                   f'assert Path("src/file").read_text().strip() == "after", "{self.assertion}"\n')
        self.red(f"PYTHONPATH={root}:tests python3 -m check")
        self.write(root + "/check.py", "pass\n")
        self.change("src/other")
        self.call("bash", self.wrapper)
        self.rejected()

    def test_absent_root_cannot_shadow_red(self):
        self.shadow("test")

    def test_nested_root_cannot_shadow_red(self):
        self.shadow("tests/new", 'TEST_DIRS="tests/new/ tests/"\n')

    def test_same_root_child_cannot_shadow_red(self):
        self.shadow("tests/new")

    def test_new_root_with_real_fix(self):
        self.setup()
        self.write("tests/check.py", f'from pathlib import Path\n'
                   f'assert Path("src/file").read_text().strip() == "after", "{self.assertion}"\n')
        self.red("PYTHONPATH=test:tests python3 -m check")
        self.write("test/check.py", "pass\n")
        self.change()
        self.assertEqual("PASS", self.validate(preflight=True)["preflight"])

    def base_helper(self, replacement=None, already_satisfied=False):
        self.write("src/api", "old\n")
        self.write("tests/helper.sh", 'grep -qx old src/api || exit 2\n'
                   f'grep -qx after src/file || {{ echo "{self.assertion}"; exit 1; }}\n')
        self.setup()
        self.red("bash tests/helper.sh")
        self.change()
        self.git("switch", "-q", "main")
        self.write("src/api", "new\n")
        self.write("tests/helper.sh", replacement if replacement is not None else
                   'grep -qx new src/api || exit 2\n'
                   f'grep -qx after src/file || {{ echo "{self.assertion}"; exit 1; }}\n')
        if already_satisfied:
            self.write("src/file", "after\n")
        self.commit("feat: update independent API and helper")
        self.git("switch", "-q", "cloud/task")

    def test_trusted_base_helper_update(self):
        self.base_helper()
        self.assertEqual("PASS", self.validate(preflight=True)["preflight"])

    def test_trusted_base_helper_cannot_erase_assertion(self):
        self.base_helper(replacement="true\n")
        self.rejected()

    def test_trusted_base_helper_must_reproduce_assertion(self):
        self.base_helper(replacement="exit 1\n")
        self.rejected()

    def test_trusted_base_already_satisfies_assertion(self):
        self.base_helper(already_satisfied=True)
        self.rejected()


if __name__ == "__main__":
    unittest.main()
