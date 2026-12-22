"""Protected branch update guidance and validation of a replacement topic head."""
import unittest
from pathlib import Path

import live_base
from lifecycle import REPO, git


class ProtectedUpdate(unittest.TestCase):
    mock = live_base.LiveBase.mock
    command = live_base.LiveBase.command
    setUp = live_base.LiveBase.setUp
    validate_live = live_base.LiveBase.validate_live

    def authorize(self, mode):
        self.scope.update(shared=False, protected_update=mode)
        self.scope['grant']['rewrite'] = True

    def behind(self):
        self.host.info['mergeStateStatus'] = 'BEHIND'
        # Gate 1 is already recorded by the coordinator.
        self.command('start')
        count = len(self.host.writes)
        result = self.command()
        self.assertEqual(len(self.host.writes), count, 'unexpected hosted mutation on BEHIND')
        self.assertFalse(self.host.pr['merged'])
        self.validate.assert_not_called()
        return result['blocked']

    def test_hosted_rebase_requires_explicit_policy_and_authority(self):
        self.authorize('hosted-rebase')
        reason = self.behind()
        self.assertIn(f'gh pr update-branch 8 --repo {REPO} --rebase', reason,
                      'FAIL: authorized protected update must use rebase')
        self.assertIn(self.live, reason)
        self.assertIn(self.head, reason)
        self.assertIn('independent review', reason)

    def test_signed_local_uses_pinned_base_and_lease(self):
        self.authorize('signed-local')
        reason = self.behind()
        self.assertIn(f'git rebase --gpg-sign {self.live}', reason)
        self.assertIn(f'--force-with-lease=refs/heads/issue/7:{self.head}', reason)
        self.assertNotIn(f'gh pr update-branch 8 --repo {REPO} --rebase', reason)

    def test_unauthorized_or_shared_or_protected_topic_blocks_rewrite(self):
        self.authorize('hosted-rebase')
        for mode, grant, shared, protected in (
                ('hosted-rebase', False, False, False),
                (None, True, False, False),
                ('hosted-rebase', True, True, False),
                ('hosted-rebase', True, None, False),
                ('hosted-rebase', True, False, True)):
            with self.subTest(mode=mode, grant=grant, shared=shared, protected=protected):
                self.scope.update(protected_update=mode, shared=shared)
                self.scope['grant']['rewrite'] = grant
                self.host.branches['issue/7']['protected'] = protected
                self.host.info['mergeStateStatus'] = 'BEHIND'
                reason = self.command()['blocked']
                self.assertNotIn('--rebase', reason)
                self.assertNotIn('--force-with-lease', reason)
                self.assertFalse(self.host.pr['merged'])

    def test_competing_topic_push_blocks_guidance(self):
        self.authorize('hosted-rebase')
        self.host.info['mergeStateStatus'] = 'BEHIND'
        self.host.branches['issue/7']['commit']['sha'] = self.live
        reason = self.command()['blocked']
        self.assertIn('changed', reason)
        self.assertNotIn('--rebase', reason)
        self.assertFalse(self.host.pr['merged'])

    def test_dependent_pr_blocks_rewrite(self):
        self.authorize('signed-local')
        self.host.info['mergeStateStatus'] = 'BEHIND'
        dependent = live_base.lifecycle.pull(self.live, self.head)
        dependent['number'] = 12
        dependent['head']['ref'] = 'issue/12'
        dependent['base']['ref'] = 'issue/7'
        self.host.extra.append(dependent)
        self.assertNotIn('--force-with-lease', self.command()['blocked'])
        self.assertFalse(self.host.pr['merged'])

    def test_changed_head_requires_fresh_validation_and_review(self):
        self.authorize('signed-local')
        self.behind()
        # Simulate the resulting tree on main in the private fixture. No rewrite or push.
        Path('shortcuts').write_text('topic')
        git('add', 'shortcuts')
        git('commit', '-qm', 'feat(ui): add shortcuts')
        new_head = git('rev-parse', 'HEAD')
        self.host.pr['head']['sha'] = new_head
        self.host.pr['base']['sha'] = self.live
        self.host.branches['issue/7']['commit']['sha'] = new_head
        self.host.info.update(headRefOid=new_head, baseRefOid=self.live, mergeStateStatus='CLEAN')
        stale = self.command()
        self.assertIn('stale validation', stale['blocked'])
        self.assertFalse(self.host.pr['merged'])
        self.proof.update(head=new_head, tested_tree=new_head)
        stale = self.command()
        self.assertIn('current-head review', stale['blocked'])
        self.assertFalse(self.host.pr['merged'])
        self.host.approval['commit_id'] = new_head
        result = self.command()
        self.assertTrue(result['cleanup_complete'], result)
        self.assertEqual(result['validation']['head'], new_head)
        self.assertEqual(self.host.parent['state'], 'open')
        merges = [data for _, path, data in self.host.writes if path == 'pulls/8/merge']
        self.assertEqual([m['sha'] for m in merges], [new_head])


if __name__ == '__main__':
    unittest.main()
