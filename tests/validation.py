"""End-to-end tests against temporary repositories and a trusted host double."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
import zipfile

BIN = Path(__file__).resolve().parent.parent / "bin"
HOOKS = BIN.parent / ".githooks"
POLICY_PATH = "docs/auto/policy.json"
CHECKS = {
    "unit": {"command": "bash tests/unit.sh"},
    "static": {"command": "bash tests/static.sh"},
    "browser/chromium": {"command": "bash tests/browser.sh", "risk": "high"},
}


class Fixture(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.repo = self.root / "repo"
        self.repo.mkdir()
        local = subprocess.check_output(["git", "rev-parse", "--local-env-vars"], text=True).split()
        self.env = {k: v for k, v in os.environ.items() if k not in local}
        self.env.update(GH_TOKEN="must-not-reach-tests", GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        self.git("init", "-qb", "main")
        self.git("config", "user.email", "auto@example.invalid")
        self.git("config", "user.name", "Test Auto")
        self.write("tests/unit.sh", 'test -z "${GH_TOKEN-}" && test ! -f local.txt\n')
        self.write("tests/static.sh", "true\n")
        self.write("tests/browser.sh", "true\n")
        self.write("src/file", "before")
        self.adapter = self.root / "host"
        self.adapter.write_text("""#!/usr/bin/env python3
import json,sys,pathlib
path = pathlib.Path(__file__).parent
request = json.load(sys.stdin)
with (path / "requests").open("a") as log:
    print(json.dumps(request),file=log)
lookup = path / "lookup"
reply = lookup if request["operation"] == "lookup" and lookup.exists() else path / "response"
print(reply.read_text())
""")
        self.adapter.chmod(0o755)

    def call(self, *args, ok=True):
        proc = subprocess.run(args, cwd=self.repo, env=self.env, text=True, capture_output=True)
        if ok:
            self.assertEqual(0, proc.returncode, proc.stderr + proc.stdout)
        return proc

    def git(self, *args):
        return self.call("git", *args).stdout.strip()

    def write(self, name, content):
        p = self.repo / name
        p.parent.mkdir(exist_ok=True, parents=True)
        p.write_text(content)

    def commit(self, subject, *args):
        self.git("add", ".")
        self.git("commit", "-qm", subject, *args)

    def setup(self, mode="automatic", checks=CHECKS, config="", **extra):
        self.write("workflow.conf", f'VALIDATION_MODE={mode}\nVALIDATION_POLICY={POLICY_PATH}\n{config}')
        self.write(POLICY_PATH, json.dumps({"schema": "auto.policy/v1", "checks": checks, **extra}))
        self.commit("chore: set policy")
        self.git("switch", "-qc", "cloud/task")

    def change(self, name="src/file"):
        self.write(name, "after\n")
        self.commit("feat: change behavior")

    def validate(self, *args, ok=True, preflight=False):
        exe = "auto-review-preflight" if preflight else "auto-validate"
        proc = self.call(BIN / exe, "--base", "main", "--expected-head", self.git("rev-parse", "HEAD"),
                         "--expected-base", self.git("rev-parse", "main"), "--json",
                         "--repo", "org/test", "--pr", "11", "--issue", "9", *args, ok=False)
        details = f"unexpected validation outcome (expected success={ok})\n" + proc.stdout + proc.stderr
        self.assertEqual(ok, proc.returncode == 0, details)
        result = json.loads(proc.stdout)
        self.assertEqual(ok, result["overall"] == "PASS", details)
        return result

    def history(self, *reports):
        (self.root / "response").write_text(json.dumps({"schema": "auto.provider/v1", "reports": reports}))
        return ["--adapter", str(self.adapter)]


class Validation(Fixture):
    def test_risk_is_highest_across_rename_and_unmapped_paths(self):
        self.setup(routine=["src/*"])
        self.change()
        report = self.validate()
        self.assertEqual("routine", report["risk"])
        self.assertCountEqual(["unit", "static"], report["required"])
        self.git("mv", "src/file", "README.md")
        self.commit("docs: rename")
        self.assertEqual("routine", self.validate()["risk"])
        self.change("unknown")
        self.assertEqual("high", self.validate()["risk"])
        self.assertIn("browser/chromium", self.validate()["required"])

    def test_documentation_checks_real_links(self):
        self.setup()
        self.write("README.md", "[dead link](missing.md)\n")
        self.commit("docs: add broken link")
        self.assertEqual("FAIL", self.validate(ok=False)["overall"])
        self.write("README.md", "[real](src/file)\n")
        self.commit("docs: repair")
        self.assertEqual("docs", self.validate()["risk"])

    def test_policy_may_not_remove_its_own_obligations(self):
        self.setup(routine=["*"])
        self.write("workflow.conf", 'TEST_CMD="true"\n')
        self.write(POLICY_PATH, "{}")
        self.change()
        result = self.validate()
        self.assertEqual("high", result["risk"])
        self.assertCountEqual(result["required"], CHECKS)

    def test_local_and_workspace_use_clean_tree(self):
        self.setup()
        self.change()
        self.write("local.txt", "untracked files aren't evidence")
        for provider in ("local", "workspace"):
            report = self.validate("--runner", provider)
            self.assertEqual("auto.validation/v1", report["schema"])
            self.assertEqual(self.git("rev-parse", "HEAD^{tree}"), report["tested_tree"])
            self.assertTrue(all(attempt["provider"] == provider for attempt in report["attempts"]))

    def test_moved_base_tests_actual_integration_tree(self):
        self.setup()
        self.change()
        self.git("switch", "-q", "main")
        self.change("other")
        self.git("switch", "-q", "cloud/task")
        result = self.validate()
        self.assertEqual(self.git("merge-tree", "--write-tree", "main", "HEAD"), result["tested_tree"])

    def test_pinned_and_hybrid_require_every_assignment(self):
        for mode in ("local", "workspace", "github-actions", "hybrid"):
            with self.subTest(mode=mode):
                kw = {"hybrid": {name: ["local", "workspace"] for name in CHECKS}} if mode == "hybrid" else {}
                self.setup(mode, **kw)
                self.change()
                provider = "workspace" if mode == "local" else "local"
                result = self.validate("--runner", provider, ok=False)
                self.assertTrue(result["missing"])
                if mode in ("local", "workspace"):
                    self.validate("--runner", mode)
                if mode == "hybrid":
                    result = self.validate("--runner", "workspace", *self.history(result))
                    self.assertEqual([], result["missing"])
                self.git("switch", "-q", "main")
                self.git("branch", "-D", "cloud/task")

    def test_invalid_hybrid_policy_blocks(self):
        self.setup("hybrid", hybrid={"unit": ["local"]})
        self.change()
        self.assertIn("hybrid", str(self.validate(ok=False)["errors"]).lower())

    def test_partial_verified_reuse_and_new_failure(self):
        self.setup()
        self.change()
        earlier = self.validate("--runner", "workspace")
        resumed = self.validate(*self.history(earlier))
        self.assertEqual(len(CHECKS), len(resumed["reused"]))
        earlier["attempts"] = [a for a in earlier["attempts"] if a["executed"][0]["check"] != "unit"]
        partial = self.validate(*self.history(earlier))
        self.assertEqual(2, len(partial["reused"]))
        self.assertEqual(["unit"], [a["executed"][0]["check"] for a in partial["attempts"] if a["provider"] == "local"])
        attempt = earlier["attempts"][0]
        latest = json.loads(json.dumps(attempt))
        latest.update(number=attempt["number"] + 1, outcome="FAIL")
        latest["executed"][0].update(exit=1, result="FAIL")
        earlier["attempts"] = [latest, attempt]
        self.assertEqual("FAIL", self.validate(*self.history(earlier), ok=False)["overall"])

    def test_stale_forged_or_unavailable_record_never_proves_work(self):
        self.setup()
        self.change()
        report = self.validate()
        for key in ("base", "head", "tested_tree", "policy", "repo", "pr"):
            fake = dict(report, **{key: "stale"})
            self.assertFalse(self.validate(*self.history(fake))["reused"])
        for entry in report["attempts"]:
            entry["executed"][0]["inputs"] = "invented"
        self.assertFalse(self.validate(*self.history(report))["reused"])
        self.assertFalse(self.validate(*self.history({"overall": "PASS"}))["reused"])
        self.adapter.write_text("#!/bin/sh\nexit 1\n")
        self.assertIn("adapter", str(self.validate(*self.history(), ok=False)["errors"]).lower())

    def test_failed_or_skipped_never_dispatches(self):
        self.setup(config="ACTIONS_DISPATCH=last-resort\n")
        self.write("tests/unit.sh", "exit 1\n")
        self.write("tests/browser.sh", "echo '0 tests executed'\n")
        self.change()
        report = self.validate(ok=False)
        self.assertEqual("FAIL", report["overall"])
        self.assertIn("browser/chromium", str(report["missing"]))
        self.assertNotIn("dispatched", str(report))

    def test_dispatch_once_join_lost_response_and_verify_artifact(self):
        fake = self.root / "gh"
        fake.write_bytes((BIN.parent / "tests/fake-gh").read_bytes())
        fake.chmod(0o755)
        self.env["PATH"] = str(self.root) + os.pathsep + self.env["PATH"]
        self.write(".github/workflows/auto-validate.yml", "on: workflow_dispatch")
        self.setup(checks={"unit": CHECKS["unit"], "static": dict(CHECKS["static"], providers=["github-actions"])},
                   config="ACTIONS_DISPATCH=last-resort\n")
        self.change()
        (self.root / "head").write_text(self.git("rev-parse", "HEAD"))
        (self.root / "base").write_text(self.git("rev-parse", "main"))
        mode = self.root / "mode"
        sent = self.root / "submissions"
        mode.write_text("disabled")
        self.validate(ok=False)
        self.assertFalse(sent.exists())
        mode.write_text("lost")
        self.validate(ok=False)
        self.assertTrue((self.root / "intent").exists())
        self.validate(ok=False)
        mode.write_text("active")
        self.validate(ok=False)
        self.assertEqual(1, len(sent.read_text().splitlines()))
        inputs = json.loads(sent.read_text())["inputs"]
        self.assertEqual(["static"], json.loads(inputs["checks"]))
        self.env.update(GITHUB_RUN_ID="100", GITHUB_RUN_ATTEMPT="2", GITHUB_ACTIONS="true")
        hosted = self.validate("--runner", "github-actions", "--only-actions",
                               "--expected-policy", inputs["policy"], "--checks", inputs["checks"])
        mode.write_text("success")
        for stale in (True, False):
            with zipfile.ZipFile(self.root / "evidence.zip", "w") as archive:
                data = dict(hosted, tested_tree="wrong") if stale else hosted
                archive.writestr("evidence.json", json.dumps(data))
            self.validate(ok=not stale)
        self.assertEqual(1, len(sent.read_text().splitlines()))

    def test_disabled_actions_and_missing_tool_block(self):
        self.setup(checks={"unit": dict(CHECKS["unit"], requires=["unavailable-tool-160"])})
        self.change()
        report = self.validate(ok=False)
        self.assertIsNone(report["overall"])
        self.assertTrue(report["missing"])
        self.assertIn("unavailable-tool-160", str(report))

    def test_preflight_rejects_fake_red_and_unrelated_test_subject(self):
        self.setup(config="TDD_REPLAY=required\n")
        self.write("tests/wrong.sh", "true\n")
        self.commit("test: unrelated test", "-m", "Auto-Red: tests/wrong.sh | intended failure")
        self.change("bin/tool")
        self.assertIn("TDD", str(self.validate(preflight=True, ok=False)["errors"]))

    def test_managed_branch_real_red_then_green(self):
        self.setup(config="TDD_REPLAY=required\n")
        self.write("tests/red.sh", 'test -f bin/tool || { echo "need tool"; exit 1; }\n')
        self.commit("test: require tool", "-m", "Auto-Red: tests/red.sh | need tool")
        self.change("bin/tool")
        self.assertEqual("PASS", self.validate(preflight=True)["preflight"])

    def test_auto_detection_is_read_only_and_refuses_no_suite(self):
        self.write("workflow.conf", 'TEST_CMD=""\n')
        helper = f'source "{HOOKS}/lib/detect.sh"; detect_test_cmd && echo "$TEST_CMD"'
        self.assertNotEqual(self.call("bash", "-c", helper, ok=False).returncode, 0)
        self.write("go.mod", "module example")
        self.assertIn("go test ./...", self.call("bash", "-c", helper).stdout)
        self.assertEqual('TEST_CMD=""\n', (self.repo / "workflow.conf").read_text())
        self.write("package.json", "{}")
        self.assertNotEqual(self.call("bash", "-c", helper, ok=False).returncode, 0)

    def test_push_and_tdd_hooks_cover_managed_branches(self):
        self.write("workflow.conf", 'TEST_CMD=""\nMAIN_BRANCH=main\nSRC_DIRS=src/\nTEST_DIRS=tests/\n')
        self.commit("chore: initialize")
        self.git("switch", "-qc", "cloud/manages")
        self.write("tests/check.sh", "exit 0")
        self.write("src/code", "change")
        self.git("add", ".")
        for helper in ("pre-commit.d/030-tdd-cycle-guard.sh", "pre-push.d/020-test-suite-gate.sh"):
            self.assertNotEqual(0, self.call(HOOKS / helper, ok=False).returncode, helper)


if __name__ == "__main__":
    unittest.main()
