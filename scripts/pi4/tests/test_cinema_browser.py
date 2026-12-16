"""Test écran synthétique du service réel. Pas de compte, de source externe ni de lecteur réel."""
import os
from datetime import datetime
from pathlib import Path
import json
import tempfile
import unittest

from opentv_pi import config, cinema_meta
from tests.test_service import make_app, Servers, find_chromium

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


def fixture(tc, remote=True):
    temp = tempfile.TemporaryDirectory()
    tc.addCleanup(temp.cleanup)
    folder = Path(temp.name)
    data, items = {}, []
    for i in range(9):
        k = i // 3
        genre = ['Thriller', 'Aventure', 'Comédie'][k]
        title = ['Lac noir', 'Sous la glace', 'En roue libre'][k]
        uid = str(300+i)
        items.append(dict(detail_path='b/fakrov/'+uid, site_id=uid, title=title if not i % 3 else 'Un autre choix '+uid,
                          year=2025, genre=genre, tmdb_match_status='matched', tmdb_id=int(uid),
                          tmdb_votes=1500-i, tmdb_rating=8.5-i/10))
        if i in (0, 3):  # même classement, sources indépendantes : deux, IMDb seule, TMDb seule, aucune
            items[-1].update(imdb_rating=8.9, imdb_votes=14000)
        if i in (3, 8):
            items[-1].pop('tmdb_rating')
            items[-1].pop('tmdb_votes')
        desc = ['Le lac est gelé depuis trois mois. Cette nuit, quelqu’un a frappé sous la glace.',
                'À cette profondeur, aucun son ne passe. Pourtant, elle entend son prénom.',
                'Elle devait livrer la voiture à son ex. Elle a pris la route des vacances.'][k]
        data[uid] = dict(at=1, data=dict(minutes=[99, 108, 93][k], genres=[genre], overview=desc,
                                        backdrop=cinema_meta.IMAGE_BASE + '/' + str(k) + '.jpg'))
    cat = folder / 'catalogue.json'
    cat.write_text(json.dumps(dict(items=items, generated_at='2026-01-02T00:00:00Z')))
    cache = folder / cinema_meta.NAME
    cache.write_text(json.dumps(dict(v=1, items=data)))
    cache.chmod(0o600)
    a = make_app(tc, OPENTV_CATALOGUE_FILE=str(cat), OPENTV_REMOTE_ENABLED='1' if remote else '0',
                 OPENTV_X_TRIAL='1', OPENTV_X_ACCOUNT='1')
    # Horloge du moteur et du navigateur identiques même pour les essais lancés après 22 h.
    a.foryou.tv.clock = a.foryou.clock = lambda: datetime(2026, 5, 4, 20, 8).timestamp()
    config.save_device(a.cfg, {'name': 'Salon'})
    a.reload_device()
    a.tick()
    if remote:  # QR local factice pour éprouver la colonne, aucune URL de séance réelle
        a._remote_view = lambda: dict(enabled=True, url='http://example.invalid/', phones=1)
    view = a.playback.view
    a.playback.view = lambda: dict(view(), available=True)  # le bouton seulement, jamais de lecture
    return a, Servers(tc, a)


class CinemaReload(unittest.TestCase):
    def test_activation_and_loss_without_restart(self):
        a, _ = fixture(self)
        cache = Path(a.cfg.catalogue_file).parent / cinema_meta.NAME
        self.assertIn('cinema', a.tv_foryou())
        cache.chmod(0o644)
        self.assertNotIn('cinema', a.tv_foryou())
        cache.chmod(0o600)
        self.assertIn('cinema', a.tv_foryou())
        cache.unlink()
        self.assertNotIn('cinema', a.tv_foryou())
        self.assertTrue(a.tv_foryou()['rows'])


@unittest.skipUnless(sync_playwright and find_chromium() and os.environ.get('OPENTV_TEST_CINEMA') == '1',
                     'Activer OPENTV_TEST_CINEMA=1 avec Playwright Python et Chromium')
class CinemaBrowser(unittest.TestCase):
    def test_screen(self):
        a, server = fixture(self, remote=os.environ.get('CINEMA_NO_REMOTE') != '1')
        origin = 'http://127.0.0.1:' + str(server.web.tv_port())
        self.assertTrue(a.tv_foryou()['cinema']['groups'])
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=find_chromium(), headless=True)
            pg = browser.new_page(viewport={'width': 1920, 'height': 1080})
            errors, external = [], []
            pg.on('pageerror', lambda e: errors.append(str(e)))

            def intercept(r):
                url = r.request.url
                if url.startswith(origin+'/'):
                    return r.continue_()
                if url.startswith(cinema_meta.IMAGE_BASE+'/'):
                    name = url.split('/')[-1]
                    self.assertIn(name, ('0.jpg', '1.jpg', '2.jpg'))
                    pics = os.environ.get('CINEMA_ART')
                    if pics:
                        return r.fulfill(path=str(Path(pics) / name), content_type='image/jpeg')
                    return r.fulfill(content_type='image/svg+xml',
                                     body='<svg xmlns="http://www.w3.org/2000/svg" width="80" height="45"/>')
                external.append(url.split(':')[0])
                return r.abort()

            pg.route('**/*', intercept)
            pg.clock.set_fixed_time('2026-05-04T20:08:00')
            pg.goto(origin+'/tv')
            pg.set_default_timeout(5000)
            key = pg.keyboard.press
            for n, title in enumerate(('Lac noir', 'Sous la glace', 'En roue libre')):
                if n:
                    key('ArrowRight')
                pg.wait_for_selector('#cinemaArt img.live')
                pg.wait_for_timeout(510)
                self.assertEqual(pg.inner_text('#htitle'), title)
                expected = (['IMDb 8,9/10', 'TMDb 8,5/10'], ['IMDb 8,9/10'], ['TMDb 7,9/10'])[n]
                ratings = pg.locator('#hero .score')
                self.assertEqual(ratings.all_inner_texts(), expected)
                self.assertTrue(ratings.evaluate_all("""els => els.every(el => {
                    const r = el.getBoundingClientRect(), h = document.querySelector('.htext').getBoundingClientRect();
                    return r.width > 0 && r.height > 0 && r.top >= h.top && r.bottom <= h.bottom &&
                           r.right <= h.right && r.left >= h.left && el.scrollWidth <= el.clientWidth + 1;
                })"""))
                key('Enter')
                self.assertEqual(pg.locator('#panel .score').all_inner_texts(), expected)
                self.assertTrue(pg.locator('#panel .score').first.is_visible())
                key('Escape')
                self.assertIn(('21 h 47', '21 h 56', '21 h 41')[n], pg.inner_text('#hmeta'))
                self.assertTrue(pg.locator('#cinemaArt img.live').get_attribute('src').endswith(str(n)+'.jpg'))
                self.assertEqual(pg.locator('.card.focused').count(), 1)
                if os.environ.get('CINEMA_SHOTS'):
                    pg.screenshot(path=str(Path(os.environ['CINEMA_SHOTS']) / ('screen%d.png' % n)))
            if os.environ.get('CINEMA_NO_REMOTE') != '1':
                self.assertTrue(pg.locator('#remotebox').is_visible())
                self.assertLess(pg.locator('.card.focused').evaluate('(c)=>c.getBoundingClientRect().right'),
                                pg.locator('#remotebox').evaluate('(c)=>c.getBoundingClientRect().left'))
            key('ArrowDown')
            self.assertEqual(pg.locator('.row.current .card').count(), 3)
            self.assertEqual(pg.inner_text('#htitle'), 'En roue libre')
            key('ArrowRight')
            self.assertEqual(pg.locator('#hero .score').all_inner_texts(), ['TMDb 7,8/10'])
            key('ArrowRight')
            self.assertEqual(pg.locator('#hero .score').count(), 0)
            key('Enter')
            self.assertEqual(pg.locator('#panel .score').count(), 0)
            key('Escape')
            key('ArrowLeft')
            chosen = pg.inner_text('#htitle')
            key('Enter')
            self.assertTrue(pg.locator('#panel').is_visible())
            self.assertIn('Regarder', pg.locator('#pbtns').inner_text())
            key('Escape')
            self.assertFalse(pg.locator('#panel').is_visible())
            self.assertEqual(pg.inner_text('#htitle'), chosen)
            key('ArrowDown')
            self.assertEqual(pg.inner_text('#htitle'), 'X')
            self.assertEqual(pg.locator('#hero .score').count(), 0)
            self.assertEqual(pg.locator('.row.current .card .t').all_inner_texts(),
                             ['X', 'X · Compte', 'X · Essai', 'Tableau de bord'])
            self.assertFalse(pg.locator('#app').get_attribute('data-cinema'))
            key('ArrowUp')
            key('ArrowUp')
            self.assertEqual(pg.inner_text('#htitle'), 'En roue libre')
            pg.emulate_media(reduced_motion='reduce')
            pg.wait_for_selector('#cinemaArt img.live')
            self.assertEqual(pg.locator('#cinemaArt img.live').evaluate('(i)=>getComputedStyle(i).transitionDuration'), '0s')
            pg.clock.set_fixed_time('2026-05-04T21:59:00')
            pg.evaluate('window.OpenTVCinema.time(new Date())')
            self.assertIn('23 h 32', pg.inner_text('#hmeta'))
            self.assertEqual(pg.locator('#hero .score').all_inner_texts(), ['TMDb 7,9/10'])
            self.assertTrue(pg.evaluate('!!window.OpenTVCinema.expired()'))
            self.assertFalse(pg.evaluate('window.OpenTVCinema.art({backdrop:"https://example.invalid/t.jpg"})'))
            self.assertFalse(errors)
            self.assertFalse(external)
            browser.close()
