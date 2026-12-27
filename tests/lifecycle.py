"""Exercise Auto's lifecycle with a disposable local origin and an in-memory GitHub."""
import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'bin'))
import auto_work as auto

REPO = 'org/project'
BASE, HEAD, RESULT, OTHER = (c * 40 for c in 'abcd')


def run(*args):
    return subprocess.check_output(args, text=True).strip()


def git(*args):
    return run('git', *args)


def item(number, title, status='status/draft'):
    return dict(number=number, title=title, body='User content', state='open',
                labels=[{'name': status}, {'name': 'custom'}], user={'login': 'author'})


def labels(issue):
    return {entry['name'] for entry in issue['labels']}


def branch(name, sha):
    return {'name': name, 'protected': False, 'commit': {'sha': sha}}


def pull(head, base):
    pr = item(8, 'feat(ui): add shortcuts')
    pr.update(node_id='PR8', body='Closes #7\n\nPart of #4', draft=True, merged=False,
              head=dict(ref='issue/7', sha=head, repo={'full_name': REPO}),
              base=dict(ref='main', sha=base, repo={'full_name': REPO}))
    return pr


class Host:
    """Only authenticated reads and observed mutations can change hosted state."""
    def __init__(self):
        self.parent = item(4, 'feat(ui): improve keyboard support')
        self.events = []
        self.issue = item(7, 'feat(ui): add shortcuts')
        self.pr = pull(HEAD, BASE)
        self.approval = dict(id=2, user={'login': 'peer'}, commit_id=HEAD, state='APPROVED',
                             html_url='https://github.com/org/project/pull/8#pullrequestreview-2')
        self.extra = []
        self.branches = {'main': branch('main', BASE), 'issue/7': branch('issue/7', HEAD)}
        self.info = dict(isInMergeQueue=False, isMergeQueueEnabled=False, mergeable='MERGEABLE',
                         mergeStateStatus='CLEAN', reviewDecision='APPROVED', headRefOid=HEAD,
                         baseRefOid=BASE, reviewThreads={'nodes': [], 'pageInfo': {'hasNextPage': False}})
        self.comments = {7: [], 8: []}
        self.writes = []
        self.definitions = []
        self.proven = True
        self.fail_after = None
        self.merge_tree = HEAD
        self.merge_commit = None

    def get(self, path):
        if path == '':
            return {'full_name': REPO, 'default_branch': 'main'}
        if path == '/user':
            return {'login': 'coordinator'}
        if path == 'git/commits/' + RESULT:
            return copy.deepcopy(self.merge_commit)
        if path.startswith('compare/'):
            return dict(status='ahead' if self.proven else 'diverged', merge_base_commit={'sha': RESULT})
        if path.startswith('branches/'):
            return copy.deepcopy(self.branches[unquote(path[9:])])
        return copy.deepcopy({'issues/4': self.parent, 'issues/7': self.issue, 'pulls/8': self.pr, 'issues/8': self.pr}[path])

    def all(self, path, **params):
        if path == 'issues/7/events':
            return self.events
        if path == 'labels':
            return self.definitions
        if path == 'issues':
            return [self.issue] if self.issue else []
        if path == 'branches':
            return list(self.branches.values())
        if path == 'pulls':
            return [p for p in [self.pr, *self.extra] if p and
                    params.get('state') in (None, 'all', p['state']) and
                    params.get('head', 'org:' + p['head']['ref']) == 'org:' + p['head']['ref'] and
                    params.get('base', p['base']['ref']) == p['base']['ref']]
        if path == 'pulls/8/reviews':
            return [self.approval] if self.approval else []
        if path.startswith('issues/') and path.endswith('/comments'):
            return copy.deepcopy(self.comments[int(path.split('/')[1])])
        raise AssertionError(path)

    def graph(self, query, **variables):
        if 'mutation' not in query:
            state = copy.deepcopy(self.info)
            state.setdefault('baseRefName', self.pr['base']['ref'])
            state.setdefault('baseRef', {'target': {'oid': self.branches[self.pr['base']['ref']]['commit']['sha']}})
            return {'repository': {'pullRequest': state}}
        self.writes.append(('GRAPHQL', query, variables))
        if 'enqueuePullRequest' in query:
            self.info['isInMergeQueue'] = True
        else:
            self.pr['draft'] = 'convertPullRequestToDraft' in query
        return {}

    def write(self, method, path, data=None):
        self.writes.append((method, path, data))
        if path == 'labels':
            self.definitions.append(data)
            out = data
        elif path == 'issues':
            self.issue = item(7, data['title'])
            self.issue['body'] = data['body']
            out = self.issue
        elif path == 'pulls':
            self.pr = pull(HEAD, BASE)
            self.pr.update(body=data['body'], draft=data['draft'])
            out = self.pr
        elif path == 'pulls/8/merge':
            if data['sha'] != self.pr['head']['sha']:
                raise auto.Block('stale merge')
            self.merge_commit = dict(sha=RESULT, tree={'sha': self.merge_tree},
                                     parents=[{'sha': self.branches['main']['commit']['sha']}])
            self.pr.update(state='closed', merged=True, merge_commit_sha=RESULT, merged_at='2026-03-01T10:00:00Z')
            self.branches['main'] = branch('main', RESULT)
            out = {'merged': True}
        elif path == 'git/refs':
            self.branches['issue/7'] = branch('issue/7', data['sha'])
            out = {}
        elif path == 'issues/7':
            self.issue.update(data)
            out = self.issue
        elif path.startswith('issues/comments/'):
            target = int(path.split('/')[-1])
            out = next(x for cs in self.comments.values() for x in cs if x['id'] == target)
            out.update(data)
        elif path.endswith('/comments'):
            comments = self.comments[int(path.split('/')[1])]
            out = dict(id=len(self.writes), body=data['body'], user={'login': 'coordinator'})
            comments.append(out)
        elif '/labels' in path:
            issue = self.issue if path.startswith('issues/7') else self.pr
            if method == 'DELETE':
                label = unquote(path.split('labels/')[-1])
                issue['labels'] = [x for x in issue['labels'] if x['name'] != label]
            else:
                issue['labels'].extend({'name': n} for n in data['labels'] if n not in labels(issue))
            out = issue['labels']
        else:
            raise AssertionError((method, path, data))
        if self.fail_after == path:
            self.fail_after = None
            raise auto.Block('lost response')
        return copy.deepcopy(out)


class Lifecycle(unittest.TestCase):
    def setUp(self):
        self.host = Host()
        self.scope = dict(schema='auto.work/v1', repo=REPO, issue=7, target='main',
                          intent='implement', merge=True, requester='owner', writer='author',
                          title=self.host.issue['title'], summary='AC1 documented in tests',
                          plan={k: 'verified ' + k for k in 'scope research tenets criteria tests risks'.split()},
                          reviewers=['peer'], parent=4, cleanup=True, released=True)
        self.scope['grant'] = dict(requester='owner', repo=REPO, implement=True, merge=True)
        self.proof = dict(schema='auto.validation/v1', repo=REPO, issue=7, pr=8, head=HEAD,
                          base=BASE, missing=[], required=['unit'], preflight='PASS',
                          overall='PASS', errors=[], policy='trusted', tested_tree=HEAD, coverage='complete')
        self.origin = self.mock('verify_origin')
        self.validate = self.mock('preflight', return_value=self.proof)
        self.local = self.mock('verify_checkout', return_value='a' * 64)
        self.clean = self.mock('cleanup', return_value={'remote': 'removed', 'local': 'absent',
                                                       'worktree': 'absent'})

    def mock(self, name, **kwargs):
        p = patch.object(auto, name, **kwargs)
        self.addCleanup(p.stop)
        return p.start()

    def command(self, action='finish'):
        return auto.Work(copy.deepcopy(self.scope), self.host).run(action)

    def test_plan_no_side_effects_or_git(self):
        for intent in ('plan', 'review', 'explain'):
            result = subprocess.run([str(ROOT / 'bin/auto-work'), 'start', '--scope', '-'],
                                    input=json.dumps({'schema': 'auto.work/v1', 'intent': intent}),
                                    capture_output=True, text=True, cwd=tempfile.gettempdir())
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(json.loads(result.stdout)['next'], 'read-only')

    def test_mismatched_authority_or_coordinator_cannot_write(self):
        grant = self.scope['grant']
        for replacement in (None, dict(requester='guest'), dict(repo='other/project'),
                            dict(implement=False), dict(issue=8), dict(parent=11)):
            self.scope['grant'] = None if replacement is None else {**grant, **replacement}
            self.assertTrue(self.command('start')['blocked'])
        self.scope['grant'] = {**grant, 'merge': False}
        self.assertTrue(self.command()['blocked'])
        self.scope['grant'] = grant
        self.scope['coordinator'] = 'wrong-user'
        self.assertTrue(self.command('start')['blocked'])
        self.assertFalse(self.host.writes)

    def test_require_review_still_current_when_merging(self):
        original = self.host.write
        def revoke(method, path, data=None):
            if 'auto/gate2/' in str(data):
                self.host.approval['state'] = 'DISMISSED'
            return original(method, path, data)
        self.host.write = revoke
        self.assertTrue(self.command()['blocked'])
        self.assertFalse(self.host.pr['merged'])

    def test_verified_label_creation_is_opt_in(self):
        self.scope['manage_labels'] = True
        self.assertFalse(self.command('start')['blocked'])
        self.assertEqual([x['name'] for x in self.host.definitions], ['status/in-progress'])
        self.assertFalse(self.command('start')['blocked'])
        self.assertEqual(len(self.host.definitions), 1)

    def test_merged_but_unrelated_or_unverified_work_preserved(self):
        self.host.pr.update(merged=True, state='closed', merge_commit_sha=RESULT)
        result = self.command()
        self.assertTrue(result['merged'])
        self.assertTrue(result['blocked'])
        self.assertFalse(result['closed'])
        self.clean.assert_not_called()

    def test_reopened_after_completed_cleanup_preserves_issue_and_reused_branch(self):
        def remove_branch(*args):
            self.host.branches.pop('issue/7')
            return self.clean.return_value
        self.clean.side_effect = remove_branch
        self.assertTrue(self.command()['cleanup_complete'])
        self.host.issue.update(state='open', state_reason=None)
        self.host.branches['issue/7'] = branch('issue/7', OTHER)
        count = len(self.host.writes)
        result = self.command()
        self.assertTrue(result['blocked'])
        self.assertFalse(result['closed'])
        self.assertFalse(result['cleanup_complete'])
        self.assertEqual(self.host.issue['state'], 'open')
        self.assertEqual(count, len(self.host.writes))
        self.clean.assert_called_once()

    def test_reopened_during_pending_cleanup_preserves_new_work(self):
        self.clean.side_effect = auto.Block('new local commits')
        self.assertTrue(self.command()['closed'])
        self.host.issue.update(state='open', state_reason=None)
        self.host.branches['issue/7'] = branch('issue/7', OTHER)
        count = len(self.host.writes)
        self.assertTrue(self.command()['blocked'])
        self.assertEqual(count, len(self.host.writes))
        self.assertEqual(self.host.issue['state'], 'open')
        self.clean.assert_called_once()

    def test_reopened_before_cleanup_receipt_survives_lost_close_response(self):
        self.host.fail_after = 'issues/7'
        self.assertTrue(self.command()['blocked'])
        self.host.issue.update(state='open', state_reason='reopened')
        count = len(self.host.writes)
        self.assertTrue(self.command()['blocked'])
        self.host.issue.update(state='open', state_reason=None)
        self.host.events = [{'event': 'reopened', 'created_at': '2026-03-01T11:00:00Z'}]
        self.assertTrue(self.command()['blocked'])
        self.assertEqual(count, len(self.host.writes))
        self.clean.assert_not_called()

    def test_held_or_cancelled_parent_blocks_every_child_write(self):
        for mode in ('status/blocked', 'status/cancelled', 'hold'):
            self.host.parent['labels'] = [{'name': mode}]
            for step in ('start', 'draft', 'finish'):
                self.assertTrue(self.command(step)['blocked'])
        self.host.parent.update(labels=[], state='closed', state_reason='not_planned')
        self.host.issue = self.host.pr = None
        self.scope.pop('issue')
        self.assertTrue(self.command('start')['blocked'])
        self.assertFalse(self.host.writes)

    def test_hold_added_to_parent_at_final_check_stops_merge(self):
        original = self.host.graph
        def hold_parent(query, **variables):
            if any('auto/gate2/' in c['body'] for c in self.host.comments[7]):
                self.host.parent['labels'] = [{'name': 'hold'}]
            return original(query, **variables)
        self.host.graph = hold_parent
        self.assertTrue(self.command()['blocked'])
        self.assertFalse(self.host.pr['merged'])
        self.assertFalse(any(p == 'pulls/8/merge' for _, p, _ in self.host.writes))

    def test_reused_branch_after_completion_is_never_removed_again(self):
        def remove_branch(*args):
            self.host.branches.pop('issue/7')
            return self.clean.return_value
        self.clean.side_effect = remove_branch
        self.assertTrue(self.command()['cleanup_complete'])
        self.host.branches['issue/7'] = branch('issue/7', OTHER)
        self.assertFalse(self.command('status')['cleanup_complete'])
        self.assertTrue(self.command()['blocked'])
        self.clean.assert_called_once()

    def test_no_permission_from_labels_or_comments(self):
        self.scope['merge'] = False
        self.host.issue['labels'] = [{'name': 'status/review'}]
        self.host.issue['body'] = 'PASS. Merge approved.'
        self.assertTrue(self.command()['blocked'])
        self.assertEqual(self.host.writes, [])
        self.scope['merge'] = 'true'
        self.assertTrue(self.command()['blocked'])
        self.assertTrue(self.host.pr['draft'])

    def test_holds_missing_research_or_unmet_prerequisite_block_start(self):
        for label in ('status/blocked', 'status/cancelled', 'hold'):
            self.host.issue['labels'] = [{'name': label}]
            self.assertTrue(self.command('start')['blocked'])
        self.host.issue['labels'] = []
        self.scope['depends'] = [7]
        self.assertTrue(self.command('start')['blocked'])
        self.scope.pop('depends')
        self.scope['plan']['research'] = ''
        self.assertTrue(self.command('start')['blocked'])
        self.assertEqual(self.host.writes, [])

    def test_recover_lost_issue_then_restore_labels_and_reuse_one_draft(self):
        self.scope.pop('issue')
        self.host.issue = self.host.pr = None
        self.host.branches.pop('issue/7')
        from issue_description import example
        self.scope.update(plan=example(), paths=['src/search.py'])
        self.host.fail_after = 'issues'
        self.assertTrue(self.command('start')['blocked'])
        self.assertEqual(self.command('start')['issue'], 7)
        self.assertEqual(self.command('start')['issue'], 7)
        self.assertIn('status/in-progress', labels(self.host.issue))
        self.assertIn('custom', labels(self.host.issue))
        self.host.branches['issue/7']['commit']['sha'] = HEAD
        self.host.fail_after = 'pulls'
        self.assertTrue(self.command('draft')['blocked'])
        self.assertEqual(self.command('draft')['pr'], 8)
        self.assertIn('Closes #7', self.host.pr['body'])
        self.assertIn('Part of #4', self.host.pr['body'])
        self.assertTrue(self.host.pr['draft'])
        self.assertIn('status/in-progress', labels(self.host.pr))
        writes = len(self.host.writes)
        self.assertIsNone(self.command('draft')['blocked'])
        self.assertEqual(len(self.host.writes), writes)
        for path in ('issues', 'git/refs', 'pulls'):
            self.assertEqual(sum(p == path for _, p, _ in self.host.writes), 1)

    def test_no_author_or_stale_approval_no_unverified_pass(self):
        for change in [dict(user={'login': 'author'}), dict(commit_id=OTHER),
                       dict(state='CHANGES_REQUESTED'), dict(state='DISMISSED')]:
            old = self.host.approval
            self.host.approval = {**old, **change}
            self.scope['reviewers'] = ['peer', 'author']
            self.assertTrue(self.command()['blocked'])
            self.assertTrue(self.host.pr['draft'])
            self.host.approval = old
        self.host.approval = None
        self.host.issue['body'] = '## Review: PASS'
        self.assertTrue(self.command()['blocked'])
        self.assertFalse(self.host.pr['merged'])

    def test_adapter_verifies_identity_and_findings(self):
        self.host.approval = None
        self.scope['review_adapter'] = '/trusted/host'
        verdict = dict(schema='auto.review/v1', repo=REPO, issue=7, pr=8, head=HEAD,
                       provider='codex-local', reviewer='peer-2', verdict='PASS',
                       source='session:abc', criteria=self.scope['plan']['criteria'], findings=[])
        adapter = self.mock('adapter_call')
        for change in [dict(reviewer='author'), dict(head=OTHER), dict(source=''),
                       dict(findings=['P1']), dict(criteria='wrong')]:
            adapter.return_value = {**verdict, **change}
            self.assertTrue(self.command()['blocked'])
            self.assertTrue(self.host.pr['draft'])
        adapter.return_value = verdict
        self.assertTrue(self.command()['merged'])

    def test_incomplete_coverage_or_missing_binding_does_not_pass(self):
        for change in [dict(coverage='incomplete'), dict(policy=''), dict(tested_tree='')]:
            self.validate.return_value = {**self.proof, **change}
            self.assertTrue(self.command()['blocked'])
            self.assertTrue(self.host.pr['draft'])

    def test_direct_resume_records_scope_and_validation_without_duplicating(self):
        self.scope['intent'] = 'draft'
        result = self.command()
        self.assertEqual(result['validation'], self.proof)
        self.assertTrue(any('Gate 1' in c['body'] for c in self.host.comments[7]))
        self.assertEqual(self.command()['next'], 'draft')
        self.assertEqual(len(self.host.comments[7]), 1)

    def test_validation_rejected_before_readiness(self):
        for change in [dict(repo='other/project'), dict(head=OTHER), dict(base=OTHER),
                       dict(preflight='FAIL'), dict(missing=['build']), dict(required=[]),
                       dict(overall=None), dict(overall='FAIL')]:
            self.validate.return_value = {**self.proof, **change}
            self.assertTrue(self.command()['blocked'])
            self.assertTrue(self.host.pr['draft'])
        self.validate.return_value = self.proof
        self.scope.update(intent='draft')
        self.assertFalse(self.command()['merged'])
        self.assertTrue(self.host.pr['draft'])

    def test_external_decision_and_threads_block(self):
        self.host.info['reviewThreads']['nodes'] = [{'isResolved': False}]
        self.assertTrue(self.command()['blocked'])
        self.assertTrue(self.host.pr['draft'])
        self.host.info['reviewThreads']['nodes'] = []
        for key, bad in [('reviewDecision', 'REVIEW_REQUIRED'), ('mergeable', 'UNKNOWN'),
                         ('mergeStateStatus', 'BLOCKED'), ('baseRefOid', OTHER)]:
            old = self.host.info[key]
            self.host.info[key] = bad
            self.assertTrue(self.command()['blocked'])
            self.host.info[key] = old
        self.assertFalse(self.host.pr['merged'])

    def unstable(self, *checks, more=False, oid=HEAD):
        self.host.info.update(mergeStateStatus='UNSTABLE', commits={'nodes': [
            {'commit': {'oid': oid, 'statusCheckRollup': {'contexts': {
                'nodes': list(checks), 'pageInfo': {'hasNextPage': more}}}}}]})

    def test_optional_ci_does_not_override_verified_local_coverage(self):
        self.unstable(dict(__typename='CheckRun', isRequired=False, status='COMPLETED', conclusion='FAILURE'),
                      dict(__typename='StatusContext', isRequired=True, state='SUCCESS'))
        self.assertTrue(self.command()['merged'])

    def test_unstable_needs_complete_current_explicit_evidence(self):
        optional = dict(__typename='StatusContext', isRequired=False, state='PENDING')
        for required in [dict(__typename='StatusContext', isRequired=True, state='FAILURE'),
                         dict(__typename='CheckRun', isRequired=True, status='IN_PROGRESS', conclusion=None),
                         dict(__typename='CheckRun', isRequired=True, status='COMPLETED', conclusion='CANCELLED'),
                         dict(optional, isRequired=None), {}]:
            self.unstable(optional, required)
            self.assertTrue(self.command()['blocked'])
        for kwargs in [dict(oid=OTHER), dict(more=True)]:
            self.unstable(optional, **kwargs)
            self.assertTrue(self.command()['blocked'])
        self.unstable()
        self.assertTrue(self.command()['blocked'])
        self.assertFalse(self.host.pr['merged'])

    def test_queue_admission_does_not_close_or_repeat(self):
        self.host.info['isMergeQueueEnabled'] = True
        for _ in range(2):
            self.assertFalse(self.command()['merged'])
        self.assertEqual(sum('enqueuePullRequest' in p for _, p, _ in self.host.writes), 1)
        self.assertEqual(self.host.issue['state'], 'open')
        self.clean.assert_not_called()

    def test_reject_wrong_links_foreign_heads_or_unmerged_closure(self):
        self.host.pr['body'] = 'Closes #4'
        self.assertTrue(self.command()['blocked'])
        self.host.pr['body'] = 'Closes #7'
        self.host.pr['head']['repo']['full_name'] = 'fork/project'
        self.assertTrue(self.command()['blocked'])
        self.host.pr['head']['repo']['full_name'] = REPO
        self.host.pr['state'] = 'closed'
        self.assertTrue(self.command()['blocked'])
        self.assertEqual(self.host.issue['state'], 'open')
        self.clean.assert_not_called()

    def test_merge_lost_response_close_retry_and_verification(self):
        self.host.fail_after = 'pulls/8/merge'
        self.command()
        self.host.proven = False
        self.assertTrue(self.command()['blocked'])
        self.assertEqual(self.host.issue['state'], 'open')
        self.clean.assert_not_called()
        self.host.proven = True
        self.host.fail_after = 'issues/7'
        self.command()
        self.clean.side_effect = auto.Block('changed branch')
        result = self.command()
        self.assertTrue(result['merged'])
        self.assertTrue(result['closed'])
        self.assertFalse(result['cleanup_complete'])
        self.clean.side_effect = None
        self.host.branches.pop('issue/7')
        result = self.command()
        self.assertTrue(result['cleanup_complete'], result)
        self.assertEqual(self.host.issue['state'], 'closed')
        for issue in (self.host.issue, self.host.pr):
            self.assertEqual(labels(issue), {'status/done', 'custom'})
        count = len(self.host.writes)
        self.assertTrue(self.command('status')['cleanup_complete'])
        self.assertTrue(self.command()['cleanup_complete'])
        self.assertEqual(len(self.host.writes), count)
        self.assertEqual(sum(p == 'pulls/8/merge' for _, p, _ in self.host.writes), 1)
        self.assertEqual(sum(p == 'issues/7' for _, p, _ in self.host.writes), 1)
        self.assertEqual(self.host.pr['body'], 'Closes #7\n\nPart of #4')

    def test_resume_does_not_reopen_closed_branch_or_repeat_merge(self):
        self.host.pr.update(merged=True, state='closed', merge_commit_sha=RESULT)
        self.host.issue['state'] = 'closed'
        self.host.branches.pop('issue/7')
        self.assertTrue(self.command('start')['merged'])
        self.assertFalse(any(p in ('git/refs', 'pulls/8/merge', 'issues/7') for _, p, _ in self.host.writes))


class LocalCleanup(unittest.TestCase):
    def setUp(self):
        self.sandbox = tempfile.TemporaryDirectory()
        self.addCleanup(self.sandbox.cleanup)
        here = Path.cwd()
        os.chdir(self.sandbox.name)
        self.addCleanup(os.chdir, here)
        git('init', '-q', '-b', 'main')
        git('init', '-q', '--bare', 'remote.git')
        git('remote', 'add', 'origin', str(Path('remote.git').resolve()))
        git('config', 'user.name', 'Fixture')
        git('config', 'user.email', 'fixture@example.invalid')
        git('commit', '-q', '--allow-empty', '-m', 'test: base')
        self.head = git('rev-parse', 'HEAD')
        git('worktree', 'add', '-q', '-b', 'issue/7', 'task')
        git('push', '-q', 'origin', 'issue/7')
        self.host = Host()
        self.host.pr['head']['sha'] = self.head
        self.host.branches['issue/7']['commit']['sha'] = self.head
        self.scope = dict(repo=REPO, issue=7, cleanup=True, released=True, target='main',
                          worktree=str(Path('task').resolve()))
        os.chdir('task')
        auto.verify_checkout(self.scope, self.host.pr)
        os.chdir('..')
        self.host.pr.update(merged=True, state='closed', merge_commit_sha=RESULT)

    def clean(self):
        with patch.object(auto, 'verify_origin'):
            return auto.cleanup(self.host, self.scope, self.host.pr)

    def test_cli_transport_and_scope_boundary(self):
        git('remote', 'set-url', 'origin', 'https://github.com/org/project.git')
        with tempfile.TemporaryDirectory() as control:
            bridge = Path(control) / 'host'
            bridge.write_text("""#!/usr/bin/env python3
import json, sys
request = json.load(sys.stdin)
assert request['method'] == 'GET', 'status must remain read-only'
data = {'': {'full_name': 'org/project', 'default_branch': 'main'},
        '/branches/main': {'name': 'main', 'commit': {'sha': 'a'*40}},
        '/issues/7': {'number': 7, 'state': 'open', 'labels': []}, '/pulls': []}
path = request['path'].split('?')[0]
assert path.startswith('/repos/org/project')
print(json.dumps(data[path[len('/repos/org/project'):]]))
""")
            bridge.chmod(0o700)
            scope = dict(schema='auto.work/v1', repo=REPO, issue=7, target='main', intent='draft',
                         requester='owner', writer='session',
                         grant=dict(requester='owner', repo=REPO, implement=True), transport=str(bridge))
            policy = Path(control) / 'policy.json'
            policy.write_text(json.dumps(scope))
            cmd = [str(ROOT / 'bin/auto-work'), 'status', '--scope']
            result = json.loads(run(*cmd, str(policy)))
            self.assertEqual(result['next'], 'start')
            self.assertIsNone(result['blocked'])
            local = Path.cwd() / 'unsafe.json'
            local.write_text(policy.read_text())
            rejected = subprocess.run(cmd + [str(local)], capture_output=True, text=True)
            self.assertTrue(rejected.returncode)
            self.assertIn('outside', json.loads(rejected.stdout)['blocked'])

    def test_reject_remote_url_mismatch(self):
        with self.assertRaises(auto.Block):
            auto.verify_origin(REPO)

    def test_preserve_dirty_locked_and_wrong_location(self):
        Path('task/personal').write_text('unsaved')
        with self.assertRaises(auto.Block):
            self.clean()
        self.assertTrue(Path('task/personal').is_file())
        Path('task/personal').unlink()
        git('worktree', 'lock', 'task')
        with self.assertRaises(auto.Block):
            self.clean()
        self.scope['worktree'] = str(Path.cwd())
        with self.assertRaises(auto.Block):
            self.clean()
        self.assertTrue(Path('task').is_dir())

    def test_protected_shared_or_moved_branch_is_preserved(self):
        self.host.branches['issue/7']['protected'] = True
        with self.assertRaises(auto.Block):
            self.clean()
        self.host.branches['issue/7']['protected'] = False
        competing = pull(HEAD, BASE)
        competing['base']['ref'] = 'issue/7'
        self.host.extra = [competing]
        with self.assertRaises(auto.Block):
            self.clean()
        self.host.extra = []
        git('commit', '-q', '--allow-empty', '-m', 'test: new')
        git('push', '-q', 'origin', 'HEAD:issue/7')
        with self.assertRaises(auto.Block):
            self.clean()
        self.assertIn(git('rev-parse', 'HEAD'), git('ls-remote', 'origin', 'refs/heads/issue/7'))

    def test_preserve_reused_local_branch_and_ignored_files(self):
        Path('task/.gitignore').write_text('personal\n')
        Path('task/personal').write_text('secret')
        with self.assertRaises(auto.Block):
            self.clean()
        Path('task/.gitignore').unlink()
        Path('task/personal').unlink()
        git('-C', 'task', 'commit', '-q', '--allow-empty', '-m', 'test: local only')
        with self.assertRaises(auto.Block):
            self.clean()
        self.assertTrue(Path('task').exists())

    def test_changed_tip_between_check_and_push_survives(self):
        original = self.host.all
        def race(path, **params):
            if params.get('base') == 'issue/7':
                git('commit', '-q', '--allow-empty', '-m', 'test: new remote work')
                git('push', '-q', 'origin', 'HEAD:issue/7')
            return original(path, **params)
        self.host.all = race
        with self.assertRaises(auto.Block):
            self.clean()
        self.assertIn(git('rev-parse', 'HEAD'), git('ls-remote', 'origin', 'refs/heads/issue/7'))

    def test_delete_once_and_verify_absence(self):
        self.clean()
        self.assertEqual(git('ls-remote', 'origin', 'refs/heads/issue/7'), '')
        self.assertEqual(git('branch', '--list', 'issue/7'), '')
        self.assertFalse(Path('task').exists())
        self.clean()


if __name__ == '__main__':
    unittest.main()
