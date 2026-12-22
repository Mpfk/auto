"""A first PR must be testable with only the policy in a new snapshot."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
RUN = 'test -s tests/run.sh && bash -eo pipefail tests/run.sh'


class Bootstrap(unittest.TestCase):
    def call(self, *args, ok=True):
        result = subprocess.run(args, cwd=self.repo, text=True, capture_output=True)
        if ok:
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def git(self, *args):
        return self.call("git", *args).stdout.strip()

    def commit(self, subject, *args):
        self.git("add", ".")
        self.git("commit", "-qm", subject, *args)

    def export(self, profile):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name).resolve()
        self.call(ROOT / "bin/publish-template", "--profile", profile, "--out", self.repo)
        self.git("init", "-qb", "main")
        self.git("config", "user.name", "Template fixture")
        self.git("config", "user.email", "template@example.invalid")
        self.commit("chore: start project")
        self.call("bin/setup-hooks")
        self.git("switch", "-qc", "issue/1")
        self.config = self.repo / "workflow.conf"
        self.suite = self.repo / "tests/run.sh"

    def preflight(self, success):
        result = self.call(ROOT / "bin/auto-review-preflight", "--json", "--base", "main",
                           "--expected-base", self.git("rev-parse", "main"),
                           "--expected-head", self.git("rev-parse", "HEAD"), ok=False)
        report = json.loads(result.stdout)
        self.assertEqual(result.returncode == 0, success,
                         "first PR cannot satisfy the approved suite: " + result.stdout)
        self.assertEqual(report["preflight"], "PASS" if success else "FAIL")
        return report

    def first_change(self, suite):
        check = self.repo / "tests/value.sh"
        check.write_text('grep -qx ready src/value || { echo "wrong value"; exit 1; }\n')
        if suite is not None:
            self.suite.write_text(suite)
        self.commit("test: require ready value", "-m", "Auto-Red: tests/value.sh | wrong value")
        self.assertEqual(self.call("bash", check, ok=False).returncode, 1)
        (self.repo / "src/value").write_text("ready\n")
        self.commit("feat: deliver ready value")

    def test_first_red_green_and_next_policy(self):
        for profile in ("agent", "on-demand", "github-native"):
            with self.subTest(profile=profile):
                self.export(profile)
                self.first_change("bash tests/value.sh\n")
                self.assertEqual(self.preflight(True)["attempts"][0]["executed"][0]["command"], RUN)
                # A reviewed transition only becomes authoritative on the next base.
                self.config.write_text(self.config.read_text().replace(RUN, "bash tests/value.sh"))
                self.commit("chore: select project suite")
                self.assertEqual(self.preflight(True)["attempts"][0]["executed"][0]["command"], RUN)
                self.git("branch", "-f", "main", "HEAD")
                self.git("switch", "-qc", "issue/2")
                self.suite.unlink()
                self.commit("test: retire setup wrapper")
                self.assertEqual(self.preflight(True)["attempts"][0]["executed"][0]["command"],
                                 "bash tests/value.sh")

    def test_pr_cannot_override_missing_empty_or_failing_suite(self):
        for suite in (None, "", "exit 42\n"):
            with self.subTest(suite=suite):
                self.export("agent")
                self.first_change(suite)
                self.config.write_text('TEST_CMD="bash tests/value.sh"\n')
                self.commit("chore: propose a weaker command")
                proof = self.preflight(False)
                self.assertTrue(proof.get("attempts"), "base must require the project suite")
                self.assertEqual(proof["attempts"][0]["executed"][0]["command"], RUN)
                self.assertEqual(proof["attempts"][0]["outcome"], "FAIL")


if __name__ == "__main__":
    unittest.main()
