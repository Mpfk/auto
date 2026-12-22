"""Recovery records must enforce holds before lifecycle advancement."""
import unittest

from lifecycle import Host, REPO, auto


class HeldRecords(unittest.TestCase):
    def recovery(self, branch):
        host = Host()
        scope = dict(schema='auto.work/v1', repo=REPO, issue=7, target='main',
                     intent='implement', requester='owner', writer='author',
                     parent=4, hold_labels=['Wait for owner'],
                     grant=dict(repo=REPO, requester='owner', implement=True))
        if branch is not None:
            scope['branch'] = branch
            host.pr['head']['ref'] = branch
        return host, auto.Work(scope, host)

    def record(self, work, message):
        try:
            work.record(7, 'gate2', message)
        except AttributeError as error:
            self.fail(f'FAIL: direct recovery record requires lifecycle advancement: {error}')

    def test_direct_recovery_records(self):
        for branch in (None, 'host/recovery-7'):
            with self.subTest(branch=branch):
                host, work = self.recovery(branch)
                self.record(work, 'Recovery decision')
                self.record(work, 'Updated recovery decision')
                self.record(work, 'Updated recovery decision')
                body = '<!-- auto/gate2/v1 -->\nUpdated recovery decision'
                self.assertEqual(len(host.comments[7]), 1)
                self.assertEqual(host.comments[7][0]['body'], body)
                self.assertEqual([write[:2] for write in host.writes],
                                 [('POST', 'issues/7/comments'),
                                  ('PATCH', 'issues/comments/1')])

    def test_direct_recovery_holds(self):
        for branch in (None, 'host/recovery-7'):
            for placement in ('issue', 'pr', 'parent'):
                for label in ('hold', 'Wait for owner'):
                    for existing in (False, True):
                        with self.subTest(branch=branch, placement=placement,
                                          label=label, existing=existing):
                            host, work = self.recovery(branch)
                            if existing:
                                host.comments[7].append(dict(
                                    id=1, user={'login': 'coordinator'},
                                    body='<!-- auto/gate2/v1 -->\nPrevious decision'))
                            previous = host.all('issues/7/comments')
                            getattr(host, placement)['labels'].append({'name': label})
                            with self.assertRaisesRegex(auto.Block, 'explicit hold or cancellation'):
                                self.record(work, 'Recovery decision')
                            self.assertEqual(host.writes, [])
                            self.assertEqual(host.comments[7], previous)


if __name__ == '__main__':
    unittest.main()
