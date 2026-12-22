"""Exact-revision checks and cleanup for Auto worktrees and Git refs."""
from pathlib import Path
from urllib.parse import quote

from auto_host import git, require
from auto_cleanup import bind_cleanup_owner, require_cleanup_owner


def branch_state(host, name):
    state = host.get('branches/' + quote(name, safe=''))
    require(state['name'] == name, 'GitHub branch identity changed')
    return state


def prove_merge(host, pr, target):
    require(pr['merged'] is True and pr['state'] == 'closed' and pr['base']['ref'] == target,
            'PR has not merged into the requested branch')
    result = pr.get('merge_commit_sha')
    require(result, 'GitHub has not identified the resulting commit')
    tip = branch_state(host, target)['commit']['sha']
    compare = host.get(f'compare/{result}...{tip}')
    require(compare['status'] in ('identical', 'ahead') and compare['merge_base_commit']['sha'] == result,
            'merge result is not confirmed on ' + target)


def verify_merge_tree(host, pr, base, tree, method):
    result = pr['merge_commit_sha']
    commit = host.get('git/commits/' + result)
    require(commit['sha'] == result and commit['tree']['sha'] == tree,
            'Merged commit tree differs from approved integration tree. Reconcile before completion')
    if method in ('squash', 'merge'):
        require(commit['parents'] and commit['parents'][0]['sha'] == base,
                'Merged commit first parent differs from approved target. Reconcile before completion')


def verify_live_refs(host, scope, pr, base):
    require(branch_state(host, scope['target'])['commit']['sha'] == base
            and branch_state(host, pr['head']['ref'])['commit']['sha'] == pr['head']['sha'],
            'Published head or live target changed. Resume with fresh checks')


def verify_checkout(scope, pr, base=None):
    base = pr['base']['sha'] if base is None else base
    require(git('branch', '--show-current') == pr['head']['ref']
            and git('rev-parse', 'HEAD') == pr['head']['sha'], 'check out the published PR head')
    require(not git('status', '--porcelain', '--untracked-files=all'), 'checkout is dirty')
    if base != pr['base']['sha']:
        # Fetch the actual target without modifying the topic branch.
        git('fetch', '--no-tags', 'origin', 'refs/heads/' + scope['target'])
        require(git('rev-parse', 'FETCH_HEAD') == base, 'live target changed during fetch')
    if scope.get('paths') is not None:
        paths = scope['paths']
        require(isinstance(paths, list) and paths and all(isinstance(p, str) and p.strip('/') for p in paths),
                'empty or invalid path ownership')
        changed = git('diff', '--name-only', '-z', '--no-renames',
                      base + '...' + pr['head']['sha'], '--').split('\0')
        for name in filter(None, changed):
            require(any(name == p or name.startswith(p.rstrip('/') + '/') for p in paths),
                    'change outside assigned paths. Reconcile ownership with the coordinator')
    if scope.get('intent') != 'draft':
        return bind_cleanup_owner(scope, pr)


def _trees():
    trees = []
    for record in git('worktree', 'list', '--porcelain', '-z').strip('\0').split('\0\0'):
        tree = {}
        for field in record.split('\0'):
            key, _, value = field.partition(' ')
            tree[key] = value
        trees.append(tree)
    return trees


def prepare_tree(scope, branch, sha, before_write):
    """Only create the explicitly reserved path. Never repoint a checkout."""
    if not scope.get('worktree'):
        return
    path = Path(scope['worktree'])
    require(path.is_absolute() and path == path.resolve(), 'reserve a canonical, absolute worktree path')
    ref = 'refs/heads/' + branch
    existing = next((tree for tree in _trees() if tree.get('branch') == ref), None)
    if existing:
        require(Path(existing['worktree']).resolve() == path, 'branch already in another worktree')
        return
    require(not path.exists(), 'worktree path is occupied')
    before_write()
    git('fetch', '--no-tags', 'origin', ref)
    require(git('rev-parse', 'FETCH_HEAD') == sha, 'branch changed during checkout')
    tip = _local(ref)
    require(not tip or tip == sha, 'local branch has unpublished or different work')
    before_write()
    if tip:
        git('worktree', 'add', str(path), branch)
    else:
        git('worktree', 'add', '-b', branch, str(path), sha)
    require(git('-C', str(path), 'rev-parse', 'HEAD') == sha, 'verify the new worktree')


def _local(ref):
    value = git('for-each-ref', '--format=%(refname) %(objectname) %(symref)', ref)
    if not value:
        return ''
    fields = value.split()
    require(len(fields) == 2 and fields[0] == ref, 'preserve symbolic or ambiguous local ref')
    return fields[1]


def _remote(ref):
    line = git('ls-remote', '--refs', 'origin', ref)
    if not line:
        return ''
    sha, _, name = line.partition('\t')
    require(name == ref, 'ambiguous remote ref')
    return sha


def _owned_tree(scope, ref, head):
    """Validate both the path and branch. A release signal alone cannot remove a worktree."""
    reserved = scope.get('worktree')
    path = Path(reserved) if reserved else None
    if path:
        require(path.is_absolute() and path == path.resolve(), 'worktree location changed')
    for i, tree in enumerate(_trees()):
        here = Path(tree['worktree']).resolve()
        if tree.get('branch') != ref and here != path:
            continue
        require(i and here == path and tree.get('branch') == ref and tree['HEAD'] == head,
                'preserve user checkout, moved worktree or local commits')
        require(here != Path.cwd() and here not in Path.cwd().parents,
                'run cleanup from the coordinator checkout after releasing the worktree')
        require('locked' not in tree and 'prunable' not in tree, 'preserve locked or unavailable worktree')
        require(not git('-C', str(here), 'status', '--porcelain', '--untracked-files=all', '--ignored'),
                'preserve worktree with local, untracked or ignored files')
        return here
    require(path is None or not path.exists(), 'reserved path is no longer a task worktree')
    return None


def remove_resources(host, scope, pr, before_write):
    name, head = pr['head']['ref'], pr['head']['sha']
    ref = 'refs/heads/' + name
    require(scope.get('cleanup') is True and scope.get('released') is True,
            'coordinator must authorize cleanup and confirm the writer has stopped')
    require(pr['head']['repo']['full_name'].lower() == scope['repo'].lower()
            and name == scope.get('branch', 'issue/' + str(scope['issue']))
            and name not in (scope['target'], host.get('')['default_branch']), 'foreign or default branch')
    require(not scope.get('shared'), 'branch still shared by dependent work')
    owner_token = require_cleanup_owner(scope, pr)

    def authorized():
        before_write()
        require(require_cleanup_owner(scope, pr) == owner_token, 'cleanup owner changed')

    local, remote = _local(ref), _remote(ref)
    require(local in ('', head) and remote in ('', head), 'branch moved beyond the reviewed commit')
    owned = _owned_tree(scope, ref, head)
    if remote:
        branch = branch_state(host, name)
        require(branch['protected'] is False and branch['commit']['sha'] == head,
                'branch protected or changed')
        owner = scope['repo'].split('/')[0]
        require(not host.all('pulls', state='open', head=owner + ':' + name)
                and not host.all('pulls', state='open', base=name),
                'branch still used by another open PR')
        authorized()
        git('push', '--force-with-lease=' + ref + ':' + head, 'origin', ':' + ref)
        require(not _remote(ref), 'remote cleanup not confirmed')
    if owned:
        authorized()
        require(_owned_tree(scope, ref, head) == owned, 'worktree changed during cleanup')
        git('worktree', 'remove', str(owned))
    require(_owned_tree(scope, ref, head) is None, 'worktree removal not confirmed')
    if local:
        authorized()
        require(_owned_tree(scope, ref, head) is None, 'preserve newly checked out branch')
        git('update-ref', '--no-deref', '-d', ref, head)
    require(not _local(ref) and not _remote(ref), 'branch removal not confirmed')
    require(require_cleanup_owner(scope, pr) == owner_token, 'cleanup owner changed')
    return {key: 'removed' if old else 'absent'
            for key, old in [('remote', remote), ('local', local), ('worktree', owned)]}
