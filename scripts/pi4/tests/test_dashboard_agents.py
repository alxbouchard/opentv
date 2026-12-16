"""Assistant → pont → MCP → socket réel → projection TV. Données synthétiques uniquement."""
import os
import unittest
from pathlib import Path
from unittest.mock import patch

from opentv_pi import agents, dashboard, musebridge
from tests.test_canvas_tools import CONTROL, Port, audit, configured, names


class LiveBoard(unittest.TestCase):
    def setUp(self):
        self.app = configured(self)
        self.reg = self.app.registry
        self.reg.set_policy({'muse': CONTROL, 'hermit': ['display', 'read']})
        self.port = Port(self, self.app)
        self.tok = self.reg.issue('muse-device', CONTROL)
        path = os.path.join(self.port.dir, 'client.json')
        agents.write_client_config(path, 'muse-device', self.tok, self.port.sock)
        self.bridge = musebridge.AgentPortMCP(path)
        self.args = dict(action='replace', task1='Préparer les décors', when1='Demain matin')

    def send(self, **args):
        self.port.clock.t += 5
        return musebridge.dispatch(self.bridge, 'opentv.dashboard_update', args)

    def board(self):
        return self.app.tv_state()['dashboard']

    def test_five_atomic_private_and_bounded(self):
        args = dict(self.args, action='initialize')
        for i in range(2, 6):
            args['task'+str(i)] = 'Décors '+str(i)
            args['when'+str(i)] = 'Après la répétition'
        res = self.send(**args)
        self.assertTrue(res['ok'], res)
        self.assertEqual(res['payload']['count'], 5)
        self.assertNotIn('Décors', str(res)+str(audit(self.app)))
        saved = self.board()['upcoming']
        self.assertEqual(saved, [dict(when=args[f'when{i}'], text=args[f'task{i}']) for i in range(1, 6)])
        path = Path(self.app.cfg.state_dir, dashboard.TASKS)
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertFalse(self.send(action='initialize', task1='Remplacement')['ok'])
        for bad in [dict(action='replace'), dict(action='clear', task1='X'), dict(self.args, when2='Y'),
                    dict(self.args, task3='Z'), dict(self.args, task6='Y'), dict(self.args, task1='example.org'),
                    dict(self.args, private=True), dict(self.args, task1=' '), dict(self.args, when1='x'*57),
                    dict(self.args, ttl_hours=True), dict(self.args, ttl_hours=169), dict(self.args, task1='x'*81)]:
            self.assertFalse(self.send(**bad)['ok'])
            self.assertEqual(self.board()['upcoming'], saved)
        self.assertTrue(self.send(**self.args)['ok'])
        self.assertEqual(len(self.board()['upcoming']), 1)
        self.assertTrue(self.send(action='clear')['ok'])
        self.assertFalse(self.board().get('upcoming'))
        self.assertNotIn('décors', path.read_text())

    def test_revocation_expiry_and_unsafe_files(self):
        with patch.object(dashboard.time, 'time', return_value=1800000000):
            self.assertTrue(self.send(**self.args, ttl_hours=1)['ok'])
            self.assertTrue(self.board()['upcoming'])
        with patch.object(dashboard.time, 'time', return_value=1800003600):
            self.assertFalse(self.board().get('upcoming'))
        self.assertTrue(self.send(**self.args)['ok'])
        self.reg.set_policy({'muse': ['read']})
        self.assertFalse(self.board().get('upcoming'))
        self.assertFalse(self.send(**self.args)['ok'])
        path = Path(self.app.cfg.state_dir, dashboard.TASKS)
        other = path.with_suffix('.bak')
        path.rename(other)
        path.symlink_to(other)
        self.reg.set_policy({'muse': CONTROL})
        self.assertFalse(self.board().get('upcoming'))
        self.assertFalse(self.send(**self.args)['ok'])
        self.assertTrue(path.is_symlink())
        path.unlink()
        other.rename(path)
        self.reg.revoke('muse-device')
        self.assertFalse(self.board().get('upcoming'))

    def test_own_pose_only_and_no_generic_writer(self):
        pub = names(self.port.session('muse-device', self.tok))
        self.assertIn('dashboard_update', pub)
        self.assertIn('dashboard_state', pub)
        for ident, scopes in [('muse', CONTROL), ('hermit', ['display', 'read'])]:
            token = self.reg.issue(ident, scopes)
            listed = names(self.port.session(ident, token))
            self.assertNotIn('dashboard_update', listed)
            self.assertEqual('dashboard_state' in listed, ident == 'hermit')
            self.assertEqual(self.port.raw(ident, token, 'dashboard_update', self.args)['error'], 'forbidden_scope')
        self.assertFalse(self.port.raw('hermit', token, 'dashboard_state', dict(state='idle', speaker='muse'))['ok'])
        with patch.object(self.app, 'mono', return_value=1):
            self.assertTrue(self.port.raw('hermit', token, 'dashboard_state', dict(state='making', seconds=5))['ok'])
            self.assertTrue(musebridge.dispatch(self.bridge, 'opentv.dashboard_state', dict(state='working'))['ok'])
            self.assertEqual(self.board()['agents'], dict(hermit='making', muse='working'))
            self.assertTrue(self.send(**self.args)['ok'])
            self.assertEqual(self.port.raw('muse-device', self.tok, 'dashboard_update', self.args)['error'], 'rate_limited')
        with patch.object(self.app, 'mono', return_value=6):
            self.assertEqual(self.board()['agents'], dict(muse='working'))
            self.assertEqual(len(self.board()['upcoming']), 1)
            self.reg.revoke('muse-device')
            self.assertFalse(self.board().get('agents'))
