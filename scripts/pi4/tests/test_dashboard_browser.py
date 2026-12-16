"""Parcours /tv réel sur données synthétiques, horloge contrôlée. Pas de navigation réseau."""
import os
import unittest
from pathlib import Path
from unittest.mock import patch

from opentv_pi import dashboard
from tests.test_cinema_browser import fixture, sync_playwright, find_chromium


@unittest.skipUnless(sync_playwright and find_chromium() and os.getenv('OPENTV_TEST_CINEMA') == '1',
                     'Activer OPENTV_TEST_CINEMA=1 avec Playwright et Chromium')
class BoardScreen(unittest.TestCase):
    def test_board(self):
        app, server = fixture(self)
        app.cfg.x_trial = app.cfg.x_account = False
        original, override = app.tv_state, {}
        app.tv_state = lambda: dict(original(), **override)
        out = os.getenv('OPENTV_DASHBOARD_SHOTS')
        if os.getenv('OPENTV_DASHBOARD_ART'):
            for name, val in [('ART', Path(os.environ['OPENTV_DASHBOARD_ART'])), ('ART_UID', os.getuid())]:
                mock = patch.object(dashboard, name, val)
                mock.start()
                self.addCleanup(mock.stop)
        origin = 'http://127.0.0.1:' + str(server.web.tv_port())
        events, errors, forbidden = [], [], []
        app.remote_events = lambda n: dict(seq=len(events), events=events[max(n, 0):], idle=True)
        with sync_playwright() as pw:
            b = pw.chromium.launch(executable_path=find_chromium(), headless=True)
            pg = b.new_page(viewport={'width': 1920, 'height': 1080})
            pg.set_default_timeout(5000)
            pg.on('pageerror', lambda e: errors.append(str(e)))

            def intercept(r):
                url = r.request.url
                if url.startswith(origin+'/') and not url.startswith((origin+'/api/tv/x/', origin+'/api/tv/play')):
                    return r.continue_()
                if not url.startswith('https://image.tmdb.org/'):
                    forbidden.append(r.request.resource_type)
                return r.abort()

            pg.route('**/*', intercept)
            pg.clock.install(time='2026-12-16T12:00:00')
            pg.goto(origin+'/tv')
            pg.wait_for_selector('.card.focused')
            key = pg.keyboard.press
            mode = lambda: pg.get_attribute('#app', 'data-dashboard')

            def step(ms):
                with pg.expect_response(lambda r: r.url == origin+'/api/tv/state') as response:
                    pg.clock.fast_forward(ms)
                self.assertTrue(response.value.ok)
                response.value.body()
                pg.wait_for_timeout(110)

            def shot(name):
                if out:
                    pg.wait_for_timeout(430)
                    pg.screenshot(path=str(Path(out) / (name+'.png')))

            key('ArrowDown')
            key('ArrowDown')
            self.assertEqual(pg.inner_text('#htitle'), 'X')
            key('ArrowRight')
            self.assertEqual(pg.inner_text('#htitle'), 'Tableau de bord')
            shot('accueil')
            key('Enter')
            self.assertEqual(mode(), 'manual')
            self.assertFalse(pg.is_visible('#remotebox'))
            self.assertTrue(pg.is_visible('#dashboard'))
            self.assertTrue(pg.is_visible('#dbWeek'))
            self.assertIn('Mercredi', pg.inner_text('#dbDate'))
            if os.getenv('OPENTV_DASHBOARD_ART'):
                pg.wait_for_function("Array.from(document.querySelectorAll('#dbPeople img')).filter(i=>i.naturalWidth).length===2")
            shot('tableau')
            tasks = [dict(when=f'Jour {i} · À partir de 15 h, avant la répétition',
                          text=f'{i} · Préparer les décors et vérifier le matériel pour le prochain atelier')
                     for i in range(1, 6)]

            def check_rows():
                self.assertEqual(pg.locator('.db-event span').all_text_contents(), [r['text'] for r in tasks])
                self.assertEqual(pg.locator('.db-event time').all_text_contents(), [r['when'] for r in tasks])
                self.assertTrue(pg.evaluate("""() => Array.from(document.querySelectorAll('.db-event *')).every(el => {
                    const b = el.getBoundingClientRect();
                    return b.top > 100 && b.bottom < 965 && b.left > 850 && b.right < 1840 &&
                        el.scrollHeight <= el.clientHeight+1 && el.scrollWidth <= el.clientWidth+1;
                })"""))

            override['dashboard'] = dict(tasks=True, upcoming=tasks)
            step(3100)
            self.assertEqual(pg.inner_text('#dbNow'), 'Mes tâches')
            check_rows()
            shot('taches')
            app.show_message('muse', 'La préparation de la prochaine répétition est terminée.', 10)
            step(3100)
            check_rows()
            app.mono.t += 11
            app.show_message('hermit', 'Un message pour le salon.', 60)
            override['dashboard'] = dict(agents=dict(hermit='working'), upcoming=[dict(when='18 h', text='Atelier')])
            step(3000)
            self.assertIn('Atelier', pg.inner_text('#dashboard'))
            key('Enter')
            self.assertTrue(pg.is_visible('#dbTalk'))
            self.assertIn('Un message pour le salon.', pg.inner_text('#dbTalk'))
            shot('message')
            key('Escape')
            self.assertEqual(mode(), 'manual')
            self.assertFalse(pg.is_visible('#dbTalk'))
            key('Enter')
            app.mono.t += 61
            override.clear()
            step(3100)
            self.assertNotIn('Un message', pg.text_content('#dashboard'))
            key('Escape')
            self.assertIsNone(mode())
            self.assertEqual(pg.inner_text('#htitle'), 'Tableau de bord')
            key('ArrowLeft')
            step(170000)
            self.assertIsNone(mode())
            key('ArrowLeft')
            step(175000)
            self.assertIsNone(mode())
            step(6000)
            self.assertEqual(mode(), 'auto')
            self.assertFalse(pg.is_visible('#home'))
            self.assertFalse(pg.is_visible('#remotebox'))
            shot('veille')
            override['dashboard'] = dict(tasks=True, upcoming=tasks)
            step(3100)
            check_rows()
            shot('veille-taches')
            override.clear()
            pg.keyboard.down('Enter')
            pg.keyboard.down('Enter')
            pg.keyboard.up('Enter')
            key('Enter')  # certains adaptateurs CEC répètent par une deuxième paire complète
            self.assertIsNone(mode())
            self.assertEqual(pg.inner_text('#htitle'), 'X')
            self.assertTrue(pg.is_visible('#remotebox'))
            step(181000)
            self.assertEqual(mode(), 'auto')
            events.append(dict(a='ok'))
            step(4100)
            self.assertIsNone(mode())
            self.assertEqual(pg.inner_text('#htitle'), 'X')
            key('ArrowUp')
            film = pg.inner_text('#htitle')
            step(181000)
            self.assertEqual(mode(), 'auto')
            events.extend([dict(a='ok'), dict(a='ok')])
            step(3700)
            self.assertIsNone(mode())
            self.assertFalse(pg.is_visible('#panel'))
            self.assertEqual(pg.inner_text('#htitle'), film)
            key('Enter')
            step(181000)
            self.assertIsNone(mode())
            self.assertTrue(pg.is_visible('#panel'))
            key('Escape')
            step(181000)
            self.assertEqual(mode(), 'auto')
            pg.evaluate("window.dispatchEvent(new Event('blur'))")
            self.assertIsNone(mode())
            pg.evaluate('window.dispatchEvent(new Event("focus"))')
            step(175000)
            self.assertIsNone(mode())
            pg.emulate_media(reduced_motion='reduce')
            step(6500)
            self.assertEqual(mode(), 'auto')
            self.assertEqual(pg.locator('#dbPeople [data-pose="portrait"]').count(), 2)
            pg.evaluate('''() => { Object.defineProperty(document, 'hidden', {value:true, configurable:true});
                            document.dispatchEvent(new Event('visibilitychange')); }''')
            step(181000)
            self.assertIsNone(mode())
            pg.evaluate('''() => { delete document.hidden; document.dispatchEvent(new Event('visibilitychange')); }''')
            step(175000)
            self.assertIsNone(mode())
            step(6500)
            self.assertEqual(mode(), 'auto')
            for blocked in [dict(playback=dict(state=s, seq=-1)) for s in ('playing', 'loading', 'closing', 'unavailable')] + [
                    dict(playback=None), dict(assistants=dict(manage=dict(active=True))), dict(power=dict(state='requested')),
                    dict(muse=dict(active=True))]:
                override.update(blocked)
                step(3000)
                self.assertIsNone(mode(), blocked)
                step(181000)
                self.assertIsNone(mode(), blocked)
                override.clear()
                step(10000)
                step(181000)
                self.assertEqual(mode(), 'auto', blocked)
            self.assertFalse(errors, errors)
            self.assertFalse(forbidden, forbidden)
            self.assertEqual(pg.url, origin+'/tv')
            b.close()
