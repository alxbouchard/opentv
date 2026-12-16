"""Projection publique uniquement, service local réel, aucune donnée du propriétaire."""
import io
import json
import os
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from opentv_pi import cli, dashboard, promotion
from tests.test_cinema_browser import fixture


class Dashboard(unittest.TestCase):
    def setUp(self):
        self.a, self.server = fixture(self, remote=False)
        self.root = Path(self.a.cfg.state_dir)
        self.now = int(time.time())
        self.input = dict(v=1, audience='tv', at=self.now, now='Atelier',
                          upcoming=[dict(when='18 h', text='Lecture')],
                          agents=dict(muse=dict(state='making', until=self.now + 30)))

    def publish(self, **override):
        dashboard.publish(self.root, json.dumps(dict(self.input, **override)).encode(), self.now)

    def test_required_assets(self):
        for item in ('ui/dashboard.css', 'ui/dashboard.js', 'opentv_pi/dashboard.py'):
            self.assertIn(item, promotion.PLAYER_FILES)

    def test_cli_explicit_publish_never_echoes_the_data(self):
        def run(user, raw):
            with patch('pwd.getpwuid') as identity, patch('sys.stdin') as stream, \
                    patch('sys.stdout', new_callable=io.StringIO) as reply, \
                    patch.object(cli.config.Config, 'load', return_value=self.a.cfg):
                identity.return_value.pw_name = user
                stream.buffer = io.BytesIO(raw)
                code = cli.main(['dashboard-publish'])
                self.assertNotIn('Atelier', reply.getvalue())
                self.assertEqual(json.loads(reply.getvalue())['ok'], code == 0)
                return code
        raw = json.dumps(self.input).encode()
        self.assertEqual(run('other', raw), 2)
        with patch('os.geteuid', return_value=0):
            self.assertEqual(run('opentv', raw), 2)
        with patch('os.geteuid', return_value=os.getuid() or 501):
            self.assertEqual(run('opentv', raw), 0)
            for bad in (b'', b'{}', raw+b' '*dashboard.CAP):
                self.assertEqual(run('opentv', bad), 2)
        self.assertEqual(dashboard.view(self.root)['now'], 'Atelier')

    def test_display_length_and_out_of_order(self):
        rows = [dict(when='Mercredi 16 décembre à 18 heures', text='Une longue activité pour le salon prévue au calendrier de la semaine')]
        self.publish(upcoming=rows)
        with self.assertRaises(ValueError):
            self.publish(at=self.now-2, now='Ancien')
        self.assertEqual(dashboard.view(self.root)['upcoming'], rows)

    def test_snapshot_public_ttls(self):
        self.publish()
        path = self.root / dashboard.FILE
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        data = self.a.tv_state()['dashboard']
        self.assertEqual(data['agents'], {'muse': 'making'})
        self.assertEqual(data['upcoming'], self.input['upcoming'])
        self.assertNotIn('at', data)
        self.assertEqual(dashboard.view(self.root, self.now+30)['agents'], {})
        self.assertEqual(dashboard.view(self.root, self.now+1800), {})
        self.a.setup_mode = True
        self.assertIsNone(self.a.tv_state()['dashboard'])

    def test_refuse_private_ambiguous_future_and_stale_without_overwrite(self):
        self.publish()
        for fields in [dict(last_message='privé'), dict(audience='dm'), dict(v=True), dict(at=self.now-1800),
                       dict(at=self.now+1), dict(now='exemple.com'), dict(now='x\ny'), dict(upcoming=[{}]),
                       dict(agents={'hermit': {'state': 'working', 'until': self.now+901}}),
                       dict(agents={'muse': {'state': 'unknown', 'until': self.now+1}})]:
            with self.assertRaises(ValueError):
                self.publish(**fields)
        with self.assertRaises(ValueError):
            dashboard.publish(self.root, b'{"audience":"private",'+json.dumps(self.input).encode()[1:], self.now)
        self.assertEqual(dashboard.view(self.root, self.now)['now'], 'Atelier')

    def test_unreadable_and_special_files_stay_empty(self):
        self.publish()
        path = self.root / dashboard.FILE
        path.chmod(0o644)
        self.assertEqual(dashboard.view(self.root), {})
        path.rename(self.root / 'other')
        path.symlink_to(self.root / 'other')
        self.assertEqual(dashboard.view(self.root), {})
        path.unlink()
        os.mkfifo(path)
        self.assertEqual(dashboard.view(self.root), {})
        path.unlink()
        path.write_bytes(b'x' * 9000)
        path.chmod(0o600)
        self.assertEqual(dashboard.view(self.root), {})

    def test_art_is_closed_and_tv_only(self):
        prefix = '/api/tv/dashboard/'
        path = self.root / 'muse-idle.webp'
        path.write_bytes(b'RIFF\x08\x00\x00\x00WEBPVP8 ')
        path.chmod(0o640)
        def status(name):
            return self.server.req('GET', prefix+name, headers=self.server.tv_headers())[0]
        with patch.object(dashboard, 'ART', self.root), patch.object(dashboard, 'ART_UID', os.getuid()):
            self.assertEqual(self.server.req('GET', prefix+path.name)[0], 403)
            self.assertEqual(status(path.name), 200)
            for name in ('../'+path.name, 'hermit-portrait.webp', 'muse.jpg', 'muse-busy.webp', dashboard.FILE):
                self.assertEqual(status(name), 404)
            path.chmod(0o666)
            self.assertEqual(status(path.name), 404)
            path.rename(self.root / 'other')
            path.symlink_to(self.root / 'other')
            self.assertEqual(status(path.name), 404)
