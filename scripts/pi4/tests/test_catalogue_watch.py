"""Sortie Telegram du contrôle externe ; tests locaux, ni SSH ni livraison."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import opentv_catalogue_watch as w


class Watch(unittest.TestCase):
    def setUp(self):
        self.doc = dict(ok=True, catalogue=dict(shape_ok=True, count=21), hold=dict(held=False),
                        refresh=dict(ok=True, result='unchanged', last_success_at=999000))
        self.timer = 'ActiveState=active\nUnitFileState=enabled'
        self.service = 'Result=success\nActiveState=inactive\nExecMainStatus=0'

    def check(self):
        return w.evaluate('\n--\n'.join(('1000000', self.timer, self.service, json.dumps(self.doc))))

    def test_ok_silent_including_unchanged(self):
        self.assertEqual(self.check(), '')
        self.doc['refresh']['result'] = 'updated'
        self.assertEqual(self.check(), '')

    def test_fail_closed_even_top_level_ok(self):
        self.doc['refresh'].update(ok=False, result='private', why='private')
        self.assertEqual(self.check(), 'failure')
        self.doc['hold']['held'] = True
        self.assertEqual(self.check(), 'held')
        self.doc['catalogue'] = {}
        self.assertEqual(self.check(), 'invalid')

    def test_stale_timer_busy_service(self):
        self.doc['refresh']['last_success_at'] = 1
        self.assertEqual(self.check(), 'stale')
        self.service = self.service.replace('=0', '=75')
        self.assertEqual(self.check(), 'failure')
        self.timer = self.timer.replace('enabled', 'disabled')
        self.assertEqual(self.check(), 'timer')

    def test_in_progress_has_a_deadline_and_does_not_hide_previous_failure(self):
        for state in ('active', 'activating'):
            self.service = ('Result=success\nActiveState=' + state + '\nExecMainStatus=0\n'
                            'ExecMainStartTimestampMonotonic=1000000\nNowUSec=2000000')
            self.doc['refresh']['ok'] = True
            self.assertEqual(self.check(), '')
            self.doc['refresh']['ok'] = False
            self.assertEqual(self.check(), 'failure')
            self.doc['refresh']['ok'] = True
            self.service = self.service.replace('NowUSec=2000000', 'NowUSec=302000000')
            self.assertEqual(self.check(), 'failure')
            self.service = self.service.split('NowUSec')[0]
            self.assertEqual(self.check(), 'failure')

    def test_dedupe_and_recovery(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'notice'
            self.assertTrue(w.notice(path, 'failure', 1))
            self.assertFalse(w.notice(path, 'failure', 7200))
            self.assertTrue(w.notice(path, 'failure', 86402))
            self.assertFalse(w.notice(path, '', 86404))
            self.assertTrue(w.notice(path, 'failure', 86406))

    def test_no_raw_on_unexpected_reply(self):
        with patch.object(w.subprocess, 'run') as run:
            run.return_value.stdout = 'PRIVATE'
            self.assertEqual(w.probe('pi@example.test'), 'unreachable')
            self.assertIn('StrictHostKeyChecking=yes', run.call_args.args[0])
            self.assertIn('BatchMode=yes', run.call_args.args[0])
            run.reset_mock()
            self.assertEqual(w.probe('-bad'), 'unreachable')
            run.assert_not_called()
