"""Coordinator mutation boundaries using only in-memory GitHub records."""
import copy
import re
import runpy
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import patch
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'bin'))
import auto_host

API = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'bin/auto-coordinate'))


class Host:
    def __init__(self):
        self.records = {f'issues/{n}': dict(number=n, state='open', labels=[],
                                           title='other', body='') for n in (4, 7, 9, 12)}
        self.records['pulls/8'] = dict(number=8, state='open', labels=[])
        self.notes = {}
        self.writes = []
        self.reads = {}
        self.snapshots = []
        self.timeline = []
        self.on_read = lambda path, count: None
        self.repo = 'demo/project'
        self.ticket = None

    def get(self, path):
        if path == '/user':
            return dict(login='sam')
        self.reads[path] = self.reads.get(path, 0) + 1
        self.on_read(path, self.reads[path])
        return copy.deepcopy(self.records[path])

    def all(self, path, **params):
        if path == 'issues':
            return [copy.deepcopy(self.records['issues/12'])] if self.ticket else []
        return copy.deepcopy(self.notes.get(path, []))

    def write(self, method, path, data):
        self.writes.append((method, path, data))
        self.timeline.append(('write', path))
        if path == 'issues':
            self.ticket = True
            self.records['issues/12'].update(data)
        else:
            self.notes.setdefault(path, []).append(dict(user=dict(login='sam'), **data))

    def hold(self, path, label='hold'):
        self.records[path]['labels'].append(dict(name=label))


class SnapshotHost(Host):
    check_hold_snapshot = auto_host.GitHub.check_hold_snapshot

    def graph(self, query, **variables):
        owner, name = self.repo.split('/')
        assert variables == dict(owner=owner, name=name)
        aliases = {}
        for alias, kind, number in re.findall(r'(\w+): (issue|pullRequest)\(number:(\d+)\)', query):
            path = ('issues/' if kind == 'issue' else 'pulls/') + number
            record = self.records[path]
            labels = copy.deepcopy(record['labels'])
            aliases[alias] = dict(number=int(number), state=record['state'].upper(),
                                  stateReason=(record.get('state_reason') or '').upper() or None,
                                  __typename='Issue' if kind == 'issue' else 'PullRequest',
                                  labels=dict(nodes=labels, totalCount=len(labels),
                                              pageInfo=dict(hasNextPage=False)))
        self.snapshots.append(set(aliases))
        self.timeline.append(('snapshot', set(aliases)))
        return dict(repository=dict(nameWithOwner=self.repo, **aliases))


class CoordinatorHolds(unittest.TestCase):
    def setUp(self):
        self.req = dict(schema='auto.request/v1', repo='demo/project', target='main',
                        requester='sam', coordinator='sam', intent='implement', parent=4,
                        grant=dict(repo='demo/project', requester='sam', implement=True,
                                   file_findings=True))
        self.jobs = {n: dict(issue=n, writer=str(n), paths=[str(n)],
                             hold_labels=['waiting']) for n in (7, 9)}

    def claim(self, host, number=7):
        def inspect(req):
            return self.jobs, {n: dict(pr=8 if n == 7 else None)
                               for n in self.jobs}
        with patch.object(auto_host, 'GitHub', return_value=host), \
                patch.object(auto_host, 'verify_origin'), \
                patch.dict(API['coordinate'].__globals__, inspect_children=inspect):
            return API['coordinate'](self.req, Namespace(action='claim', issue=number,
                                                         evidence=None))

    def repair(self, host):
        req = dict(self.req, issue=7, hold_labels=['waiting'],
                   finding=dict(component='csv', symptom='drops rows', reproduction='export',
                                criteria='rows preserved', sensitive=False))
        return API['repair'](host, req, 'sam', None)

    def blocked(self, operation):
        try:
            operation()
        except (ValueError, auto_host.Block):
            return True
        return False

    def test_child_hold_during_final_parent_read(self):
        for cls in (Host, SnapshotHost):
            with self.subTest(host=cls.__name__):
                host = cls()
                host.on_read = lambda path, count: (
                    host.hold('issues/7') if path == 'issues/4' and count == 3 else None)
                self.blocked(lambda: self.claim(host))
                self.assertFalse(host.writes, 'FAIL: late child hold permitted assignment')
                self.claim(host, 9)
                host.records['issues/7']['labels'].clear()
                self.claim(host)

    def test_parent_hold_during_source_read_before_creation(self):
        for cls in (Host, SnapshotHost):
            with self.subTest(host=cls.__name__):
                host = cls()
                host.on_read = lambda path, count: (
                    host.hold('issues/4') if path == 'issues/7' and count == 2 else None)
                self.blocked(lambda: self.repair(host))
                self.assertFalse(host.writes, 'FAIL: late parent hold permitted ticket creation')
                host.records['issues/4']['labels'].clear()
                self.repair(host)
                self.assertEqual([w[1] for w in host.writes], ['issues', 'issues/7/comments'])

    def test_assignment_snapshot(self):
        for path, label in [('issues/4', 'WAITING'), ('pulls/8', 'WAITING'),
                            ('issues/7', 'hold'), (None, None)]:
            with self.subTest(path=path):
                host = SnapshotHost()
                if path:
                    original = host.graph
                    def graph(query, **variables):
                        host.hold(path, label)
                        return original(query, **variables)
                    host.graph = graph
                self.assertEqual(self.blocked(lambda: self.claim(host)), bool(path))
                self.assertTrue(host.snapshots, 'FAIL: missing final hold snapshot')
                self.assertEqual(host.snapshots[-1], {'issue4', 'issue7', 'pr8'})
                self.assertEqual(bool(host.writes), not path)

    def test_reciprocal_snapshots_and_completed_origin(self):
        for held in (None, 'issues/12', 'issues/4'):
            with self.subTest(held=held):
                host = SnapshotHost()
                host.ticket = True
                host.records['issues/12']['title'] = 'csv drops rows'
                host.records['issues/7'].update(state='closed', state_reason='completed')
                if held:
                    original = host.graph
                    def graph(query, **variables):
                        if 'issue12:' in query:
                            host.hold(held, 'waiting')
                        return original(query, **variables)
                    host.graph = graph
                self.assertEqual(self.blocked(lambda: self.repair(host)), bool(held))
                self.assertTrue(host.snapshots, 'FAIL: missing final hold snapshot')
                self.assertEqual(host.snapshots[-1], {'issue4', 'issue7', 'issue12'})
                self.assertEqual([w[1] for w in host.writes], [] if held else
                                 ['issues/12/comments', 'issues/7/comments'])
                if not held:
                    for index, (action, path) in enumerate(host.timeline):
                        if action == 'write':
                            self.assertEqual(host.timeline[index - 1],
                                             ('snapshot', {'issue4', 'issue7', 'issue12'}))

    def test_cross_repository_links(self):
        source, target = SnapshotHost(), SnapshotHost()
        target.repo = 'demo/tracker'
        target.timeline = source.timeline
        target.ticket = True
        target.records['issues/12']['title'] = 'csv drops rows'
        req = dict(self.req, issue=7, grant=dict(self.req['grant'], tracker=target.repo),
                   finding=dict(component='csv', symptom='drops rows', reproduction='export',
                                criteria='rows preserved', sensitive=False, tracker=target.repo))
        with patch.object(auto_host, 'GitHub', return_value=target) as constructor:
            API['repair'](source, req, 'sam', '/trusted/transport')
            constructor.assert_called_once_with(target.repo, transport='/trusted/transport')
        self.assertEqual(source.timeline[-6:], [
            ('snapshot', {'issue4', 'issue7'}), ('snapshot', {'issue12'}),
            ('write', 'issues/12/comments'), ('snapshot', {'issue12'}),
            ('snapshot', {'issue4', 'issue7'}), ('write', 'issues/7/comments')])

    def test_assignment_state_changes(self):
        for path, state, reason in [('issues/7', 'closed', 'completed'),
                                    ('issues/7', 'closed', 'not_planned'),
                                    ('pulls/8', 'merged', None)]:
            with self.subTest(path=path, state=state, reason=reason):
                host = SnapshotHost()
                host.records[path].update(state=state, state_reason=reason)
                self.assertTrue(self.blocked(lambda: self.claim(host)))
                self.assertFalse(host.writes)
                self.claim(host, 9)


if __name__ == '__main__':
    unittest.main()
