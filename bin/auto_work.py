"""Idempotent GitHub lifecycle for a single authorized Auto issue."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import quote

import auto_issue
from auto_issue import SECTIONS, criteria_text, plan_text
from auto_host import Block, GitHub, adapter_call, outside_checkout, require, verify_origin, holds
from auto_refs import branch_state, prepare_tree, prove_merge, remove_resources, verify_checkout, verify_live_refs, verify_merge_tree


SCHEMA = 'auto.work/v1'
READ_ONLY = {'plan', 'review', 'explain'}
STATES = {'status/' + s for s in ('draft', 'researching', 'planning', 'ready', 'in-progress', 'review', 'done')}
CLOSING = re.compile(r'\b(?:clos(?:e[sd]?|ing)|fix(?:es|ed)?|resolv(?:e[sd]?|ing))\s*:?\s+'
                     r'((?:[\w.-]+/[\w.-]+)?#\d+|https://github\.com/[^/]+/[^/]+/issues/\d+)', re.I)


def check_grant(scope, action):
    grant = scope.get('grant')
    require(isinstance(grant, dict) and grant.get('implement') is True
            and all(grant.get(k) == scope[k] for k in ('repo', 'requester'))
            and all(grant[k] == scope.get(k) for k in ('issue', 'parent', 'target') if k in grant),
            'development grant does not cover this requester, target or issue')
    if action == 'finish' and scope['intent'] == 'implement':
        require(grant.get('merge') is True and scope.get('merge') is True, 'no merge authority')


def task_key(scope, pr):
    # Include the authorized worktree without publishing private machine paths.
    fields = [scope['repo'], scope['target'], scope['issue'], scope.get('parent'),
              pr['number'], pr['head']['sha'], pr['head']['ref'], scope.get('worktree')]
    return hashlib.sha256(json.dumps(fields, sort_keys=True).encode()).hexdigest()


def preflight(scope, pr, base):
    """Use only the verifier paired with this trusted release, never a PR field or a copied PASS."""
    command = [str(Path(__file__).resolve().with_name('auto-review-preflight')),
               '--base', base, '--expected-head', pr['head']['sha'],
               '--expected-base', base, '--repo', scope['repo'],
               '--issue', str(scope['issue']), '--pr', str(pr['number']),
               '--runner', scope.get('runner', 'local'), '--json']
    if scope.get('adapter'):
        command += ['--adapter', str(outside_checkout(scope['adapter']))]
    if 'provision' in scope:
        command += ['--provision', str(outside_checkout(scope['provision']))]
    if scope.get('risk'):
        command += ['--risk', scope['risk']]
    result = subprocess.run(command, capture_output=True, text=True)
    require(result.stdout.strip(), 'preflight unavailable. Install the matching Auto validation release')
    try:
        proof = json.loads(result.stdout)
    except ValueError:
        raise Block('incompatible preflight. Install the matching Auto validation release') from None
    require(isinstance(proof, dict) and proof.get('schema') == 'auto.validation/v1',
            'expected auto.validation/v1 from the trusted preflight')
    if result.returncode:
        proof['preflight'] = 'FAIL'
    return proof


def cleanup(host, scope, pr, before_write=lambda: None):
    verify_origin(scope['repo'])
    return remove_resources(host, scope, pr, before_write)


def names(item):
    return {label['name'] for label in item['labels']}


def approved_branch(scope):
    return scope.get('branch', 'issue/' + str(scope['issue']))


def same_pr(scope, pr):
    number = scope['issue']
    branch = approved_branch(scope)
    require(all((pr[key]['repo'] or {}).get('full_name', '').lower() == scope['repo'].lower()
                for key in ('base', 'head')), 'foreign or deleted PR repository')
    require(pr['base']['ref'] == scope['target'] and pr['head']['ref'] == branch,
            'PR branches differ from the approved scope')
    body = pr['body'] or ''
    require(CLOSING.findall(pr['title'] + '\n' + body) == [f'#{number}'],
            'PR must close exactly its own issue')
    if scope.get('parent'):
        require(re.search(r"(?im)^Part of #" + str(scope['parent']) + r"\s*$", body),
                'missing parent link on PR')


def verified_review(host, scope, pr):
    """Read permissioned GitHub approvals or obtain a fresh result from a host reviewer."""
    author = pr['user']['login']
    excluded = {name.lower() for name in (author, scope['writer'], *scope.get('repairers', []))}
    eligible = {name.lower() for name in scope.get('reviewers', [])} - excluded
    decisions = {}
    for review in host.all(f"pulls/{pr['number']}/reviews"):
        if review['state'] in ('APPROVED', 'CHANGES_REQUESTED', 'DISMISSED'):
            decisions[review['user']['login'].lower()] = review
    require(all(r['state'] != 'CHANGES_REQUESTED' for r in decisions.values()),
            'review still requests changes')
    for username, review in decisions.items():
        if username in eligible and review['state'] == 'APPROVED' and review['commit_id'] == pr['head']['sha']:
            return dict(provider='github', reviewer=username, source=review['html_url'])
    require(scope.get('review_adapter'), 'independent current-head review required')
    expected = dict(schema='auto.review/v1', repo=scope['repo'], issue=scope['issue'],
                    pr=pr['number'], head=pr['head']['sha'], criteria=criteria_text(scope['plan']))
    verdict = adapter_call(scope['review_adapter'], expected)
    require(all(verdict.get(k) == v for k, v in expected.items())
            and verdict.get('verdict') == 'PASS' and verdict.get('findings') == []
            and all(isinstance(verdict.get(k), str) and verdict[k].strip()
                    for k in ('provider', 'reviewer', 'source'))
            and verdict['reviewer'].strip().lower() not in excluded,
            'unverified, stale, self-authored or failing review')
    return verdict


def optional_instability(state):
    """Only an explicitly optional context can explain a non-clean rollup."""
    commits = (state.get('commits') or {}).get('nodes')
    if not isinstance(commits, list) or len(commits) != 1:
        return False
    commit = (commits[0] or {}).get('commit') or {}
    contexts = (commit.get('statusCheckRollup') or {}).get('contexts') or {}
    if (commit.get('oid') != state['headRefOid']
            or (contexts.get('pageInfo') or {}).get('hasNextPage') is not False):
        return False
    optional_problem = False
    for check in contexts.get('nodes') or []:
        if not check or type(check.get('isRequired')) is not bool:
            return False
        kind = check.get('__typename')
        if kind == 'CheckRun':
            status = check.get('status')
            result = check.get('conclusion')
            if status == 'COMPLETED':
                if result not in ('SUCCESS', 'NEUTRAL', 'SKIPPED', 'FAILURE', 'CANCELLED',
                                  'TIMED_OUT', 'ACTION_REQUIRED', 'STALE', 'STARTUP_FAILURE'):
                    return False
                passed = result in ('SUCCESS', 'NEUTRAL', 'SKIPPED')
            elif status in ('PENDING', 'QUEUED', 'IN_PROGRESS', 'WAITING', 'REQUESTED') and result is None:
                passed = False
            else:
                return False
        elif kind == 'StatusContext' and check.get('state') in ('SUCCESS', 'ERROR', 'FAILURE', 'PENDING', 'EXPECTED'):
            passed = check['state'] == 'SUCCESS'
        else:
            return False
        if not passed:
            if check['isRequired']:
                return False
            optional_problem = True
    return optional_problem


def conditions(host, scope, pr, base):
    """Use GitHub's effective decision, including required check sources and repository rules."""
    owner, repo = scope['repo'].split('/')
    query = """
    query($owner:String!, $repo:String!, $pr:Int!) {
      repository(owner:$owner,name:$repo) {
        pullRequest(number:$pr) {
          headRefOid baseRefOid baseRefName mergeable mergeStateStatus reviewDecision
          baseRef { target { oid } }
          isInMergeQueue isMergeQueueEnabled
          commits(last:1) { nodes { commit {
            oid
            statusCheckRollup { contexts(first:100) {
              pageInfo { hasNextPage }
              nodes {
                __typename
                ... on CheckRun { isRequired(pullRequestNumber:$pr) status conclusion }
                ... on StatusContext { isRequired(pullRequestNumber:$pr) state }
              }
            } }
          } } }
          reviewThreads(first:100) { nodes { isResolved } pageInfo { hasNextPage } }
        }
      }
    }"""
    state = host.graph(query, owner=owner, repo=repo, pr=pr['number'])['repository']['pullRequest']
    require(state['headRefOid'] == pr['head']['sha'] and state['baseRefOid'] == pr['base']['sha'],
            'published head or integration base changed. Refresh validation')
    require(state['baseRefName'] == scope['target'] and state['baseRef']['target']['oid'] == base,
            'GraphQL live target differs from the pinned branch. Refresh validation')
    snapshot = pr['base']['sha']
    require(all(re.fullmatch(r'[0-9a-f]{40}', oid) for oid in (snapshot, base, pr['head']['sha'])),
            'invalid integration revision')
    if snapshot != base:
        comparison = host.get(f'compare/{snapshot}...{base}')
        require(comparison['status'] == 'ahead' and comparison['merge_base_commit']['sha'] == snapshot,
                'PR base snapshot is not an ancestor of the live target. Reconcile divergent history')
    verify_live_refs(host, scope, pr, base)
    threads = state['reviewThreads']
    require(not threads['pageInfo']['hasNextPage'] and all(t['isResolved'] is True for t in threads['nodes']),
            'unresolved or incomplete review threads')
    require(state['reviewDecision'] != 'CHANGES_REQUESTED', 'GitHub requests changes')
    require(state['mergeable'] == 'MERGEABLE', 'GitHub mergeability unknown or conflicting')
    return state


def update_draft(host, pr, draft):
    if pr['draft'] == draft:
        return
    action = 'convertPullRequestToDraft' if draft else 'markPullRequestReadyForReview'
    host.graph('mutation($id:ID!){' + action +
               '(input:{pullRequestId:$id}){pullRequest{id}}}', id=pr['node_id'])
    require(host.get(f"pulls/{pr['number']}")['draft'] == draft, 'PR readiness change not confirmed')


class Work:
    """Derive the next action from the trusted request and current GitHub records."""

    def __init__(self, scope, host=None):
        self.scope = scope
        self.host = host
        self.actor = None
        self.result = dict(schema=SCHEMA, repo=scope.get('repo'), issue=scope.get('issue'),
                           target=scope.get('target'), pr=None, branch=None, head=None, base=None,
                           merged=False, closed=False, cleanup_complete=False, blocked=None, next='start')

    def run(self, action):
        try:
            self.advance(action)
        except Block as e:
            self.result.update(blocked=str(e), next='resume')
        except (KeyError, ValueError, TypeError, AttributeError, OSError, subprocess.SubprocessError) as e:
            self.result.update(blocked='Incomplete policy, host response or capability (' +
                               type(e).__name__ + '). Verify inputs and retry', next='resume')
        return self.result

    def advance(self, action):
        s = self.scope
        require(s.get('schema') == SCHEMA, 'expected auto.work/v1 from trusted host')
        intent = s.get('intent')
        if intent in READ_ONLY:
            self.result['next'] = 'read-only'
            return
        require(intent in ('draft', 'implement') and all(isinstance(s.get(k), str) and s[k].strip()
                for k in ('repo', 'requester', 'writer', 'target')), 'missing scoped development grant')
        check_grant(s, action)
        if action != 'status':
            # A completed historical PR needs no new research to finish cleanup.
            plan = s.get('plan')
            if auto_issue.structured(plan):
                plan_text(s)
            else:
                require(isinstance(plan, dict) and all(isinstance(plan.get(k), str)
                        and plan[k].strip() for k in SECTIONS), 'Missing Gate 1 plan')
            require(re.fullmatch(r'(?:feat|fix|docs|test|refactor|chore)(?:\([^)]+\))?: .+', s['title'])
                    and not CLOSING.search(s['title']), 'use a Conventional Commit title without closing links')
        require(all(type(n) is int and n > 0 for n in s.get('depends', []))
                and ('parent' not in s or type(s['parent']) is int and s['parent'] > 0), 'invalid dependency')
        require(all(isinstance(s.get(k, []), list) for k in ('reviewers', 'repairers', 'hold_labels')),
                'reviewers, repairers and hold_labels must be lists')
        verify_origin(s['repo'])
        if not self.host:
            self.host = GitHub(s['repo'], s.get('transport'))
        repo = self.host.get('')
        require(repo['full_name'].lower() == s['repo'].lower(), 'repository identity differs')
        if s.get('coordinator'):
            self.actor = self.host.get('/user')['login']
            require(self.actor == s['coordinator'], 'use the designated coordinator account')
        self.result['base'] = branch_state(self.host, s['target'])['commit']['sha']
        if action != 'status':
            self.check_parent()
        elif s.get('parent'):
            self.check_holds(self.host.get(f"issues/{s['parent']}"))
        issue = self.find_issue(action)
        if not issue:
            return
        number = issue['number']
        s['issue'] = number
        self.result.update(issue=number, closed=issue['state'] == 'closed')
        self.branch = approved_branch(s)
        self.result.update(branch=self.branch)
        require(self.branch not in (s['target'], repo['default_branch']) and
                re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_./-]*', self.branch) and '..' not in self.branch,
                'invalid or protected task branch')
        require(number != s.get('parent') and number not in s.get('depends', []), 'cyclic issue assignment')
        self.check_issue(issue)
        pr = self.find_pr(number, self.branch)
        if pr:
            self.result.update(pr=pr['number'], head=pr['head']['sha'])
            self.check_holds(pr)
            if pr['merged']:
                self.complete(pr, action == 'finish' and intent == 'implement')
                return
            require(pr['state'] == 'open', 'PR closed without a merge. Do not recreate the branch')
        require(not self.result['closed'], 'issue already closed. Verify scope before proceeding')
        self.dependencies()
        if action == 'status':
            self.result['next'] = 'validate' if pr else 'start'
            return
        plan = plan_text(s)
        decision = auto_issue.APPROVED
        previous, marker = self.comment(number, 'plan')
        record = previous.get('body', '')
        if auto_issue.structured(s['plan']):
            body = auto_issue.revised(issue['body'] or '', record, plan)
            self.update_description(issue, body)
            decision += '\n' + auto_issue.receipt(plan)
            if record and record != marker + decision:
                revision = auto_issue.digest(record + plan)
                self.record(number, 'plan-revision-' + revision,
                            '## Revised decision\n\n' + s['plan']['decision'])
        else:
            require(auto_issue.RECEIPT not in record and auto_issue.PREFIX not in (issue['body'] or ''),
                    'Resume this issue with its structured plan')
            require(pr or record.startswith(marker + decision), 'New work requires a researched plan')
            if issue.get('body') != plan:
                decision += '\n\n' + plan
        self.record(number, 'plan', decision)
        if action == 'start':
            self.label(issue, 'in-progress')
            self.start_branch(pr)
            self.result['next'] = 'validate' if pr else 'develop'
        elif action == 'draft':
            self.draft(issue, pr)
        else:
            require(pr, 'open a linked draft PR first')
            self.finish(issue, pr)

    def check_description(self):
        if not auto_issue.structured(self.scope['plan']):
            return
        number = self.scope['issue']
        plan = plan_text(self.scope)
        record, marker = self.comment(number, 'plan')
        issue = self.host.get(f'issues/{number}')
        self.check_issue(issue)
        require(issue['number'] == number and issue['state'] == 'open'
                and record.get('body') == marker + auto_issue.APPROVED + '\n' + auto_issue.receipt(plan)
                and auto_issue.split(issue['body'] or '')[1] == plan, auto_issue.CONFLICT)

    def check_parent(self):
        number = self.scope.get('parent')
        if number is not None:
            parent = self.host.get(f'issues/{number}')
            self.check_issue(parent)
            require(parent['number'] == number and parent['state'] == 'open',
                    'parent closed or changed. Preserve the child for reconciliation')

    def before_write(self, require_closed=False, revision=None):
        number = self.scope.get('issue')
        pr = None
        if number is not None:
            issue = self.host.get(f'issues/{number}')
            self.check_issue(issue)
            require(issue['number'] == number, 'issue identity mismatch')
            if require_closed:
                require(issue['state'] == 'closed', 'issue reopened during cleanup')
            pr = self.find_pr(number, approved_branch(self.scope))
            if self.result['pr'] is not None:
                require(pr and pr['number'] == self.result['pr'], 'linked PR changed')
            if pr:
                self.check_holds(pr)
        self.check_parent()
        if revision is not None:
            self.check_description()
            expected, base = revision
            require(pr and pr['state'] == 'open' and pr['draft'] is False
                    and pr['head']['sha'] == expected['head']['sha']
                    and pr['base']['sha'] == expected['base']['sha'],
                    'PR changed before submission. Resume with fresh checks')
            verify_live_refs(self.host, self.scope, pr, base)
        parent = self.scope.get('parent')
        custom = self.scope.get('hold_labels', [])
        issues = {n: custom for n in (parent, number) if n is not None}
        prs = {pr['number']: custom} if pr else {}
        if hasattr(self.host, 'check_hold_snapshot'):
            if revision is None:
                snapshot = self.host.check_hold_snapshot(issues, prs)
            else:
                snapshot = self.host.check_hold_snapshot(issues, prs, revision=pr['number'])
                node = snapshot[f"pr{pr['number']}"]
                require(snapshot[f'issue{number}']['state'] == 'OPEN'
                        and node['state'] == 'OPEN' and node.get('isDraft') is False
                        and node.get('isInMergeQueue') is False
                        and node.get('headRefOid') == expected['head']['sha']
                        and node.get('baseRefOid') == expected['base']['sha'],
                        'PR or issue changed in final submission snapshot')
                for side, oid in (('head', expected['head']['sha']), ('base', base)):
                    ref = node[side + 'Ref']
                    name = expected[side]['ref']
                    require(node[side + 'RefName'] == ref['name'] == name
                            and ref['repository']['nameWithOwner'].lower() == self.scope['repo'].lower()
                            and ref['target']['oid'] == oid,
                            'Live ref changed in final submission snapshot. Refresh validation')
            if parent is not None:
                require(snapshot[f'issue{parent}']['state'] == 'OPEN', 'parent closed or changed')
            if require_closed:
                require(snapshot[f'issue{number}']['state'] == 'CLOSED', 'issue reopened during cleanup')
        else:
            # In-memory hosts lack the consolidated query. Recheck after the parent read.
            for n in issues:
                fresh = self.host.get(f'issues/{n}')
                self.check_issue(fresh)
                require(fresh['number'] == n, 'issue identity mismatch')
                if n == parent:
                    require(fresh['state'] == 'open', 'parent closed or changed')
                if n == number and require_closed:
                    require(fresh['state'] == 'closed', 'issue reopened during cleanup')
            for n in prs:
                fresh = self.host.get(f'pulls/{n}')
                require(fresh['number'] == n, 'linked PR changed')
                self.check_holds(fresh)
                if revision is not None:
                    same_pr(self.scope, fresh)
                    require(fresh['state'] == 'open' and fresh['draft'] is False
                            and fresh['head']['sha'] == expected['head']['sha']
                            and fresh['base']['sha'] == expected['base']['sha'],
                            'PR changed before submission')
            if revision is not None:
                fresh_issue = self.host.get(f'issues/{number}')
                self.check_issue(fresh_issue)
                require(fresh_issue['number'] == number and fresh_issue['state'] == 'open',
                        'issue closed before submission')
                verify_live_refs(self.host, self.scope, pr, base)

    def write(self, method, path, data=None):
        self.before_write()
        return self.host.write(method, path, data)

    def set_draft(self, pr, draft):
        fresh = self.host.get(f"pulls/{pr['number']}")
        require(fresh['number'] == pr['number'] and fresh['node_id'] == pr['node_id'],
                'linked PR changed')
        self.check_holds(fresh)
        self.before_write()
        update_draft(self.host, fresh, draft)

    def check_holds(self, item):
        require(isinstance(item.get('labels'), list), 'missing labels; verify hold state')
        require(not holds(item, self.scope.get('hold_labels', [])), 'explicit hold or cancellation')

    def check_issue(self, issue):
        require('pull_request' not in issue and issue.get('state_reason') != 'not_planned',
                'missing or cancelled implementation issue')
        self.check_holds(issue)

    def find_issue(self, action):
        s = self.scope
        if 'issue' in s:
            require(type(s['issue']) is int and s['issue'] > 0, 'invalid issue number')
            issue = self.host.get(f"issues/{s['issue']}")
            require(issue['number'] == s['issue'], 'issue identity mismatch')
            return issue
        require(re.fullmatch(r'(?:feat|fix|docs|test|refactor|chore)(?:\([^)]+\))?: .+', s['title']),
                'use a Conventional Commit title')
        existing = [x for x in self.host.all('issues', state='all') if 'pull_request' not in x and
                    x['title'].strip().casefold() == s['title'].strip().casefold()]
        require(len(existing) <= 1, 'ambiguous issue. Supply the approved issue number')
        if existing:
            return existing[0]
        if action == 'status':
            return None
        require(action == 'start', 'create or resolve the issue with start')
        require(auto_issue.structured(s['plan']), 'New work requires a researched plan')
        created = self.write('POST', 'issues', {'title': s['title'], 'body': plan_text(s)})
        found = self.host.get(f"issues/{created['number']}")
        require(found['title'] == s['title'], 'created issue not confirmed')
        return found

    def find_pr(self, number, branch):
        owner = self.scope['repo'].split('/')[0]
        matches = self.host.all('pulls', state='all', head=owner + ':' + branch)
        require(len(matches) <= 1, 'branch reused or PR ambiguous')
        if not matches:
            return None
        pr = self.host.get(f"pulls/{matches[0]['number']}")
        spec = self.scope if number == self.scope['issue'] else {
            'repo': self.scope['repo'], 'issue': number, 'target': self.scope['target'], 'branch': branch}
        same_pr(spec, pr)
        return pr

    def dependencies(self):
        for dep in self.scope.get('depends', []):
            require(type(dep) is int and dep > 0, 'invalid dependency')
            issue = self.host.get(f'issues/{dep}')
            self.check_issue(issue)
            pr = self.find_pr(dep, 'issue/' + str(dep))
            require(pr and issue['state'] == 'closed', f'waiting for dependency #{dep}')
            prove_merge(self.host, pr, self.scope['target'])

    def label(self, item, phase):
        path = f"issues/{item['number']}"
        label = 'status/' + phase
        if label not in names(item):
            if self.scope.get('manage_labels') is True:
                definitions = self.host.all('labels')
                if not any(x['name'] == label for x in definitions):
                    colors = {'in-progress': 'D69E2E', 'review': '805AD5', 'done': '2F855A'}
                    self.write('POST', 'labels', {'name': label, 'color': colors[phase]})
                    require(any(x['name'] == label for x in self.host.all('labels')),
                            'new managed label not confirmed')
            self.write('POST', path + '/labels', {'labels': [label]})
        for old in (names(item) & STATES) - {label}:
            self.write('DELETE', path + '/labels/' + quote(old, safe=''))
        updated = self.host.get(path)
        self.check_holds(updated)
        require(names(updated) & STATES == {label}, 'managed label change not confirmed')

    def update_description(self, issue, body, closed=False):
        if issue['body'] == body:
            return
        number = issue['number']
        path = f'issues/{number}'
        self.before_write(require_closed=closed)
        # GitHub updates the whole field. Narrow the race and verify both sides.
        current = self.host.get(path)
        self.check_issue(current)
        require(current['number'] == number and current['state'] == ('closed' if closed else 'open')
                and current['body'] == issue['body'], auto_issue.CONFLICT)
        self.host.write('PATCH', path, {'body': body})
        saved = self.host.get(path)
        self.check_issue(saved)
        require(saved['number'] == number and saved['body'] == body
                and saved['state'] == current['state'], 'Issue description update not confirmed')

    def comment(self, number, key):
        if not self.actor:
            self.actor = self.host.get('/user')['login']
        marker = f'<!-- auto/{key}/v1 -->\n'
        matches = [c for c in self.host.all(f'issues/{number}/comments')
                   if c['user']['login'] == self.actor and (c['body'] or '').startswith(marker)]
        require(len(matches) <= 1, 'duplicate managed records. Reconcile before resuming')
        return (matches[0] if matches else {}), marker

    def record(self, number, key, text):
        current, marker = self.comment(number, key)
        body = marker + text
        if current.get('body') == body:
            return
        if current:
            self.write('PATCH', f"issues/comments/{current['id']}", {'body': body})
        else:
            self.write('POST', f'issues/{number}/comments', {'body': body})
        require(self.comment(number, key)[0].get('body') == body, 'record not confirmed')

    def start_branch(self, pr):
        matches = [b for b in self.host.all('branches') if b['name'] == self.branch]
        if not matches:
            require(not pr and 'branch' not in self.scope, 'missing published or host-managed branch')
            self.write('POST', 'git/refs', dict(ref='refs/heads/' + self.branch, sha=self.result['base']))
        state = branch_state(self.host, self.branch)
        require(state['protected'] is False, 'task branch protected')
        head = state['commit']['sha']
        require(not pr or pr['head']['sha'] == head, 'published head changed')
        self.result['head'] = head
        prepare_tree(self.scope, self.branch, head, self.before_write)

    def draft(self, issue, pr):
        s = self.scope
        head = branch_state(self.host, self.branch)['commit']['sha']
        if not pr:
            summary = s.get('summary', '').strip()
            require(summary and not CLOSING.search(summary), 'supply PR evidence without closing references')
            body = f"Closes #{issue['number']}"
            if s.get('parent'):
                body += f"\n\nPart of #{s['parent']}"
            data = dict(title=s['title'], head=self.branch, base=s['target'], draft=True,
                        body=body + '\n\n' + summary)
            self.write('POST', 'pulls', data)
            pr = self.find_pr(issue['number'], self.branch)
        require(pr and pr['state'] == 'open' and pr['head']['sha'] == head, 'draft head not confirmed')
        self.result['pr'] = pr['number']
        self.set_draft(pr, True)
        if s.get('summary') and s['summary'] not in pr['body']:
            self.record(pr['number'], 'summary', s['summary'])
        for item in (issue, pr):
            self.label(item, 'in-progress')
        self.result.update(pr=pr['number'], head=head, next='validate')

    def refresh(self, pr):
        updated = self.host.get(f"pulls/{pr['number']}")
        same_pr(self.scope, updated)
        require(updated['state'] == 'open' and updated['number'] == pr['number']
                and updated['head']['sha'] == pr['head']['sha']
                and updated['base']['sha'] == pr['base']['sha'],
                'PR or base changed. Resume with fresh checks')
        verify_live_refs(self.host, self.scope, updated, self.result['base'])
        self.check_holds(updated)
        issue = self.host.get(f"issues/{self.scope['issue']}")
        self.check_issue(issue)
        require(issue['state'] == 'open', 'issue closed before merge')
        return updated

    def finish(self, issue, pr):
        s = self.scope
        identity = dict(repo=s['repo'], issue=issue['number'], pr=pr['number'],
                        head=pr['head']['sha'], base=self.result['base'])
        base = identity['base']
        state = conditions(self.host, s, pr, base)
        if state['isInMergeQueue']:
            self.result.update(next='await-merge')
            return
        if s['intent'] == 'implement':
            self.require_updated_branch(state, pr)
        try:
            self.refresh(pr)
            gate, _ = self.comment(issue['number'], 'gate2')
            previous = gate.get('body', '')
            owner = self.gate_owner(previous, pr)
            if owner:
                require(s.get('cleanup_owner_digest', owner) == owner,
                        'cleanup owner differs from the trusted scope')
                s['cleanup_owner_digest'] = owner
            token = verify_checkout(s, pr, base)
            if s['intent'] == 'implement':
                require(isinstance(token, str) and re.fullmatch(r'[0-9a-f]{64}', token),
                        'missing checkout ownership evidence')
                digest = hashlib.sha256(token.encode()).hexdigest()
                require(not owner or digest == owner, 'cleanup owner differs from the original checkout')
                s['cleanup_owner_digest'] = digest
            self.check_parent()
            proof = preflight(s, pr, base)
            self.result['validation'] = proof
            require(proof.get('schema') == 'auto.validation/v1'
                    and proof.get('coverage') == 'complete'
                    and re.fullmatch(r'[0-9a-f]{40}', proof.get('tested_tree') or '') and proof.get('policy')
                    and all(proof.get(k) == v for k, v in identity.items())
                    and proof.get('overall') == proof.get('preflight') == 'PASS'
                    and proof.get('missing') == proof.get('errors') == []
                    and isinstance(proof.get('required'), list) and proof['required'],
                    'missing, failed or stale validation evidence')
            self.check_description()
            if s['intent'] == 'draft':
                self.set_draft(pr, True)
                self.result.update(next='draft')
                return
            review = verified_review(self.host, s, pr)
        except Block:
            self.set_draft(pr, True)
            raise
        for item in (issue, pr):
            self.label(item, 'review')
        pr = self.refresh(pr)
        self.set_draft(pr, False)
        pr = self.refresh(pr)
        state = conditions(self.host, s, pr, base)
        self.external(state, pr)
        method = 'queue' if state['isMergeQueueEnabled'] else s.get('method', 'squash')
        require(method in ('queue', 'merge', 'squash', 'rebase'), 'invalid merge method')
        integration = (base, proof['tested_tree'], method)
        text = (f"## Review: PASS\n- Provider: `{review['provider']}`\n"
                f"- Reviewed head SHA: `{identity['head']}`\n- Preflight: `PASS`\n"
                f"- Finding links: `None`\n- Reviewer: {review['reviewer']} ({review['source']})\n"
                f"- PR #{pr['number']} from `{s['repo']}:{self.branch}` into `{s['target']}` "
                f"at `{identity['base']}`\n- Checks: {', '.join(proof['required'])}\n"
                f"- Tested tree: `{proof['tested_tree']}`\n- Policy: `{proof['policy']}`\n"
                f"- Criteria: {criteria_text(s['plan'])}\n\nGate 2 passed for this revision.")
        try:
            current, _ = self.comment(issue['number'], 'gate2')
            require(current.get('body', '') == previous,
                    'Gate 2 changed. Reconcile the original cleanup owner')
            gate_text = (text + '\n\n' + self.integration_binding(pr, integration)
                         + '\n' + self.owner_binding(pr, digest))
            self.record(issue['number'], 'gate2', gate_text)
        except Block:
            self.set_draft(pr, True)
            raise
        self.dependencies()
        try:
            self.check_description()
            require(verified_review(self.host, s, pr) == review, 'review changed. Recheck Gate 2')
            current, _ = self.comment(issue['number'], 'gate2')
            require(current.get('body', '') == '<!-- auto/gate2/v1 -->\n' + gate_text
                    and self.gate_owner(current.get('body', ''), pr) == digest,
                    'Gate 2 cleanup owner changed. Reconcile before merging')
        except Block:
            self.set_draft(pr, True)
            raise
        pr = self.refresh(pr)
        require(pr['draft'] is False, 'PR returned to draft')
        state = conditions(self.host, s, pr, base)
        self.external(state, pr)
        require(state['isMergeQueueEnabled'] is (method == 'queue'),
                'Merge queue policy changed. Refresh Gate 2')
        if method == 'queue':
            self.before_write(revision=(pr, base))
            self.host.graph("""
            mutation($id:ID!, $head:GitObjectID!) {
              enqueuePullRequest(input:{pullRequestId:$id, expectedHeadOid:$head}) { clientMutationId }
            }""", id=pr['node_id'], head=identity['head'])
            require(conditions(self.host, s, pr, base)['isInMergeQueue'], 'queue admission not confirmed')
            self.result.update(next='await-merge')
            return
        payload = dict(sha=identity['head'], merge_method=method)
        if method != 'rebase':
            payload['commit_title'] = s['title']
        self.before_write(revision=(pr, base))
        self.host.write('PUT', f"pulls/{pr['number']}/merge", payload)
        merged = self.host.get(f"pulls/{pr['number']}")
        same_pr(s, merged)
        require(merged['head']['sha'] == identity['head'], 'merged head differs from review')
        self.complete(merged, True, integration)

    def require_updated_branch(self, state, pr):
        if state['mergeStateStatus'] != 'BEHIND':
            return
        s = self.scope
        base, head = self.result['base'], pr['head']['sha']
        command = f"gh pr update-branch {pr['number']} --repo {s['repo']}"
        reason = (f"Protected topic update required for {pr['head']['ref']} at {head} "
                  f"against {s['target']} at {base}. "
                  f"The default {command} creates a merge commit. ")
        require(state['isInMergeQueue'] is False,
                reason + 'PR queue admission must be reconciled before any update')
        mode = s.get('protected_update')
        require(s['grant'].get('rewrite') is True and s.get('shared') is False
                and mode in ('hosted-rebase', 'signed-local'),
                reason + 'Obtain explicit rewrite authorization and confirm private branch and update policy')
        name = pr['head']['ref']
        require(not self.host.all('pulls', state='open', base=name),
                reason + 'Topic branch has dependent PRs. Reconcile with the coordinator')
        self.refresh(pr)
        topic = branch_state(self.host, name)
        require(topic['protected'] is False and topic['commit']['sha'] == head,
                reason + 'Topic branch is protected or changed. Reconcile before any update')
        self.before_write()
        verify_live_refs(self.host, s, pr, base)
        instructions = ('Recheck both pinned refs, holds and rewrite permission immediately before updating. '
                        'Stop on movement or conflicts. ')
        if mode == 'hosted-rebase':
            instructions += f'Authorized hosted update: {command} --rebase. '
        else:
            ref = 'refs/heads/' + name
            instructions += (f'From the clean inspected topic checkout, fetch the pinned target and run '
                             f'git rebase --gpg-sign {base}. Verify rewritten commits, signatures and checks. '
                             f'Recheck the refs before publishing with git push '
                             f'--force-with-lease={ref}:{head} origin HEAD:{ref}. ')
        raise Block(reason + instructions +
                    'Check out the new head and repeat validation and independent review')

    def external(self, state, pr):
        self.require_updated_branch(state, pr)
        require(state['reviewDecision'] in ('APPROVED', None), 'GitHub approval required')
        status = state['mergeStateStatus']
        require(status == 'CLEAN' or (status == 'UNSTABLE' and optional_instability(state)),
                'GitHub checks or protections unresolved')
        require(state['isInMergeQueue'] is False, 'PR is already queued')

    def binding(self, pr):
        return '<!-- auto/owned/' + task_key(self.scope, pr) + ' -->'

    def owner_binding(self, pr, digest):
        return f"<!-- auto/cleanup-owner/{pr['head']['sha']}/{digest} -->\n" + self.binding(pr)

    def gate_owner(self, body, pr):
        # A same-head record cannot be rebound to another checkout or scope.
        matches = re.findall(r'^<!-- auto/cleanup-owner/([0-9a-f]+)/([0-9a-f]{64}) -->$', body, re.M)
        current = [digest for head, digest in matches if head == pr['head']['sha']]
        if f"<!-- auto/cleanup-owner/{pr['head']['sha']}/" in body:
            require(len(current) == 1 and body.endswith(self.owner_binding(pr, current[0])),
                    'cleanup owner or task binding changed. Reconcile the original checkout')
            return current[0]
        return None

    def integration_binding(self, pr, integration):
        base, tree, method = integration
        return f"<!-- auto/integration/v1/{task_key(self.scope, pr)}/{base}/{tree}/{method} -->"

    def gate_integration(self, body, pr):
        prefix = '<!-- auto/integration/'
        if prefix not in body:
            return None
        matches = re.findall(r'^<!-- auto/integration/v1/([0-9a-f]{64})/([0-9a-f]{40})/'
                             r'([0-9a-f]{40})/(queue|merge|squash|rebase) -->$', body, re.M)
        require(body.count(prefix) == 1 and len(matches) == 1
                and matches[0][0] == task_key(self.scope, pr),
                'Invalid Gate 2 integration binding')
        return matches[0][1:]

    def complete(self, pr, mutate, integration=None):
        s = self.scope
        prove_merge(self.host, pr, s['target'])
        self.result.update(merged=True, next='cleanup')
        number = s['issue']
        issue = self.host.get(f'issues/{number}')
        self.check_issue(issue)
        gate, _ = self.comment(number, 'gate2')
        bound = gate.get('body', '').endswith(self.binding(pr))
        key = 'cleanup-' + str(pr['number']) + '-' + pr['head']['sha']
        prior, marker = self.comment(number, key)
        body = prior.get('body', '')
        owner = self.gate_owner(gate.get('body', ''), pr)
        # An explicitly supplied original token is trusted host evidence for
        # a pending legacy task. A bare historical completion is insufficient.
        token = s.get('cleanup_owner')
        if owner is None and bound and isinstance(token, str) and re.fullmatch(r'[0-9a-f]{64}', token):
            owner = hashlib.sha256(token.encode()).hexdigest()
        complete = body.startswith(marker + 'Complete.')
        if complete:
            require(owner and body.startswith(marker + f"Complete. Merged #{pr['number']} at `{pr['merge_commit_sha']}`.")
                    and body.endswith(self.owner_binding(pr, owner)),
                    'legacy or unverified cleanup receipt. Reconcile original owner')

        recorded = self.gate_integration(gate.get('body', ''), pr)
        if complete:
            require(self.gate_integration(body, pr) == recorded,
                    'Cleanup receipt integration binding differs from Gate 2')
        if integration is not None:
            require(recorded == integration, 'Gate 2 integration proof changed after submission')
        if recorded is not None:
            require(bound and owner, 'Missing authenticated Gate 2 integration ownership')
            verify_merge_tree(self.host, pr, *recorded)
        else:
            require(complete, 'Missing approved integration tree for merged PR. Reconcile before completion')

        self.result.update(closed=issue['state'] == 'closed')
        if issue['state'] != 'closed':
            # A lost close response may leave no cleanup record. Read the timeline
            # before retrying so a human reopening always wins over a retry.
            reason = 'issue reopened after merge. Preserve the new work'
            require(not prior and issue.get('state_reason') != 'reopened', reason)
            for event in self.host.all(f'issues/{number}/events'):
                if event['event'] == 'reopened':
                    require(event.get('created_at') and pr.get('merged_at')
                            and event['created_at'] < pr['merged_at'], reason)
        if complete:
            require(not any(x['name'] == self.branch for x in self.host.all('branches')),
                    'branch reappeared after cleanup. Preserve the new work')
        if mutate:
            require(bound, 'missing coordinator record for this exact task. Verify ownership before cleanup')
            if issue['state'] != 'closed':
                self.write('PATCH', f'issues/{number}', dict(state='closed', state_reason='completed'))
                issue = self.host.get(f'issues/{number}')
            require(issue['state'] == 'closed', 'issue closure not confirmed')
            self.result.update(closed=True)
            if not complete:
                plan_record, _ = self.comment(number, 'plan')
                decision = plan_record.get('body', '')
                if auto_issue.structured(s['plan']) or auto_issue.RECEIPT in decision:
                    description = auto_issue.completed(issue['body'] or '', decision, pr)
                    self.update_description(issue, description, closed=True)
            for item in (issue, pr):
                self.label(item, 'done')
        if complete:
            require(bound and self.result['closed'] and
                    (mutate or all(names(x) & STATES == {'status/done'} for x in (issue, pr))),
                    'verify the original coordinator, closed issue and labels')
            self.result.update(cleanup_complete=True, next='done')
            return
        if not mutate:
            return
        try:
            def authorized():
                self.before_write(require_closed=True)
            authorized()
            require(owner, 'missing original cleanup owner evidence. Reconcile original checkout')
            s['cleanup_owner_digest'] = owner
            resources = cleanup(self.host, s, pr, authorized)
        except Block as e:
            self.record(number, key, f"Pending after merge of #{pr['number']}. {e}")
            raise
        details = ', '.join(name + ' ' + status for name, status in resources.items())
        self.record(number, key, f"Complete. Merged #{pr['number']} at `{pr['merge_commit_sha']}`. "
                    f"Issue closed. Cleanup verified ({details}).\n\n"
                    + self.integration_binding(pr, recorded) + '\n' + self.owner_binding(pr, owner))
        self.result.update(cleanup_complete=True, next='done')


def main():
    parser = argparse.ArgumentParser(description='Advance one authorized Auto issue using verified GitHub state')
    parser.add_argument('action', choices=['status', 'start', 'draft', 'finish'])
    parser.add_argument('--scope', required=True, help='trusted absolute host scope file, or - for host stdin')
    args = parser.parse_args()
    try:
        raw = sys.stdin.read() if args.scope == '-' else outside_checkout(args.scope).read_text()
        scope = json.loads(raw)
        require(isinstance(scope, dict), 'scope must be an object')
        result = Work(scope).run(args.action)
    except (Block, OSError, ValueError) as e:
        result = {'schema': SCHEMA, 'blocked': str(e) if isinstance(e, Block) else 'invalid scope file'}
    print(json.dumps(result, sort_keys=True))
    return 1 if result['blocked'] else 0
