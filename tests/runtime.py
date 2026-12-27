"""Exercise the installed selector against a local signed Git origin only."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bin"))
import auto_runtime as runtime


class Updates(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.upstream = self.home / "source"
        self.bootstrap = self.home / "bootstrap"
        self.cache = self.home / "private"
        self.key = self.home / "release"
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", self.key], check=True)
        subprocess.run([ROOT / "bin/auto-bundle", "build", self.bootstrap], check=True)
        shutil.copytree(self.bootstrap, self.upstream)
        (self.upstream / "auto-runtime.json").unlink()
        self.git("init", "-q")
        for k, v in [("user.name", "Release"), ("user.email", "fixture@example.org"),
                     ("gpg.format", "ssh"), ("user.signingkey", str(self.key)),
                     ("commit.gpgsign", "false"), ("core.hooksPath", "/dev/null")]:
            self.git("config", k, v)
        self.req = dict(repo="demo/project", task=dict(id="request-1", state="new",
                        cache=str(self.cache), mode="auto"))
        for key, value in [("UPSTREAM", self.upstream.as_uri()),
                           ("KEY", self.key.with_suffix(".pub").read_text().strip())]:
            p = patch.object(runtime, key, value)
            p.start()
            self.addCleanup(p.stop)

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.upstream, text=True).strip()

    def release(self, version, **changes):
        (self.upstream / ".auto-version").write_text(version)
        metadata = self.upstream / "docs/auto/runtime.json"
        metadata.write_text(json.dumps(dict(json.loads(metadata.read_text()), **changes)))
        self.git("add", "-A")
        self.git("commit", "-qm", "release", "--allow-empty")
        self.git("tag", "-sf", "v" + version, "-m", "test release")
        return self.git("rev-parse", "HEAD")

    def select(self, op="request-1", state="new", mode="auto", **kwargs):
        req = dict(self.req, task=dict(self.req["task"], id=op, state=state, mode=mode), **kwargs)
        return runtime.select(req, self.bootstrap)

    def test_first_assignment_lost_response_children_and_resume(self):
        self.release("2.9.0")
        commit = self.release("2.10.0")
        self.release("2.11.0-rc.1")
        self.release("3.0.0")
        with patch.object(runtime, "discover", wraps=runtime.discover) as lookup:
            first = self.select()
            self.assertEqual((first["version"], first["commit"]), ("2.10.0", commit))
            self.release("2.11.0")
            for result in [self.select(), self.select(issue=11), self.select("restart", "resume", issue=11),
                           *(self.select(str(i), "resume", parent=11, issue=i) for i in range(12, 15))]:
                self.assertEqual(first["digest"], result["digest"])
            self.assertEqual(lookup.call_count, 1)
            self.assertEqual(self.select("second", issue=16)["version"], "2.11.0")
            self.assertEqual(lookup.call_count, 2)
            with self.assertRaisesRegex(ValueError, "conflict"):
                self.select("second", "resume", issue=11)
            with self.assertRaisesRegex(ValueError, "pin"):
                self.select("unknown", "resume", issue=42)
            self.assertEqual(lookup.call_count, 2)

    def test_modes_and_offline(self):
        self.release("2.9.0")
        baseline = (self.bootstrap / ".auto-version").read_text().strip()
        with patch.object(runtime, "discover", wraps=runtime.discover) as lookup:
            self.assertEqual(self.select(mode="off")["version"], baseline)
            self.assertEqual(lookup.call_count, 0)
            report = self.select("check", mode="check")
            self.assertEqual(report["version"], baseline)
            self.assertIn("2.9.0", report["reason"])
        with patch.object(runtime, "UPSTREAM", (self.home / "absent").as_uri()):
            self.assertIn("offline", self.select("absent")["reason"])
        current = self.select("enable")
        with patch.object(runtime, "discover", side_effect=subprocess.TimeoutExpired("git", 1)):
            self.assertEqual(self.select("offline")["digest"], current["digest"])
        self.assertEqual(self.select("enable", "resume", "off")["digest"], current["digest"])
        self.req["task"]["minimum"] = "2.10.0"
        with self.assertRaisesRegex(ValueError, "compatible"):
            self.select("too-old")

    def test_incompatible_and_same_version(self):
        baseline = (self.bootstrap / ".auto-version").read_text().strip()
        self.release(baseline)
        self.release("2.8.0", minimum_adapter=99)
        self.release("2.9.0", minimum_adapter=1, capabilities=[])
        self.assertEqual(self.select()["version"], baseline)

    def test_identity_conflicts(self):
        self.release("2.9.0")
        self.select(issue=11)
        with self.subTest("operation can only be bound once"):
            with self.assertRaisesRegex(ValueError, "conflict"):
                self.select(issue=12)
        self.release("2.9.0")
        self.release("2.10.0")
        with self.subTest("a newer tag cannot mask movement"):
            with self.assertRaisesRegex(ValueError, "moved"):
                self.select("other")

    def test_ineligible_builds(self):
        self.release("2.8.0")
        (self.upstream / "docs/auto/runtime.json").unlink()
        (self.upstream / ".auto-version").write_text("2.9.0")
        self.git("commit", "-qam", "older publishing format")
        self.git("tag", "-s", "v2.9.0", "-m", "missing capabilities")
        choice = self.select()
        self.assertEqual(choice["version"], "2.8.0")
        self.assertEqual(choice["commit"], self.git("rev-parse", "v2.8.0^{}"))
        self.git("tag", "-d", "v2.9.0")
        self.git("tag", "--no-sign", "-a", "v2.9.0", "-m", "unsigned")
        with self.assertRaisesRegex(ValueError, "signature"):
            self.select("unsigned")

    def test_default_policy(self):
        self.release("2.9.0")
        self.req["task"].pop("mode")
        with patch.object(runtime, "download", side_effect=AssertionError("check-only downloaded code")):
            report = runtime.select(self.req, self.bootstrap)
        self.assertIn("2.9.0", report["reason"])
        self.assertEqual(report["source"], "installed")
        self.assertEqual(report["commit"],
                         json.loads((self.bootstrap / "auto-runtime.json").read_text())["commit"])

    def test_untrusted_release_never_executes(self):
        marker = self.home / "ran"
        (self.upstream / "bin/auto-bundle").write_text(f"#!/bin/sh\ntouch {marker}\n")
        self.release("2.9.0")
        other = self.home / "other"
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", other], check=True)
        with patch.object(runtime, "KEY", other.with_suffix(".pub").read_text().strip()):
            with self.assertRaisesRegex(ValueError, "signature"):
                self.select()
        self.assertFalse(marker.exists())
        self.assertFalse((self.cache / "state.json").exists())

    def test_moved_tag_and_corrupt_cache(self):
        self.release("2.9.0")
        first = self.select()
        self.release("2.9.0")
        with self.assertRaisesRegex(ValueError, "moved"):
            self.select("other")
        exe = Path(first["runtime"]) / "bin/auto-work"
        exe.chmod(0o644)
        with self.assertRaisesRegex(ValueError, "integrity"):
            self.select(state="resume")
        exe.chmod(0o755)
        exe.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "integrity"):
            self.select(state="resume")

    def test_interruption_and_concurrent_starts(self):
        self.release("2.9.0")
        with patch.object(runtime, "download", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.select()
        with patch.object(runtime, "download", wraps=runtime.download) as fetch:
            with ThreadPoolExecutor(2) as pool:
                a, b = pool.map(self.select, ["a", "b"])
            self.assertEqual(a["digest"], b["digest"])
            self.assertEqual(fetch.call_count, 1)
            self.assertEqual(self.select("third")["digest"], a["digest"])
            self.assertEqual(fetch.call_count, 1)

    def test_command_routes_before_cache(self):
        project = self.home / "project"
        project.mkdir()
        subprocess.run(["git", "init", "-q", project], check=True)
        subprocess.run(["git", "remote", "add", "origin", "https://github.com/demo/project.git"],
                       cwd=project, check=True)
        path = self.home / "request"
        req = dict(self.req, schema="auto.request/v1", intent="implement", requester="sam",
                   grant=dict(requester="sam", repo="demo/project", implement=True, merge=False))
        def run(root, data):
            path.write_text(json.dumps(data))
            return subprocess.run([root / "bin/auto-coordinate", "runtime", "--request", path],
                                  cwd=project, capture_output=True, text=True, timeout=8)
        req["task"]["mode"] = "off"
        for change in [dict(intent="plan"), dict(intent="review"), dict(grant={}),
                       dict(pr=1), dict(parent=1), dict(task=dict(req["task"], state="held")),
                       dict(task=dict(req["task"], state="ambiguous"))]:
            self.assertNotEqual(run(ROOT, dict(req, **change)).returncode, 0)
            self.assertFalse(self.cache.exists())
        approved = run(self.bootstrap, req)
        self.assertEqual(approved.returncode, 0, approved.stdout + approved.stderr)
        self.assertFalse(json.loads(approved.stdout)["merge"])
        self.assertEqual(run(ROOT, req).returncode, 0)
        self.assertEqual([p.name for p in project.iterdir()], [".git"])


if __name__ == "__main__":
    unittest.main()
