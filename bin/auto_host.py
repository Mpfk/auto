"""Shared, fail-closed GitHub transport and trusted-host adapter boundary."""
import json
from pathlib import Path
import re
import subprocess
from urllib.parse import urlencode


HOLDS = frozenset({
    'hold', 'on hold', 'do not merge', 'do-not-merge', 'blocked',
    'status/hold', 'status/blocked', 'status/cancelled',
})


def holds(item, custom=()):
    held = HOLDS | {name.casefold() for name in custom}
    return any(label['name'].casefold() in held for label in item.get('labels', []))


class Block(RuntimeError):
    """The coordinator must resolve this condition before advancing."""


def require(value, reason):
    if not value:
        raise Block(reason)


def git(*args):
    result = subprocess.run(['git', *args], capture_output=True, text=True)
    require(not result.returncode, 'git ' + args[0] + ' failed. Verify repository access and local Git state')
    return result.stdout.rstrip('\n')


def verify_origin(repo):
    """Both fetch and push must address exactly this repository, even with pushurl."""
    require(re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', repo), 'invalid GitHub repository')
    for flags in ((), ('--push',)):
        url = git('remote', 'get-url', *flags, '--all', 'origin')
        expected = r'(?:git@github\.com:|ssh://git@github\.com/|https://github\.com/)'
        require(re.fullmatch(expected + re.escape(repo) + r'(?:\.git)?/?', url, re.I),
                'origin fetch and push must identify only ' + repo + ' on github.com')


def outside_checkout(filename):
    path = Path(filename)
    require(path.is_absolute() and path.is_file(), 'expected an absolute trusted file outside the checkout')
    path = path.resolve()
    for field in git('worktree', 'list', '--porcelain', '-z').split('\0'):
        if field.startswith('worktree '):
            require(Path(field[9:]).resolve() not in path.parents,
                    'host policy and adapters must be outside all project worktrees')
    return path


def adapter_call(filename, request):
    path = outside_checkout(filename)
    result = subprocess.run([str(path)], input=json.dumps(request), text=True,
                            capture_output=True, timeout=300, cwd=path.parent)
    require(not result.returncode, 'trusted host adapter failed. Verify its capability and authentication')
    return json.loads(result.stdout)


class GitHub:
    """Small CLI/host bridge. Relative endpoints are anchored to the authorized repository."""

    def __init__(self, repo, transport=None):
        require(re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', repo), 'invalid repository')
        self.repo = repo
        self.transport = transport

    def _api(self, method, path, data=None):
        if not path.startswith('/'):
            path = '/repos/' + self.repo + ('/' + path if path else '')
        if self.transport:
            return adapter_call(self.transport, {'method': method, 'path': path, 'data': data})
        cmd = ['gh', 'api', '--hostname', 'github.com', '--method', method, path.lstrip('/')]
        if data is not None:
            cmd += ['--input', '-']
        try:
            result = subprocess.run(cmd, input=json.dumps(data) if data is not None else '',
                                    capture_output=True, text=True, timeout=90)
        except FileNotFoundError:
            raise Block('Install and authenticate gh or configure the host GitHub transport') from None
        require(not result.returncode,
                f'GitHub {method} {path.split("?")[0]} failed. Check access, then read back state before retry')
        return json.loads(result.stdout) if result.stdout.strip() else None

    def get(self, path):
        return self._api('GET', path)

    def all(self, path, **params):
        rows = []
        page = 1
        while True:
            batch = self.get(path + '?' + urlencode(dict(params, page=page, per_page=100)))
            require(isinstance(batch, list), 'incomplete list for ' + path)
            rows.extend(batch)
            if len(batch) < 100:
                return rows
            page += 1

    def write(self, method, path, data=None):
        return self._api(method, path, data)

    def graph(self, query, **variables):
        result = self._api('POST', '/graphql', {'query': query, 'variables': variables})
        require(isinstance(result, dict) and isinstance(result.get('data'), dict)
                and result['data'] and not result.get('errors'), 'GitHub GraphQL operation incomplete')
        return result['data']

    def check_hold_snapshot(self, issues, prs, revision=None):
        """Read all relevant labels together through the authenticated transport."""
        fields = []
        expected = {}
        for kind, prefix, items in (('Issue', 'issue', issues), ('PullRequest', 'pr', prs)):
            for number, custom in items.items():
                require(type(number) is int and number > 0, 'invalid snapshot issue or PR number')
                alias = prefix + str(number)
                endpoint = 'issue' if kind == 'Issue' else 'pullRequest'
                reason = 'stateReason' if kind == 'Issue' else ''
                if kind == 'PullRequest' and number == revision:
                    reason = ('isDraft isInMergeQueue headRefOid baseRefOid headRefName baseRefName '
                              'headRef { name target { oid } repository { nameWithOwner } } '
                              'baseRef { name target { oid } repository { nameWithOwner } }')
                fields.append(f'{alias}: {endpoint}(number:{number}) {{'
                              f' __typename number state {reason}'
                              ' labels(first:100) { totalCount nodes { name } pageInfo { hasNextPage } } }')
                expected[alias] = (kind, number, custom)
        if not expected:
            return {}
        owner, name = self.repo.split('/')
        result = self.graph('query($owner:String!, $name:String!) {'
                            ' repository(owner:$owner, name:$name) { nameWithOwner ' +
                            ' '.join(fields) + ' } }', owner=owner, name=name)
        repo = result.get('repository')
        require(isinstance(repo, dict) and isinstance(repo.get('nameWithOwner'), str)
                and repo['nameWithOwner'].casefold() == self.repo.casefold(),
                'hold snapshot repository identity mismatch')
        for alias, (kind, number, custom) in expected.items():
            node = repo.get(alias)
            require(isinstance(node, dict) and node.get('__typename') == kind
                    and type(node.get('number')) is int and node['number'] == number,
                    'hold snapshot item identity mismatch')
            valid_states = ('OPEN', 'CLOSED') if kind == 'Issue' else ('OPEN', 'CLOSED', 'MERGED')
            require(node.get('state') in valid_states and
                    (kind != 'Issue' or ('stateReason' in node and
                     node['stateReason'] in (None, 'COMPLETED', 'NOT_PLANNED', 'REOPENED'))),
                    'hold snapshot state incomplete')
            require(kind != 'Issue' or node['stateReason'] != 'NOT_PLANNED',
                    'explicit hold or cancellation')
            labels = node.get('labels')
            require(isinstance(labels, dict) and isinstance(labels.get('nodes'), list)
                    and isinstance(labels.get('pageInfo'), dict)
                    and labels['pageInfo'].get('hasNextPage') is False
                    and type(labels.get('totalCount')) is int
                    and labels['totalCount'] == len(labels['nodes'])
                    and all(isinstance(label, dict) and isinstance(label.get('name'), str)
                            for label in labels['nodes']), 'hold snapshot labels incomplete')
            require(not holds({'labels': labels['nodes']}, custom), 'explicit hold or cancellation')
        return {alias: repo[alias] for alias in expected}
