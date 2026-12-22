"""A sibling advances main while the remaining PR snapshot lags."""
import copy
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

if runtime := os.environ.get('AUTO_LIVE_BASE_RUNTIME'):
    sys.path.insert(0, runtime)
    import auto_work  # Load the exported runtime before the shared fixture.

import lifecycle
from lifecycle import auto, branch, git, REPO


class LiveBase(unittest.TestCase):
    mock = lifecycle.Lifecycle.mock
    command = lifecycle.Lifecycle.command

    def setUp(self):
        lifecycle.Lifecycle.setUp(self)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        cwd = Path.cwd()
        os.chdir(tmp.name)
        self.addCleanup(os.chdir, cwd)
        git('init', '-q', '-b', 'main')
        git('config', 'user.name', 'Fixture')
        git('config', 'user.email', 'fixture@example.invalid')
        git('commit', '--allow-empty', '-qm', 'original target')
        self.old = git('rev-parse', 'HEAD')
        git('switch', '-qc', 'issue/7')
        Path('shortcuts').write_text('topic')
        git('add', 'shortcuts')
        git('commit', '-qm', 'child seven')
        self.head = git('rev-parse', 'HEAD')
        git('switch', '-qc', 'issue/9', self.old)
        Path('docs').write_text('sibling')
        git('add', 'docs')
        git('commit', '-qm', 'child nine')
        self.live = git('rev-parse', 'HEAD')
        git('switch', '-q', 'main')
        git('merge', '--ff-only', 'issue/9')
        self.host.pr = lifecycle.pull(self.head, self.old)
        self.host.branches.update(main=branch('main', self.live))
        self.host.branches['issue/7'] = branch('issue/7', self.head)
        self.host.info.update(headRefOid=self.head, baseRefOid=self.old)
        self.host.approval['commit_id'] = self.head
        sibling = lifecycle.pull(self.live, self.old)
        sibling.update(number=10, state='closed', merged=True, body='Closes #9\n\nPart of #4')
        sibling['head']['ref'] = 'issue/9'
        self.host.extra.append(sibling)
        original = self.host.get

        def get(path):
            if path.startswith('compare/') and not self.host.pr['merged']:
                left, right = path[8:].split('...')
                ancestor = git('merge-base', left, right)
                return dict(status='ahead' if ancestor == left else 'diverged',
                            merge_base_commit={'sha': ancestor})
            return original(path)

        self.host.get = get
        self.host.merge_tree = git('merge-tree', '--write-tree', self.live, self.head)
        self.proof.update(head=self.head, base=self.live)
        self.validate.side_effect = self.validate_live

    def validate_live(self, scope, pr, base=None):
        actual = base if base is not None else pr['base']['sha']
        return {**self.proof, 'base': actual, 'tested_tree': git('merge-tree', '--write-tree', actual, pr['head']['sha'])}

    def test_sibling_merge_revalidates(self):
        result = self.command()
        self.assertTrue(result['merged'], 'FAIL: clean lagging sibling PR did not merge')
        self.assertEqual(result['validation']['base'], self.live)
        self.assertEqual(result['base'], self.live)
        self.assertEqual(self.host.pr['base']['sha'], self.old)
        self.assertEqual(self.host.parent['state'], 'open')
        self.assertTrue(result['cleanup_complete'])
        self.assertTrue(any(self.live in c['body'] for c in self.host.comments[7]
                            if 'auto/gate2/' in c['body']))
        self.command()
        self.assertEqual(sum(p == 'pulls/8/merge' for _, p, _ in self.host.writes), 1)

    def test_divergent_snapshot_blocks(self):
        self.host.pr['base']['sha'] = self.head
        self.host.info['baseRefOid'] = self.head
        self.assertTrue(self.command()['blocked'])
        self.validate.assert_not_called()
        self.assertFalse(self.host.pr['merged'])

    def test_target_missing_or_disagrees(self):
        for value in (None, {'target': {'oid': self.old}}):
            self.host.info['baseRef'] = value
            self.assertTrue(self.command()['blocked'])
            self.validate.assert_not_called()
        self.assertFalse(self.host.pr['merged'])

    def test_competing_push_after_validation(self):
        def validate(*args):
            proof = self.validate_live(*args)
            self.host.branches['main']['commit']['sha'] = self.head
            return proof
        self.validate.side_effect = validate
        self.assertTrue(self.command()['blocked'])
        self.assertFalse(self.host.pr['merged'])

    def test_active_hold(self):
        self.host.parent['labels'].append({'name': 'hold'})
        self.assertTrue(self.command()['blocked'])
        self.assertFalse(self.host.writes)
        self.validate.assert_not_called()

    def test_strict_protection(self):
        self.host.info['mergeStateStatus'] = 'BEHIND'
        result = self.command()
        self.assertIn('gh pr update-branch 8 --repo ' + REPO, result['blocked'])
        self.assertFalse(self.host.pr['merged'])

    def test_queue(self):
        self.host.info['isMergeQueueEnabled'] = True
        for _ in range(2):
            self.assertEqual(self.command()['next'], 'await-merge')
        admissions = [data for _, path, data in self.host.writes if 'enqueuePullRequest' in path]
        self.assertEqual(len(admissions), 1)
        self.assertEqual(admissions[0]['head'], self.head)
        self.assertEqual(self.host.issue['state'], 'open')


if __name__ == '__main__':
    unittest.main()
