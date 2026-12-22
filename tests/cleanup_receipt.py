"""Exercise hosted cleanup ownership and receipts with real isolated clones."""
import copy
import hashlib
import os
import unittest
from unittest.mock import patch

import cleanup_owner
from lifecycle import REPO, RESULT, auto, git
import auto_refs


class CleanupReceipt(unittest.TestCase):
    def setUp(self):
        cleanup_owner.CleanupOwner.setUp(self)
        self.scope.update(schema=auto.SCHEMA, parent=4, intent='implement', merge=True,
                          requester='owner', writer='author', title=self.host.issue['title'],
                          plan={key: 'verified ' + key for key in auto.SECTIONS},
                          grant=dict(repo=REPO, requester='owner', implement=True, merge=True),
                          reviewers=['peer'])
        self.host.pr['base']['sha'] = self.head
        self.host.branches['main']['commit']['sha'] = self.head
        self.host.info.update(headRefOid=self.head, baseRefOid=self.head)
        self.host.approval['commit_id'] = self.head
        self.host.merge_tree = self.head
        proof = dict(schema='auto.validation/v1', repo=REPO, issue=7, pr=8, head=self.head,
                     base=self.head, missing=[], required=['unit'], preflight='PASS',
                     overall='PASS', errors=[], policy='trusted', tested_tree=self.head, coverage='complete')
        preflight = patch.object(auto, 'preflight', return_value=proof)
        preflight.start()
        self.addCleanup(preflight.stop)
        git('switch', '-q', 'issue/7')

    def command(self, action='finish'):
        return auto.Work(copy.deepcopy(self.scope), self.host).run(action)

    def replace_checkout(self):
        os.chdir(self.root)
        self.checkout.rename(self.root / 'original')
        git('clone', '-q', '-b', 'main', 'origin.git', 'checkout')
        os.chdir(self.checkout)
        git('switch', '-q', '-c', 'issue/7', 'origin/issue/7')

    def restore_checkout(self):
        os.chdir(self.root)
        self.checkout.rename(self.root / 'replacement')
        (self.root / 'original').rename(self.checkout)
        os.chdir(self.checkout)

    def test_gate_binding_cannot_be_replaced_on_same_head(self):
        token = auto.verify_checkout(self.scope, self.host.pr)
        original_write = self.host.write

        def interrupt(method, path, data=None):
            if path == 'pulls/8/merge':
                raise auto.Block('interrupted before merge')
            return original_write(method, path, data)

        with patch.object(self.host, 'write', side_effect=interrupt):
            self.assertTrue(self.command()['blocked'])
        gate = next(c for c in self.host.comments[7] if 'auto/gate2/' in c['body'])
        body = gate['body']
        self.replace_checkout()
        alternate = auto.verify_checkout(self.scope, self.host.pr)
        self.assertNotEqual(token, alternate)
        result = self.command()
        self.assertFalse(result['merged'], 'independent clone replaced Gate 2 owner')
        self.assertTrue(result['blocked'])
        self.assertTrue(self.host.pr['draft'])
        self.assertEqual(gate['body'], body)
        self.assertIn(hashlib.sha256(token.encode()).hexdigest(), body)
        self.assertNotIn(token, body)
        self.assertNotIn(str(self.checkout), body)

    def test_partial_cleanup_and_verified_receipt_across_clones(self):
        self.replace_checkout()
        alternate = auto.verify_checkout(self.scope, self.host.pr)
        git('switch', '-q', 'main')
        self.restore_checkout()
        token = auto.verify_checkout(self.scope, self.host.pr)
        self.assertNotEqual(token, alternate)
        self.host.fail_after = 'pulls/8/merge'
        self.assertTrue(self.command()['blocked'])
        git('switch', '-q', 'main')
        real_git = auto_refs.git

        def interrupt(*args):
            if args[0] == 'update-ref':
                raise auto.Block('interrupted local removal')
            return real_git(*args)

        with patch.object(auto_refs, 'git', side_effect=interrupt):
            pending = self.command()
        self.assertFalse(pending['cleanup_complete'])
        self.assertEqual(git('ls-remote', '--refs', 'origin', 'refs/heads/issue/7'), '')
        self.host.branches.pop('issue/7')
        os.chdir(self.root / 'replacement')
        foreign = self.command()
        self.assertFalse(foreign['cleanup_complete'], 'independent clone certified foreign cleanup')
        self.assertTrue(foreign['blocked'])
        self.assertTrue(git('branch', '--list', 'issue/7'))
        os.chdir(self.checkout)
        self.assertTrue(self.command()['cleanup_complete'])
        self.assertFalse(git('branch', '--list', 'issue/7'))
        os.chdir(self.root / 'replacement')
        writes = len(self.host.writes)
        self.assertTrue(self.command('status')['cleanup_complete'])
        self.assertTrue(self.command()['cleanup_complete'])
        self.assertEqual(len(self.host.writes), writes)
        self.assertEqual(sum(path == 'pulls/8/merge' for _, path, _ in self.host.writes), 1)

    def test_legacy_complete_cannot_certify_or_delete(self):
        auto.verify_checkout(self.scope, self.host.pr)
        git('switch', '-q', 'main')
        self.host.pr.update(merged=True, state='closed', merge_commit_sha=RESULT)
        self.host.issue['state'] = 'closed'
        for item in (self.host.issue, self.host.pr):
            item['labels'] = [{'name': 'status/done'}]
        self.host.branches.pop('issue/7')
        gate = auto.Work(self.scope, self.host)
        gate.record(7, 'gate2', 'Legacy gate.\n' + gate.binding(self.host.pr))
        gate.record(7, 'cleanup-8-' + self.head, 'Complete.')
        self.assertFalse(self.command('status')['cleanup_complete'], 'legacy Complete certified cleanup')
        self.assertFalse(self.command()['cleanup_complete'])
        self.assertTrue(git('branch', '--list', 'issue/7'))
        self.assertTrue(git('ls-remote', '--refs', 'origin', 'refs/heads/issue/7'))


if __name__ == '__main__':
    unittest.main()
