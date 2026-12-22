"""Exercise test-first proof against real histories and merged trees."""
import json
import unittest

from validation import BIN, Fixture


class Replay(Fixture):
    def red(self, name="file", extra=""):
        script = f"tests/{name}.sh"
        self.write(script, f'grep -qx after src/{name} {extra} || {{ echo "wrong {name}"; exit 1; }}\n')
        self.commit("test: require " + name, "-m", f"Auto-Red: {script} | wrong {name}")

    def rejected(self):
        result = self.call(BIN / "auto-review-preflight", "--base", "main", "--expected-head",
                           self.git("rev-parse", "HEAD"), "--json", ok=False)
        report = json.loads(result.stdout)
        self.assertNotEqual(result.returncode, 0, "preflight certified unproved behavior")
        self.assertEqual(report["preflight"], "FAIL")
        self.assertIn("TDD", str(report["errors"]), report)

    def test_portable_base_requires_a_reproducible_red(self):
        self.write("package.json", '{"scripts":{"test":"bash tests/unit.sh"}}')
        self.commit("chore: initialize portable project")
        self.git("switch", "-qc", "host/task")
        self.write("tests/other.sh", "test 4 = 4\n")
        self.commit("test: unrelated arithmetic")
        self.change()
        self.rejected()

    def test_legacy_optional_cannot_waive_evidence(self):
        self.setup(config="TDD_REPLAY=optional\n")
        self.write("tests/other.sh", "true\n")
        self.commit("test: unrelated arithmetic")
        self.change()
        self.rejected()

    def test_green_cannot_rewrite_its_own_red(self):
        self.setup(config="TDD_REPLAY=required\n")
        self.red()
        self.write("tests/file.sh", "grep -qx before src/file\n")
        self.change("src/other")
        self.rejected()

    def test_rewritten_helper_cannot_make_a_wrapper_green(self):
        self.setup()
        self.write("tests/wrapper.sh", "bash tests/check.sh\n")
        self.write("tests/check.sh", 'grep -qx after src/file || { echo "wrong file"; exit 1; }\n')
        self.commit("test: require file", "-m", "Auto-Red: tests/wrapper.sh | wrong file")
        self.write("tests/check.sh", "true\n")
        self.change("src/other")
        self.rejected()

    def test_proof_must_remain_in_the_reviewed_tree(self):
        self.setup()
        self.red()
        self.change()
        self.git("rm", "tests/file.sh")
        self.commit("test: remove regression")
        self.rejected()

    def test_one_red_cannot_cover_later_behavior(self):
        self.setup()
        self.red()
        self.change()
        self.change("src/other")
        self.rejected()

    def test_refactor_must_stay_green(self):
        self.setup()
        self.red()
        self.change()
        self.write("src/file", "before\n")
        self.commit("refactor: regress value")
        self.rejected()

    def test_integration_must_still_pass_the_original_assertion(self):
        self.setup()
        self.red(extra="&& test ! -f src/disabled")
        self.change()
        self.git("switch", "-q", "main")
        self.change("src/disabled")
        self.git("switch", "-q", "cloud/task")
        self.rejected()

    def test_multiple_cycles_and_green_refactor(self):
        self.setup()
        self.red()
        self.change()
        self.write("src/file", "after\n\n")
        self.commit("refactor: normalize spacing")
        self.red("other")
        self.change("src/other")
        self.write("README.md", "Tested behavior.\n")
        self.commit("docs: describe behavior")
        self.assertEqual(self.validate(preflight=True)["preflight"], "PASS")


if __name__ == "__main__":
    unittest.main()
