#!/usr/bin/env bash
# A plan can change while validation or external reviews run.
set -eu
cd "$(dirname "$0")/.."
python3 -B - <<'PY'
import sys
import unittest
sys.path.insert(0, 'tests')
import issue_description
from lifecycle import auto


class ReviewPlan(unittest.TestCase):
    mock = issue_description.Description.mock
    command = issue_description.Description.command
    start = issue_description.Description.start
    setUp = issue_description.Description.setUp

    def change_during_checks(self, change):
        self.start()
        def validate(*args):
            change()
            return self.proof
        self.validate.side_effect = validate
        return self.command()

    def test_missing_plan_receipt(self):
        result = self.change_during_checks(self.host.comments[7].clear)
        self.assertFalse(result['merged'], 'Gate 1 vanished during preflight but Auto merged')
        self.assertTrue(result['blocked'])
        self.assertTrue(self.host.pr['draft'])

    def test_changed_body(self):
        result = self.change_during_checks(lambda: self.host.issue.update(body='new user request'))
        self.assertTrue(result['blocked'])
        self.assertFalse(self.host.pr['merged'])
        self.assertEqual(self.host.issue['body'], 'new user request')

    def test_late_edit_after_gate_2(self):
        original = self.host.write
        def edit(method, path, data=None):
            value = original(method, path, data)
            if 'auto/gate2/' in str(data):
                self.host.issue['body'] = 'A conflicting plan'
            return value
        self.host.write = edit
        self.assertTrue(self.command()['blocked'])
        self.assertFalse(self.host.pr['merged'])

    def test_surrounding_notes_survive(self):
        def note():
            self.host.issue['body'] += '\nReporter note'
        self.assertTrue(self.change_during_checks(note)['cleanup_complete'])
        self.assertTrue(self.host.issue['body'].endswith('Reporter note'))

    def test_missing_receipt_after_merge(self):
        original = self.host.write
        def remove(method, path, data=None):
            result = original(method, path, data)
            if path == 'pulls/8/merge':
                self.host.comments[7][:] = [c for c in self.host.comments[7]
                                            if 'auto/plan/v1' not in c['body']]
            return result
        self.host.write = remove
        result = self.command()
        self.assertTrue(result['merged'])
        self.assertTrue(result['blocked'])
        self.clean.assert_not_called()

    def test_historical_cleanup_preserves_existing_inputs(self):
        self.scope['plan'] = self.legacy
        self.clean.side_effect = auto.Block('worktree occupied')
        self.assertTrue(self.command()['merged'])
        self.clean.side_effect = None
        self.scope['plan']['risks'] = 'None'
        self.assertTrue(self.command()['cleanup_complete'])


unittest.main()
PY
