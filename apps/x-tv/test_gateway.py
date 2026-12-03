import unittest
from unittest.mock import Mock
from gateway import AccountGateway


class AccountTests(unittest.TestCase):
    def setUp(self):
        self.p = Mock()
        self.p.feed.return_value = [dict(id='10', liked=False, bookmarked=None, quote={'id':'11'})]
        self.gateway = AccountGateway(self.p)
        self.gateway.feed()

    def action(self, post='10', kind='like', desired=True):
        return self.gateway.action(dict(postId=post, kind=kind, desired=desired))['status']

    def test_no_session_no_fake_feed(self):
        with self.assertRaises(PermissionError):
            AccountGateway().feed()

    def test_wrong_target_or_unknown_state_no_write(self):
        for args in [('11',), ('10','bookmark'), ('10','like',False), ('10','like',1)]:
            self.assertEqual(self.action(*args), 'denied')
        self.p.set_action.assert_not_called()

    def test_timeout_never_replays(self):
        self.p.set_action.side_effect = TimeoutError
        self.assertEqual(self.action(), 'unknown')
        self.assertEqual(self.action(), 'denied')
        self.p.set_action.assert_called_once_with('10','like',True)

    def test_ack_not_confirmation(self):
        self.p.set_action.return_value = dict(status='accepted')
        self.assertEqual(self.action(), 'accepted')
        self.assertEqual(self.action(), 'denied')

    def test_confirmed_requires_matching_boolean(self):
        self.p.set_action.return_value = dict(status='confirmed',value=False)
        self.assertEqual(self.action(), 'unknown')

    def test_removed_target_inaccessible_after_reload(self):
        self.p.feed.return_value = []
        self.gateway.feed()
        self.assertEqual(self.action(), 'denied')
        self.p.set_action.assert_not_called()
