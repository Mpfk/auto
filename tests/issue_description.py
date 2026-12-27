"""The coordinator must carry the evidence through to the actual GitHub body."""
import copy
import json
import os
from pathlib import Path
import sys
import unittest

if runtime := os.environ.get('AUTO_ISSUE_RUNTIME'):
    sys.path.insert(0, runtime)
    import auto_work  # Bind the exported runtime before loading the GitHub fixture.

import lifecycle
from lifecycle import auto, RESULT


def example():
    return dict(
        scope='Keep keyboard navigation available after closing search.',
        problem='Closing search strands keyboard users in a hidden field.',
        background='The search overlay shipped with the new list in #2.',
        research=[dict(finding='Escape hides the overlay without restoring focus.',
                       source='src/search.py:42 (dismiss)', confidence='high'),
                  dict(finding='Tab skips the selected row after dismissal.',
                       source='tests/test_search.py::test_escape', confidence='medium')],
        constraints='The selected row can disappear during filtering.',
        tenets='Preserve the offline keyboard workflow.',
        alternatives='Focusing the first row loses the selection on long lists.',
        decision='Restore the invoking row because Escape currently leaves focus hidden.',
        questions=[dict(question='What if the row disappeared?', status='resolved',
                        reason='The list itself can receive focus.'),
                   dict(question='Which older browsers lose selection?', status='nonblocking',
                        reason='Both paths use the existing focus helper.')],
        steps=['Reproduce Escape with a keyboard test.', 'Restore focus on dismissal.'],
        criteria=[dict(outcome='Escape restores the invoking row.', test='test_escape'),
                  dict(outcome='A deleted row falls back to the list.', test='test_deleted')],
        tests='python3 -m unittest tests.test_search', risks='The fallback could steal focus.',
        recovery='Revert the dismissal handler change.')


class Description(unittest.TestCase):
    mock = lifecycle.Lifecycle.mock
    command = lifecycle.Lifecycle.command

    def setUp(self):
        lifecycle.Lifecycle.setUp(self)
        self.legacy = self.scope['plan']
        self.scope.update(plan=example(), paths=['src/search.py', 'tests/test_search.py'])

    def start(self):
        result = self.command('start')
        self.assertIsNone(result['blocked'], result)
        return self.host.issue['body']

    def test_placeholder(self):
        self.scope['plan'] = dict(self.legacy, research='**TBD**')
        self.assertTrue(self.command('start')['blocked'], 'Gate 1 accepted placeholder research')
        self.assertFalse(self.host.writes)

    def test_new_issue_requires_evidence_even_with_six_old_strings(self):
        self.host.pr = self.host.issue = None
        self.scope.pop('issue')
        self.scope['plan'] = self.legacy
        self.assertTrue(self.command('start')['blocked'])
        self.assertFalse(self.host.writes)

    def test_new_issue_and_gate_receipt(self):
        self.host.pr = self.host.issue = None
        self.scope.pop('issue')
        self.host.branches.pop('issue/7')
        body = self.start()
        self.assertEqual(body, self.host.writes[0][2]['body'])
        for expected in ('## Summary', '## Problem', '## Background', '## Research',
                         '### Key findings', 'src/search.py:42', 'medium', '### Constraints',
                         '## Alternatives', '## Decision', '### Open questions', 'nonblocking',
                         '1. Reproduce Escape', '2. Restore focus', '- [ ] Escape restores',
                         'test_escape', 'test_deleted', '## Validation', '## Risks',
                         'Revert the dismissal', 'Part of #4', 'author', 'tests/test_search.py'):
            self.assertIn(expected, body)
        self.assertIn('Gate 1', self.host.comments[7][0]['body'])
        self.assertNotIn('src/search.py:42', self.host.comments[7][0]['body'])
        self.assertEqual(self.start(), body)

    def test_bad_inputs_never_write(self):
        for key in ('scope', 'problem', 'background', 'constraints', 'alternatives',
                    'decision', 'tenets', 'risks', 'recovery', 'tests'):
            with self.subTest(key=key):
                self.scope['plan'] = dict(example(), **{key: 'TODO'})
                self.assertTrue(self.command('start')['blocked'])
        for changes in (dict(research=[]), dict(criteria=[]), dict(steps=['...']),
                        dict(depth='tiny'), dict(questions=None), dict(questions=[dict(
                            question='Which library?', status='blocking', reason='Unknown')]),
                        dict(decision='<!-- auto/description/v1 -->'), dict(steps='just fix it')):
            self.scope['plan'] = dict(example(), **changes)
            self.assertTrue(self.command('start')['blocked'])
        for key, field in [('research', 'source'), ('research', 'finding'), ('research', 'confidence'),
                           ('criteria', 'outcome'), ('criteria', 'test'), ('questions', 'reason')]:
            self.scope['plan'] = example()
            self.scope['plan'][key][0][field] = 'TBD'
            self.assertTrue(self.command('start')['blocked'])
        self.assertFalse(self.host.writes)

    def test_routine_has_a_shorter_path(self):
        plan = self.scope['plan']
        plan.update(depth='routine', questions=[])
        for key in ('background', 'alternatives', 'constraints'):
            del plan[key]
        body = self.start()
        self.assertNotIn('## Alternatives', body)
        self.assertIn('src/search.py:42', body)
        self.assertIn('test_deleted', body)

    def test_replan_preserves_surroundings_and_retries(self):
        original = '<!-- auto.finding/v1 abc -->\r\nReported by Sam.'
        self.host.issue['body'] = original
        first = self.start()
        self.assertTrue(first.startswith(original))
        self.host.issue['body'] += '\n\nNew information from a reader.'
        self.scope['plan']['decision'] = 'Restore focus on close for both keyboard and mouse.'
        self.host.fail_after = 'issues/7'
        self.assertTrue(self.command('draft')['blocked'])
        updated = self.start()
        self.assertTrue(updated.startswith(original))
        self.assertTrue(updated.endswith('New information from a reader.'))
        self.assertIn('both keyboard and mouse', updated)
        self.assertNotIn('because Escape', updated)
        self.assertEqual(updated.count('## Research'), 1)
        writes = len(self.host.writes)
        self.start()
        self.assertEqual(len(self.host.writes), writes)

    def test_never_overwrite_ambiguous_or_human_edits(self):
        body = self.start()
        self.scope['plan']['decision'] = 'Use the shared focus helper to handle dismissal.'
        for changed in (body + body, body[:-6], 'Human replacement',
                        body.replace('test_escape', 'my_test'), body.replace('[ ]', '[x]')):
            self.host.issue['body'] = changed
            self.assertTrue(self.command('start')['blocked'])
            self.assertEqual(self.host.issue['body'], changed)
        self.host.comments[7][0]['user']['login'] = 'someone-else'
        self.host.issue['body'] = body
        self.assertTrue(self.command('start')['blocked'])
        self.assertEqual(self.host.issue['body'], body)

    def test_detect_change_during_write_checks(self):
        original = auto.Work.before_write
        def race(work, *args, **kwargs):
            original(work, *args, **kwargs)
            self.host.issue['body'] = 'Concurrent human edit'
        with unittest.mock.patch.object(auto.Work, 'before_write', race):
            self.assertTrue(self.command('start')['blocked'])
        self.assertEqual(self.host.issue['body'], 'Concurrent human edit')
        self.assertFalse(self.host.writes)

    def test_read_only_and_held(self):
        for action in ('status', 'start'):
            self.host.issue['labels'].append({'name': 'hold'})
            self.assertTrue(self.command(action)['blocked'])
        self.host.issue['labels'] = []
        self.assertFalse(self.command('status')['blocked'])
        self.scope['intent'] = 'plan'
        self.assertEqual(self.command('start')['next'], 'read-only')
        self.assertFalse(self.host.writes)

    def test_outcome_is_verified_and_distinct_from_cleanup(self):
        self.start()
        self.clean.side_effect = auto.Block('worktree occupied')
        result = self.command()
        self.assertTrue(result['merged'], result)
        self.assertFalse(result['cleanup_complete'])
        body = self.host.issue['body']
        self.assertIn('## Outcome', body)
        self.assertIn('#8', body)
        self.assertIn(RESULT, body)
        self.assertNotIn('Cleanup verified', body)
        self.clean.side_effect = None
        self.assertTrue(self.command()['cleanup_complete'])
        self.assertEqual(self.host.issue['body'], body)

    def test_unverified_merge_never_claims_outcome(self):
        self.start()
        self.host.proven = False
        self.assertTrue(self.command()['blocked'])
        self.assertNotIn('## Outcome', self.host.issue['body'])

    def test_documented_example_is_executable(self):
        path = Path(auto.__file__).resolve().parents[1] / 'docs/auto/lifecycle.md'
        scope = json.loads(path.read_text().split('```json')[1].split('```')[0])
        body = auto.plan_text(scope)
        self.assertIn('### Key findings', body)
        self.assertIn('- [ ]', body)


if __name__ == '__main__':
    unittest.main()
