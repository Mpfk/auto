"""Regression tests for holds at every lifecycle mutation boundary."""
import importlib.machinery
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

import lifecycle


class Holds(lifecycle.Lifecycle):
    def test_builtin_hold_at_each_placement(self):
        for placement in ('parent', 'issue', 'pr'):
            with self.subTest(placement=placement):
                self.host = lifecycle.Host()
                item = getattr(self.host, placement)
                item['labels'].append({'name': 'Do-NoT-MeRgE'})
                self.assertTrue(self.command()['blocked'], 'explicit merge hold ignored')
                self.assertFalse(self.host.writes)
                item['labels'].pop()
                self.assertTrue(self.command()['cleanup_complete'])

    def test_hold_during_preflight_or_final_conditions(self):
        for placement in ('parent', 'issue', 'pr'):
            for stage in ('preflight', 'conditions'):
                with self.subTest(placement=placement, stage=stage):
                    self.host = lifecycle.Host()
                    item = getattr(self.host, placement)
                    def hold():
                        item['labels'].append({'name': 'hold'})
                        return len(self.host.writes)
                    boundary = []
                    def validate(*args):
                        if stage == 'preflight':
                            boundary.append(hold())
                        return self.proof
                    self.validate.side_effect = validate
                    original = self.host.graph
                    def graph(query, **variables):
                        if stage == 'conditions' and not boundary and any(
                                'auto/gate2/' in c['body'] for c in self.host.comments[7]):
                            boundary.append(hold())
                        return original(query, **variables)
                    self.host.graph = graph
                    self.assertTrue(self.command()['blocked'], 'late hold ignored')
                    self.assertFalse(self.host.pr['merged'])
                    self.assertEqual(len(self.host.writes), boundary[0], 'write after hold')
                    self.assertIn('hold', lifecycle.labels(item))

    def test_custom_hold(self):
        self.scope['hold_labels'] = ['Waiting for owner']
        self.host.pr['labels'].append({'name': 'WAITING FOR OWNER'})
        self.assertTrue(self.command()['blocked'])
        self.assertFalse(self.host.writes)

    def test_hook(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            subprocess.run(['git', 'init', '-q', '-b', 'issue/7', directory], check=True)
            # Make HEAD resolvable without creating a commit.
            subprocess.run(['git', '-C', directory, 'symbolic-ref', 'HEAD', 'refs/heads/issue/7'], check=True)
            subprocess.run(['git', '-C', directory, '-c', 'user.name=Fixture',
                            '-c', 'user.email=fixture@example.invalid', 'commit', '--allow-empty',
                            '-qm', 'fixture'], check=True)
            gh = path / 'gh'
            gh.write_text('#!/bin/bash\nprintf "%s\\n" status/in-progress "$FIXTURE_LABEL"\n')
            gh.chmod(0o755)
            hook = lifecycle.ROOT / '.githooks/pre-push.d/010-issue-status-consistency.sh'
            env = dict(os.environ, PATH=directory + os.pathsep + os.environ['PATH'])
            for label, expected in [('DO-NOT-MERGE', 1), ('custom', 0)]:
                result = subprocess.run(['bash', str(hook)], cwd=directory,
                                        env=dict(env, FIXTURE_LABEL=label), capture_output=True)
                self.assertEqual(result.returncode, expected, 'hook ignored explicit merge hold')

    def test_scheduler_siblings(self):
        coordinator = importlib.machinery.SourceFileLoader(
            'coordinator', str(lifecycle.ROOT / 'bin/auto-coordinate')).load_module()
        children = [dict(issue=i, writer=str(i), paths=[str(i)]) for i in (7, 9)]
        self.host.issue['labels'].append({'name': 'DO-NOT-MERGE'})
        state = self.command('status')
        self.assertEqual(coordinator.schedule(children, {7: state}, {})['ready'], [9])
        self.host.issue['labels'].pop()
        self.assertEqual(coordinator.schedule(children, {7: self.command('status')}, {})['ready'], [7, 9])


if __name__ == '__main__':
    unittest.main()
