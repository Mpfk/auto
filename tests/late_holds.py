"""Late holds at the final read and parent acceptance boundaries."""
import copy
import sys
import unittest
from unittest.mock import patch

import lifecycle
from auto_host import Block, GitHub
from coordinator_test import Coordination, FakeGitHub, child


class WorkHolds(lifecycle.Lifecycle):
    def test_final_parent_read(self):
        for held in (True, False):
            with self.subTest(held=held):
                self.host = lifecycle.Host()
                original_graph = self.host.graph
                original_get = self.host.get
                armed = False

                def graph(query, **variables):
                    nonlocal armed
                    if 'mutation' not in query and any(
                            'auto/gate2/' in c['body'] for c in self.host.comments[7]):
                        armed = True
                    return original_graph(query, **variables)

                def get(path):
                    result = original_get(path)
                    if held and armed and path == 'issues/4':
                        self.host.issue['labels'].append({'name': 'hold'})
                    return result

                self.host.graph = graph
                self.host.get = get
                result = self.command()
                self.assertEqual(self.host.pr['merged'], not held,
                                 'FAIL: hold during final parent read permitted merge')
                self.assertEqual(bool(result['blocked']), held)


class ParentHolds(Coordination):
    def test_acceptance_lookup(self):
        for timing in ('before-comment', 'after-comment', 'never'):
            with self.subTest(timing=timing):
                gh = FakeGitHub()
                jobs = {1: child(1, 'server'), 2: child(2, 'docs')}
                states = {i: dict(merged=True, closed=True, cleanup_complete=True) for i in jobs}
                original = gh.all

                def lookup(path, **params):
                    if path.endswith('/comments') and (
                            timing == 'before-comment' or
                            timing == 'after-comment' and gh.notes):
                        states[2]['blocked'] = 'hold'
                    return original(path, **params)

                gh.all = lookup
                fn = self.api['close_parent']
                req = dict(self.request, parent=4, combined=[sys.executable, '-c', 'exit(0)'])
                with patch.dict(fn.__globals__, {
                        'git': lambda cmd, *a: 'head' if cmd == 'rev-parse' else '',
                        'inspect_children': lambda req: (jobs, copy.deepcopy(states))}):
                    try:
                        fn(req, gh, 'sam', gh.parent, jobs)
                    except (ValueError, Block):
                        if timing == 'never':
                            raise
                self.assertEqual(len(gh.notes), int(timing != 'before-comment'),
                                 'FAIL: held child permitted acceptance comment')
                self.assertEqual(gh.closes, int(timing == 'never'),
                                 'FAIL: held child permitted parent closure')


class Snapshot(unittest.TestCase):
    def test_authenticated_snapshot(self):
        def node(number, kind):
            return dict(number=number, __typename=kind, state='OPEN',
                        stateReason=None, labels=dict(totalCount=0, nodes=[],
                                                      pageInfo=dict(hasNextPage=False)))

        clean = dict(data=dict(repository=dict(nameWithOwner='org/project',
                                                issue7=node(7, 'Issue'),
                                                issue4=node(4, 'Issue'),
                                                pr8=node(8, 'PullRequest'))))
        host = GitHub('org/project', transport='/simulated/transport')
        for fault in ('none', 'hold', 'custom', 'missing', 'page', 'count',
                      'identity', 'type', 'repository', 'errors', 'cancelled'):
            with self.subTest(fault=fault):
                response = copy.deepcopy(clean)
                repo = response['data']['repository']
                labels = repo['issue7']['labels']
                if fault in ('hold', 'custom'):
                    labels.update(totalCount=1, nodes=[dict(name='HOLD' if fault == 'hold' else 'WAIT')])
                elif fault == 'missing':
                    del repo['pr8']
                elif fault == 'page':
                    labels['pageInfo']['hasNextPage'] = True
                elif fault == 'count':
                    labels['totalCount'] = 1
                elif fault == 'identity':
                    repo['issue7']['number'] = 9
                elif fault == 'type':
                    repo['pr8']['__typename'] = 'Issue'
                elif fault == 'repository':
                    repo['nameWithOwner'] = 'other/project'
                elif fault == 'errors':
                    response['errors'] = [{'message': 'partial'}]
                elif fault == 'cancelled':
                    repo['issue7'].update(state='CLOSED', stateReason='NOT_PLANNED')
                with patch('auto_host.adapter_call', return_value=response) as transport:
                    if fault == 'none':
                        host.check_hold_snapshot({7: ['wait'], 4: []}, {8: []})
                    else:
                        with self.assertRaises(Block):
                            host.check_hold_snapshot({7: ['wait'], 4: []}, {8: []})
                    transport.assert_called_once()
                    request = transport.call_args.args[1]
                    self.assertEqual((request['method'], request['path']), ('POST', '/graphql'))
                    query = request['data']['query']
                    self.assertNotIn('mutation', query)
                    for alias in ('issue7:', 'issue4:', 'pr8:'):
                        self.assertIn(alias, query)


if __name__ == '__main__':
    suite = unittest.TestSuite([WorkHolds('test_final_parent_read'),
                                ParentHolds('test_acceptance_lookup'),
                                Snapshot('test_authenticated_snapshot')])
    sys.exit(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())
