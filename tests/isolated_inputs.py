"""Exercise real command and replay clones with host-owned runner inputs."""
import json
import unittest

from validation import Fixture


class IsolatedInputs(Fixture):
    def test_verified_base_replaces_ambient_input_without_a_remote(self):
        self.setup(checks={"suite": {"command": "bash tests/select.sh"}})
        self.env["TEST_BASE"] = "HEAD"
        self.write("tests/select.sh", f"""set -eu
test "$TEST_BASE" = "{self.git('rev-parse', 'main')}"
test -z "$(git remote)"
git diff --name-only "$TEST_BASE"...HEAD | grep -qx src/file
""")
        self.change()
        with self.subTest("pinned base"):
            self.assertEqual("PASS", self.validate()["overall"])

    def provision(self, **values):
        path = self.root / "provision.json"
        path.write_text(json.dumps(values))
        return ["--provision", str(path)]

    def test_replay_and_suite_get_fresh_dependencies_and_approved_browser_paths(self):
        cache = self.root / "cache"
        (cache / "_cacache").mkdir(parents=True)
        (cache / "private").touch()
        (cache / "_cacache" / "input").touch()
        browser = self.root / "browsers"
        browser.mkdir()
        # A local runner double keeps framework tests independent of npm and network.
        npm = self.root / "npm"
        npm.write_text("""#!/bin/bash
set -eu
test "$*" = "ci --offline --ignore-scripts --no-audit --no-fund"
test -f "$npm_config_cache/_cacache/input"
test ! -e "$npm_config_cache/private"
test -z "${GH_TOKEN-}"
rm "$npm_config_cache/_cacache/input"
mkdir node_modules
touch node_modules/ready
""")
        npm.chmod(0o755)
        self.env["PATH"] = str(self.root) + ":" + self.env["PATH"]
        args = self.provision(npm_cache=str(cache), PLAYWRIGHT_BROWSERS_PATH=str(browser),
                              LD_LIBRARY_PATH=str(browser), timeout_seconds=3600)
        self.write("package-lock.json", "{}")
        self.setup(checks={"suite": {"command": "bash tests/red.sh"}})
        self.write("tests/red.sh", f"""set -eu
test -f node_modules/ready
test "$PLAYWRIGHT_BROWSERS_PATH" = "{browser}"
test "$LD_LIBRARY_PATH" = "{browser}"
test "$TEST_BASE" = "{self.git('rev-parse', 'main')}"
grep -q after src/file || {{ echo "missing feature"; exit 1; }}
""")
        self.commit("test: demonstrate missing behavior", "-m", "Auto-Red: tests/red.sh | missing feature")
        self.change()
        self.assertEqual("PASS", self.validate(*args, preflight=True)["preflight"])
        self.assertTrue((cache / "_cacache" / "input").is_file())
        npm.write_text("#!/bin/sh\necho missing feature\nexit 1\n")
        result = self.validate(*args, preflight=True, ok=False)
        self.assertIn("npm ci", str(result["errors"]))

    def test_configuration_is_external_and_restricted(self):
        self.setup()
        self.change()
        path = self.repo / "local.json"
        path.write_text('{"timeout_seconds":5}')
        self.validate("--provision", str(path), ok=False)
        for config in ({"GH_TOKEN":"secret"}, {"timeout_seconds":0}, {"timeout_seconds":True},
                       {"LD_LIBRARY_PATH":str(self.repo)}, {"npm_cache":"."}):
            with self.subTest(config=config):
                self.validate(*self.provision(**config), ok=False)

    def test_provision_changes_the_execution_fingerprint(self):
        self.setup()
        self.change()
        def inputs(*args):
            return self.validate(*args)["attempts"][0]["executed"][0]["inputs"]
        self.assertNotEqual(inputs(), inputs(*self.provision(timeout_seconds=3600)))


if __name__ == "__main__":
    unittest.main()
