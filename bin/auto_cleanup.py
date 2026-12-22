"""Checkout-local evidence for cleanup of an exact reviewed task."""
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import tempfile

from auto_host import git, require


def _record(scope, pr):
    fields = [scope['repo'], scope['target'], scope['issue'], scope.get('parent'),
              pr['number'], pr['head']['sha'], pr['head']['ref'], scope.get('worktree')]
    key = hashlib.sha256(json.dumps(fields, sort_keys=True).encode()).hexdigest()
    common = Path(git('rev-parse', '--path-format=absolute', '--git-common-dir'))
    return common / 'auto-cleanup' / key


def require_cleanup_owner(scope, pr):
    """Read existing evidence only. Absence cannot prove local cleanup."""
    path = _record(scope, pr)
    try:
        token = path.read_text().strip()
    except (OSError, UnicodeError):
        token = ''
    require(re.fullmatch(r'[0-9a-f]{64}', token), 'cleanup owner unavailable. Resume from the original checkout')
    expected = scope.get('cleanup_owner')
    require(expected is None or token == expected, 'cleanup owner differs from the original checkout')
    expected_digest = scope.get('cleanup_owner_digest')
    require(expected_digest is None or hashlib.sha256(token.encode()).hexdigest() == expected_digest,
            'cleanup owner differs from the original checkout')
    return token


def bind_cleanup_owner(scope, pr):
    """Persist immutable evidence before merge, shared by linked worktrees."""
    require(pr['state'] == 'open' and pr['merged'] is False,
            'cannot establish cleanup ownership after merge')
    path = _record(scope, pr)
    if scope.get('cleanup_owner') is not None or scope.get('cleanup_owner_digest') is not None or path.exists():
        return require_cleanup_owner(scope, pr)
    path.parent.mkdir(mode=0o700, exist_ok=True)
    # Publish complete contents atomically. A competing attempt in this
    # common directory must use the existing evidence.
    with tempfile.NamedTemporaryFile(mode='w', dir=path.parent) as pending:
        pending.write(secrets.token_hex(32) + '\n')
        pending.flush()
        os.fsync(pending.fileno())
        try:
            os.link(pending.name, path)
        except FileExistsError:
            pass
    return require_cleanup_owner(scope, pr)
