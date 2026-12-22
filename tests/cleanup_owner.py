"""Cleanup must be verified by the checkout that prepared the merge."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from lifecycle import Host, REPO, RESULT, auto, git


class CleanupOwner(unittest.TestCase):
    def setUp(self):
        sandbox = tempfile.TemporaryDirectory()
        self.addCleanup(sandbox.cleanup)
        self.root = Path(sandbox.name)
        here = Path.cwd()
        self.addCleanup(os.chdir, here)
        os.chdir(self.root)
        git('init', '-q', '--bare', 'origin.git')
        git('clone', '-q', 'origin.git', 'checkout')
        self.checkout = self.root / 'checkout'
        os.chdir(self.checkout)
        git('switch', '-q', '-c', 'main')
        git('config', 'user.name', 'Fixture')
        git('config', 'user.email', 'fixture@example.invalid')
        git('commit', '-q', '--allow-empty', '-m', 'test: base')
        git('push', '-q', 'origin', 'main')
        git('branch', 'issue/7')
        git('push', '-q', 'origin', 'issue/7')
        self.head = git('rev-parse', 'HEAD')
        self.host = Host()
        self.host.pr['head']['sha'] = self.head
        self.host.branches['issue/7']['commit']['sha'] = self.head
        self.scope = dict(repo=REPO, issue=7, target='main', cleanup=True, released=True)
        origin = patch.object(auto, 'verify_origin')
        origin.start()
        self.addCleanup(origin.stop)

    def prepare(self, worktree):
        if worktree:
            task = self.checkout / 'task'
            git('worktree', 'add', '-q', str(task), 'issue/7')
            self.scope['worktree'] = str(task)
            os.chdir(task)
        else:
            git('switch', '-q', 'issue/7')
        auto.verify_checkout(self.scope, self.host.pr)
        os.chdir(self.checkout)
        if not worktree:
            git('switch', '-q', 'main')
        self.host.pr.update(merged=True, state='closed', merge_commit_sha=RESULT)

    def clean(self, before_write=lambda: None):
        return auto.cleanup(self.host, self.scope, self.host.pr, before_write)

    def test_reused_path_cannot_certify_cleanup(self):
        self.prepare(True)
        os.chdir(self.root)
        original = self.root / 'original'
        self.checkout.rename(original)
        git('clone', '-q', '-b', 'main', 'origin.git', 'checkout')
        os.chdir(self.checkout)
        with self.assertRaisesRegex(auto.Block, 'owner', msg='fresh clone certified original cleanup'):
            self.clean()
        self.assertEqual(git('ls-remote', '--refs', 'origin', 'refs/heads/issue/7').split()[0], self.head)
        os.chdir(self.root)
        self.checkout.rename(self.root / 'replacement')
        original.rename(self.checkout)
        os.chdir(self.checkout)
        self.assertTrue(Path('task').is_dir())
        self.clean()
        self.assertFalse(Path('task').exists())
        self.assertEqual(git('branch', '--list', 'issue/7'), '')
        self.assertEqual(self.clean()['local'], 'absent')

    def test_no_worktree_and_interrupted_cleanup(self):
        self.prepare(False)
        calls = 0

        def interrupt():
            nonlocal calls
            calls += 1
            if calls == 2:
                raise auto.Block('interrupted')

        with self.assertRaisesRegex(auto.Block, 'interrupted'):
            self.clean(interrupt)
        self.assertEqual(git('ls-remote', '--refs', 'origin', 'refs/heads/issue/7'), '')
        self.assertTrue(git('branch', '--list', 'issue/7'))
        os.chdir(self.root)
        git('clone', '-q', '-b', 'main', 'origin.git', 'other')
        os.chdir('other')
        with self.assertRaisesRegex(auto.Block, 'owner', msg='foreign clone certified partial cleanup'):
            self.clean()
        os.chdir(self.checkout)
        self.assertEqual(self.clean()['local'], 'removed')
        self.assertEqual(self.clean()['local'], 'absent')

    def test_legacy_missing_owner_stays_pending(self):
        self.host.pr.update(merged=True, state='closed', merge_commit_sha=RESULT)
        with self.assertRaisesRegex(auto.Block, 'owner', msg='legacy cleanup lacked ownership evidence'):
            self.clean()
        self.assertTrue(git('branch', '--list', 'issue/7'))


if __name__ == '__main__':
    unittest.main()
