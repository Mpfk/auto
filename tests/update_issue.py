"""Check the coordinator against a local release remote and a fake GitHub API."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import tempfile
from textwrap import dedent
import unittest

ROOT = Path(__file__).resolve().parents[1]

# The fixtures run the real command in a portable copy. Substitute only the
# fixed tag source in this disposable, offline installation.
GITHUB = """#!/usr/bin/env python3
import json, sys
from pathlib import Path
from urllib.parse import urlsplit, parse_qs

folder = Path(__file__).parent
req = json.load(sys.stdin)
state = json.loads((folder / 'github.json').read_text())
path = urlsplit(req['path'])
method = req['method']
if path.path == '/user':
    result = {'login': state.get('actor', 'coordinator')}
else:
    _, _, owner, name, *rest = path.path.split('/')
    repo = owner + '/' + name
    assert repo in ('demo/app', 'demo/second'), 'unexpected write target'
    issues = state.setdefault(repo, [])
    if not rest:
        result = {'full_name': state.get('name', repo), 'has_issues': True}
    elif method == 'GET' and rest == ['issues']:
        query = parse_qs(path.query)
        assert query['state'] == ['all']
        start = (int(query['page'][0]) - 1) * 100
        result = issues[start:start+100]
    elif method == 'GET' and len(rest) == 2:
        number = int(rest[1])
        if number == 900:
            result = dict(number=900,state='open',labels=[{'name':'hold'}])
        else:
            result = next(x for x in issues if x['number'] == number)
    else:
        assert method == 'POST' and rest == ['issues']
        assert set(req['data']) == {'title','body'}
        state['writes'] += 1
        result = dict(req['data'],number=len(issues)+1,state='open')
        if state.get('failure') != 'unknown':
            issues.append(result)
        (folder / 'github.json').write_text(json.dumps(state))
        if state.get('failure'):
            sys.exit(1)
print(json.dumps(result))
"""


class UpgradeIssue(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.install = self.home / "installed"
        self.project = self.home / "project"
        self.source = self.home / "tags"
        self.api = self.home / "api"
        self.api.write_text(dedent(GITHUB))
        self.api.chmod(0o700)
        self.file = self.home / "github.json"
        self.save(writes=0)
        for path in (self.source, self.project):
            subprocess.run(["git", "init", "-q", path], check=True)
        self.git(self.source, "-c", "user.email=test@example.org", "-c", "user.name=Fixture",
                 "-c", "commit.gpgsign=false", "commit", "--allow-empty", "-qm", "fixture")
        self.tag("2.20.0")
        self.git(self.project, "remote", "add", "origin", "https://github.com/demo/app.git")
        # Build from an isolated source copy so the installed manifest is genuine.
        src = self.home / "src"
        subprocess.run([ROOT / "bin/auto-bundle", "build", src], check=True)
        module = src / "bin/auto_release.py"
        self.assertIn('https://github.com/Mpfk/auto.git', module.read_text())
        module.write_text(module.read_text().replace('https://github.com/Mpfk/auto.git', self.source.as_uri()))
        subprocess.run([src / "bin/auto-bundle", "build", self.install], check=True)
        self.version = (self.install / ".auto-version").read_text().strip()

    def git(self, cwd, *args):
        subprocess.run(["git", *args], cwd=cwd, check=True)

    def tag(self, version):
        self.git(self.source, "tag", "--no-sign", "v" + version)

    def save(self, **data):
        self.file.write_text(json.dumps(data))

    def data(self):
        return json.loads(self.file.read_text())

    def run_task(self, op, repo="demo/app", grant=True, state="new", cache="private", **fields):
        task = dict(id=op, state=state, cache=str(self.home / cache))
        task.update(fields.pop("policy", {}))
        req = dict(schema="auto.request/v1", repo=repo, intent="implement", requester="host",
                   coordinator="coordinator", transport=str(self.api), task=task,
                   grant=dict(repo=repo, requester="host", implement=True, file_updates=grant), **fields)
        path = self.home / op
        path.write_text(json.dumps(req))
        result = subprocess.run([self.install / "bin/auto-coordinate", "runtime", "--request", path],
                                cwd=self.project, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        value = json.loads(result.stdout)
        self.assertEqual(value["version"], self.version)
        self.assertEqual(value["source"], "installed")
        self.assertNotIn("issue", value, "advisory replaced the work issue")
        return value

    def test_new_release_files_once_per_project_and_version(self):
        with ThreadPoolExecutor(2) as pool:
            a, b = pool.map(self.run_task, ["one", "two"])
        self.assertEqual(self.data()["writes"], 1, "expected one project upgrade issue")
        self.assertEqual(a["update_issue"]["number"], b["update_issue"]["number"])
        self.assertEqual(a["update_issue"]["url"], "https://github.com/demo/app/issues/1")
        issue = self.data()["demo/app"][0]
        self.assertEqual(issue["title"], "chore(auto): upgrade Auto to v2.20.0")
        for text in ("demo/app", self.version, "v2.20.0", "Mpfk/auto", "Verification", "Recovery"):
            self.assertIn(text, issue["body"])
        self.assertNotIn(str(self.home), issue["body"])
        self.run_task("one", state="resume", issue=5)
        self.run_task("child", state="resume", parent=5, issue=6)
        self.tag("2.21.0")
        self.run_task("three")
        self.assertEqual(self.data()["writes"], 2)
        self.git(self.project, "remote", "set-url", "origin", "https://github.com/demo/second.git")
        self.run_task("four", repo="demo/second")
        self.assertEqual(len(self.data()["demo/second"]), 1)
        self.assertEqual(self.data()["writes"], 3)
        self.assertEqual(list(self.project.iterdir()), [self.project / ".git"])

    def test_closed_renamed_issue_on_later_page_and_pr_decoy(self):
        title = "chore(auto): upgrade Auto to v2.20.0"
        self.save(writes=0, **{"demo/app":[dict(number=i+1, title=title, pull_request={})
                                          for i in range(100)]})
        self.run_task("first")
        data = self.data()
        self.assertEqual(data["writes"], 1)
        data["demo/app"][-1].update(title="Triaged", state="closed")
        self.save(**data)
        found = self.run_task("other", cache="other-store")
        self.assertEqual(found["update_issue"]["number"], 101)
        self.assertEqual(self.data(), data)

    def test_no_newer_release_or_authority(self):
        self.assertNotIn("update_issue", self.run_task("denied", grant=False))
        self.assertNotIn("update_issue", self.run_task("string", grant="yes"))
        self.run_task("held", issue=900)
        self.run_task("off", policy={"mode":"off"})
        self.run_task("too-new", policy={"before":"2.20.0"})
        self.assertEqual(self.data()["writes"], 0)
        self.save(writes=0, name="other/repo")
        self.run_task("wrong")
        self.assertEqual(self.data()["writes"], 0)
        self.save(writes=0, actor="other")
        self.run_task("actor")
        self.assertEqual(self.data()["writes"], 0)
        self.save(writes=0)
        self.git(self.source, "tag", "-d", "v2.20.0")
        for tag in [self.version, "2.99.0-rc.1", "3.0.0-rc.1"]:
            self.tag(tag)
        self.run_task("current")
        self.source.rename(self.home / "missing")
        self.run_task("offline")
        self.assertEqual(self.data()["writes"], 0)

    def test_major_advisories(self):
        self.tag("3.0.0")
        self.tag("3.1.0-rc.1")
        self.tag("4")
        self.tag("2.19.0")
        report = self.run_task("new")
        self.assertEqual(self.data()["writes"], 2, "missing stable major migration issue")
        self.assertEqual(report["available_versions"], ["3.0.0", "2.20.0"])
        self.assertEqual([x["version"] for x in report["update_issues"]], report["available_versions"])
        self.assertEqual(report["available_version"], "3.0.0")
        self.assertEqual(report["update_issue"]["number"], 1)
        major, minor = self.data()["demo/app"]
        self.assertIn("v3.0.0", major["title"])
        self.assertIn("breaking changes", major["body"])
        self.assertIn("migration", major["body"])
        self.assertIn("v2.20.0", minor["title"])
        self.run_task("again", cache="fresh")
        self.run_task("new", state="resume", issue=12)
        self.run_task("child", state="resume", parent=12, issue=13)
        self.assertEqual(self.data()["writes"], 2)
        self.tag("2.20.1")
        self.run_task("patch")
        self.assertEqual(self.data()["writes"], 3)
        self.assertIn("v2.20.1", self.data()["demo/app"][-1]["title"])
        self.tag("3.1.0")
        self.tag("10.0.0")
        self.run_task("later")
        self.assertEqual(self.data()["writes"], 5)
        self.assertEqual({x["title"].split()[-1] for x in self.data()["demo/app"]},
                         {"v2.20.0", "v2.20.1", "v3.0.0", "v3.1.0", "v10.0.0"})

    def test_never_activate_major(self):
        self.git(self.source, "tag", "-d", "v2.20.0")
        self.tag("3.0.0")
        # This unsigned major must never reach the downloader, even with a wide range.
        first = self.run_task("wide", policy={"mode":"auto", "before":"12.0.0"})
        self.assertEqual(self.data()["writes"], 1, "major upgrade must be reported only")
        self.assertEqual(first["available_version"], "3.0.0")
        self.assertIn("3.0.0", first["reason"])
        self.assertEqual(self.run_task("check")["digest"], first["digest"])
        self.assertEqual(self.data()["writes"], 1)

    def test_lost_post_and_uncertain_writes(self):
        self.save(writes=0, failure="lost")
        confirmed = self.run_task("lost")
        self.assertIn("update_issue", confirmed)
        self.assertEqual(confirmed["update_issue"]["number"], 1)
        self.tag("2.21.0")
        self.save(**dict(self.data(), failure="unknown"))
        for op in ("a", "b"):
            self.assertEqual(self.run_task(op)["update_issue"]["status"], "pending")
        self.assertEqual(self.data()["writes"], 2, "an uncertain write must not be repeated")


if __name__ == "__main__":
    unittest.main()
