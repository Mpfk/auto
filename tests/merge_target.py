"""Submission snapshots and exact integration results, without live services."""
import os
from pathlib import Path
import re
import sys
import tempfile
import unittest

if runtime := os.environ.get('AUTO_LIVE_BASE_RUNTIME'):
    sys.path.insert(0, runtime)
    import auto_work

import lifecycle
from lifecycle import auto, git, OTHER, RESULT, REPO, branch
from auto_host import GitHub

real_preflight = auto.preflight


class SnapshotHost(lifecycle.Host):
    repo = REPO
    check_hold_snapshot = GitHub.check_hold_snapshot

    def __init__(self, fault):
        super().__init__()
        self.fault = fault
        self.final_reads = 0

    def graph(self, query, **variables):
        if 'issue7:' not in query:
            return super().graph(query, **variables)
        if not self.pr['draft'] and any('auto/gate2/' in c['body'] for c in self.comments[7]):
            self.final_reads += 1
            # Gate 2 record itself precedes the final snapshot.
            if self.fault == 'move':
                self.branches['main']['commit']['sha'] = OTHER
            elif self.fault == 'hold':
                self.issue['labels'].append({'name': 'hold'})
        response = dict(nameWithOwner=REPO)
        for alias, kind, number in re.findall(r'(\w+): (issue|pullRequest)\(number:(\d+)\)', query):
            item = self.get(('issues/' if kind == 'issue' else 'pulls/') + number)
            labels = item['labels']
            node = dict(number=int(number), __typename='Issue' if kind == 'issue' else 'PullRequest',
                        state=item['state'].upper(), stateReason=None,
                        labels=dict(totalCount=len(labels), nodes=labels, pageInfo=dict(hasNextPage=False)))
            if kind == 'pullRequest' and 'headRefOid' in query:
                node.update(headRefOid=item['head']['sha'], baseRefOid=item['base']['sha'],
                            headRefName=item['head']['ref'], baseRefName=item['base']['ref'],
                            isDraft=item['draft'], isInMergeQueue=self.info['isInMergeQueue'])
                for side in ('head', 'base'):
                    name = item[side]['ref']
                    node[side + 'Ref'] = dict(name=name, target={'oid': self.branches[name]['commit']['sha']},
                                              repository={'nameWithOwner': REPO})
            response[alias] = node
        return {'repository': response}


class MergeTarget(unittest.TestCase):
    mock = lifecycle.Lifecycle.mock
    command = lifecycle.Lifecycle.command
    setUp = lifecycle.Lifecycle.setUp

    def test_final_snapshot_movement_and_hold(self):
        for queue in (False, True):
            for fault in ('move', 'hold', None):
                with self.subTest(queue=queue, fault=fault):
                    self.host = SnapshotHost(fault)
                    self.host.info['isMergeQueueEnabled'] = queue
                    # Arm only at the actual final hold read, after the final conditions query.
                    original = self.host.graph
                    armed = False
                    def graph(query, **variables):
                        nonlocal armed
                        if 'issue7:' not in query and 'mutation' not in query and any(
                                'auto/gate2/' in c['body'] for c in self.host.comments[7]):
                            armed = True
                        saved = self.host.fault
                        if not armed:
                            self.host.fault = None
                        try:
                            return original(query, **variables)
                        finally:
                            self.host.fault = saved
                    self.host.graph = graph
                    result = self.command()
                    submitted = any(path == 'pulls/8/merge' or 'enqueuePullRequest' in path
                                    for _, path, _ in self.host.writes)
                    self.assertEqual(submitted, fault is None,
                                     'FAIL: final hold snapshot permitted stale merge submission')

    def test_wrong_result_tree_or_parent_blocks_immediate_and_resume(self):
        for failure in ('tree', 'parent'):
            for lost in (False, True):
                with self.subTest(failure=failure, lost=lost):
                    self.host = lifecycle.Host()
                    original = self.host.write
                    def write(method, path, data=None):
                        try:
                            return original(method, path, data)
                        finally:
                            if path == 'pulls/8/merge':
                                if failure == 'tree':
                                    self.host.merge_commit['tree']['sha'] = OTHER
                                else:
                                    self.host.merge_commit['parents'][0]['sha'] = OTHER
                    self.host.write = write
                    if lost:
                        self.host.fail_after = 'pulls/8/merge'
                    self.command()
                    for action in ('status', 'finish'):
                        result = self.command(action)
                        self.assertTrue(result['blocked'], 'FAIL: mismatching merge result accepted')
                        self.assertFalse(result['cleanup_complete'])
                        self.assertEqual(self.host.issue['state'], 'open')
                        self.assertNotIn('status/done', lifecycle.labels(self.host.pr))
                    self.assertEqual(sum(p == 'pulls/8/merge' for _, p, _ in self.host.writes), 1)
        self.clean.assert_not_called()

    def test_queue_result_requires_same_tree(self):
        self.host.info['isMergeQueueEnabled'] = True
        self.assertEqual(self.command()['next'], 'await-merge')
        self.host.pr.update(state='closed', merged=True, merge_commit_sha=RESULT)
        self.host.branches['main']['commit']['sha'] = RESULT
        self.host.merge_commit = dict(sha=RESULT, tree={'sha': OTHER}, parents=[{'sha': OTHER}])
        self.assertTrue(self.command('status')['blocked'], 'FAIL: queued merge with wrong tree accepted')
        self.assertTrue(self.command()['blocked'])
        self.assertEqual(self.host.issue['state'], 'open')
        self.clean.assert_not_called()

    def test_real_squash_and_preflight(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        cwd = Path.cwd()
        os.chdir(root)
        self.addCleanup(os.chdir, cwd)
        git('init', '-q', '--bare', 'origin.git')
        git('init', '-qb', 'main', 'publisher')
        os.chdir(root / 'publisher')
        git('config', 'user.name', 'Fixture')
        git('config', 'user.email', 'fixture@example.invalid')
        git('remote', 'add', 'origin', str(root / 'origin.git'))
        Path('workflow.conf').write_text('TEST_CMD="bash tests/unit.sh"\nTDD_REPLAY=required\n')
        Path('src').mkdir()
        Path('tests').mkdir()
        Path('src/topic').write_text('before\n')
        Path('tests/unit.sh').write_text('true\n')
        git('add', '.')
        git('commit', '-qm', 'chore: initialize product')
        old = git('rev-parse', 'HEAD')
        git('push', '-q', 'origin', 'main')
        git('switch', '-qc', 'issue/7')
        Path('tests/unit.sh').write_text('test "$(cat src/topic)" = after || { echo "FAIL: topic unchanged"; exit 1; }\n')
        git('add', 'tests')
        git('commit', '-qm', 'test: reproduce topic bug', '-m',
            'Auto-Red: tests/unit.sh | FAIL: topic unchanged')
        Path('src/topic').write_text('after\n')
        git('add', 'src')
        git('commit', '-qm', 'fix: update topic')
        head = git('rev-parse', 'HEAD')
        git('push', '-q', 'origin', 'issue/7')
        os.chdir(root)
        git('clone', '-q', '-b', 'issue/7', 'origin.git', 'worker')
        os.chdir(root / 'publisher')
        git('switch', '-qc', 'issue/9', old)
        Path('src/sibling').write_text('first\n')
        git('add', 'src')
        git('commit', '-qm', 'feat: sibling first')
        Path('src/sibling').write_text('second\n')
        git('add', 'src')
        git('commit', '-qm', 'feat: sibling second')
        sibling = git('rev-parse', 'HEAD')
        git('switch', '-q', 'main')
        git('merge', '--squash', 'issue/9')
        git('commit', '-qm', 'feat: squash sibling')
        live = git('rev-parse', 'HEAD')
        self.assertNotEqual(live, sibling)
        self.assertEqual(git('rev-parse', live + '^'), old)
        git('push', '-q', 'origin', 'main')
        tree = git('merge-tree', '--write-tree', live, head)
        merged = git('commit-tree', tree, '-p', live, '-m', 'fix: squash topic')
        self.host.pr = lifecycle.pull(head, old)
        self.host.branches.update(main=branch('main', live))
        self.host.branches['issue/7'] = branch('issue/7', head)
        self.host.info.update(headRefOid=head, baseRefOid=old)
        self.host.approval['commit_id'] = head
        original_get, original_write = self.host.get, self.host.write
        def get(path):
            if path.startswith('compare/'):
                left, right = path[8:].split('...')
                ancestor = git('-C', str(root / 'publisher'), 'merge-base', left, right)
                return dict(status='identical' if left == right else 'ahead' if ancestor == left else 'diverged',
                            merge_base_commit={'sha': ancestor})
            if path == 'git/commits/' + merged:
                fields = git('-C', str(root / 'publisher'), 'show', '-s', '--format=%H %T %P', merged).split()
                return dict(sha=fields[0], tree={'sha': fields[1]}, parents=[{'sha': p} for p in fields[2:]])
            return original_get(path)
        def write(method, path, data=None):
            result = original_write(method, path, data)
            if path == 'pulls/8/merge':
                self.host.pr['merge_commit_sha'] = merged
                self.host.branches['main']['commit']['sha'] = merged
            return result
        self.host.get, self.host.write = get, write
        # Restore the real implementations patched by the shared fixture.
        from auto_refs import verify_checkout
        self.local.side_effect = verify_checkout
        self.validate.side_effect = real_preflight
        self.scope['paths'] = ['src/topic', 'tests/unit.sh']

        def cleanup(*args):
            self.host.branches.pop('issue/7')
            return self.clean.return_value
        self.clean.side_effect = cleanup
        os.chdir(root / 'worker')
        result = self.command()
        self.assertTrue(result['cleanup_complete'], result)
        self.assertEqual(result['validation']['tested_tree'], tree)
        self.assertEqual(result['validation']['base'], live)
        self.assertEqual(git('rev-parse', 'FETCH_HEAD'), live)
        self.assertEqual(git('rev-parse', 'HEAD'), head)
        self.assertTrue(self.command()['cleanup_complete'])
        self.assertEqual(sum(p == 'pulls/8/merge' for _, p, _ in self.host.writes), 1)
        self.assertEqual(self.host.parent['state'], 'open')


if __name__ == '__main__':
    unittest.main()
