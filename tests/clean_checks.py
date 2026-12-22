"""Each recorded observation must describe its own clean revision."""

import unittest

from validation import Fixture


class IsolatedChecks(Fixture):
    def test_docs_require_lf_in_committed_bytes(self):
        self.setup()
        self.git("config", "core.autocrlf", "false")
        for ending in ("\r\n", "\r", ""):
            with self.subTest(ending=repr(ending)):
                self.write("README.md", "# Auto" + ending)
                self.commit("docs: exercise non-LF content")
                result = self.validate(ok=False)
                self.assertIn("expected LF and final newline", str(result["errors"]))
        self.write("README.md", "# Auto\n")
        self.commit("docs: normalize line endings")
        self.assertEqual("PASS", self.validate()["overall"])

    def test_audit_cannot_repair_committed_documentation(self):
        self.setup(checks={"audit": {"risk": "docs", "command": "echo '[ok](src/file)' > README.md"}})
        self.write("README.md", "[broken](missing-file.md)\n")
        self.commit("docs: introduce broken link")
        result = self.validate(ok=False)
        self.assertEqual("FAIL", result["overall"])
        self.assertIn("invalid local link missing-file.md", str(result["errors"]))

    def test_audit_cannot_supply_missing_link_target(self):
        self.setup(checks={"audit": {"risk": "docs", "command": "touch generated.md"}})
        self.write("README.md", "[generated](generated.md)\n")
        self.commit("docs: reference uncommitted target")
        result = self.validate(ok=False)
        self.assertIn("invalid local link generated.md", str(result["errors"]))

    def test_command_does_not_inherit_tool_state_or_repository_settings(self):
        self.setup(checks={
            "audit": {"command": 'touch "$HOME/seed" "$TMPDIR/cache"; git config --local auto.sentinel bad'},
            "unit": {"command": 'test ! -f "$HOME/seed" && test ! -f "$TMPDIR/cache" && ! git config --local --get auto.sentinel'},
        })
        self.change()
        result = self.validate()
        self.assertEqual(["audit", "unit"], result["required"])

    def test_red_cannot_seed_its_own_green_result(self):
        self.setup(config="TDD_REPLAY=required\n")
        self.write("tests/red.sh", 'test -e "$HOME/seed" && exit 0\ntouch "$HOME/seed"\necho "missing feature"\nexit 1\n')
        self.commit("test: depend on stale state", "-m", "Auto-Red: tests/red.sh | missing feature")
        self.change()
        result = self.validate(preflight=True, ok=False)
        self.assertIn("did not turn green", str(result["errors"]))


if __name__ == "__main__":
    unittest.main()
