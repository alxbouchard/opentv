"""« X · Essai » (OPENTV_X_TRIAL, xtrial) : tuile distincte + route statique /x-trial/ fermée, démo seulement."""
import os
import re
import shutil
import tempfile
import unittest

from tests._common import PI4
from tests.test_service import make_app, Servers
from opentv_pi import config, xtrial

REPO = os.path.dirname(os.path.dirname(PI4))
WEB = os.path.join(REPO, "apps", "x-tv", "web")


def staged_share(tc):
    """share_dir comme après install.sh : ui/ + ui/x-trial/ (hôte trial + modules du nouveau client)."""
    d = tempfile.mkdtemp(prefix="otvxt", dir="/tmp")
    tc.addCleanup(shutil.rmtree, d, True)
    share = os.path.join(d, "ui")
    shutil.copytree(os.path.join(PI4, "ui"), share)
    for u in ("app.mjs", "data.mjs", "media.mjs", "model.mjs", "nav.mjs", "styles.css"):
        shutil.copy(os.path.join(WEB, u), os.path.join(share, "x-trial", u))
    return share


class TestXTrial(unittest.TestCase):
    def app(self, **env):
        share = staged_share(self)
        return make_app(self, OPENTV_SHARE_DIR=share, **env)

    def test_default_off_no_tile_route_404(self):
        self.assertEqual(config.DEFAULTS["OPENTV_X_TRIAL"], "0")
        a = self.app()
        self.assertEqual(a.tv_state()["apps"], [{"id": "x", "title": "X"}])   # tuile X réelle inchangée
        s = Servers(self, a)
        for p in ("/x-trial/", "/x-trial/trial.mjs", "/x-trial"):
            self.assertEqual(s.req("GET", p)[0], 404, p)

    def test_needs_x_tv(self):
        a = self.app(OPENTV_X_TV="0", OPENTV_X_TRIAL="1")
        self.assertEqual(a.tv_state()["apps"], [])
        self.assertEqual(Servers(self, a).req("GET", "/x-trial/")[0], 404)

    def test_on_tile_after_x_and_closed_route(self):
        a = self.app(OPENTV_X_TRIAL="1")
        self.assertEqual(a.tv_state()["apps"], [{"id": "x", "title": "X"}, {"id": "xtrial", "title": "X · Essai"}])
        s = Servers(self, a)
        st, h, body = s.req("GET", "/x-trial/")
        self.assertEqual(st, 200)
        self.assertIn('src="trial.mjs"', body)
        self.assertEqual(h["content-security-policy"], xtrial.CSP)
        self.assertIn("connect-src 'none'", h["content-security-policy"])
        self.assertIn("media-src 'self'", h["content-security-policy"])
        for name in ("trial.mjs", "app.mjs", "data.mjs", "media.mjs", "model.mjs", "nav.mjs"):
            st, h, _ = s.req("GET", "/x-trial/" + name)
            self.assertEqual((st, h["content-type"]), (200, "text/javascript; charset=utf-8"), name)
        self.assertEqual(s.req("GET", "/x-trial")[0], 308)
        # jamais le point d'entrée « compte » ni un chemin hors liste, ni une traversée
        for p in ("/x-trial/main.mjs", "/x-trial/../tv.js", "/x-trial/%2e%2e/tv.html", "/x-trial/x-trial/index.html",
                  "/x-trial/test/e2e.mjs", "/x-trial/demo-media/autre.webm", "/x-trial/api/x/feed"):
            self.assertEqual(s.req("GET", p)[0], 404, p)
        # mêmes portes que /tv : Host vérifié, kiosque seulement
        self.assertEqual(s.req("GET", "/x-trial/", headers={"Host": "evil.example"})[0], 421)
        a.tv_client_uids = frozenset({4242})
        a.peer_uid_fn = lambda ip, port, sport: 1
        self.assertEqual(s.req("GET", "/x-trial/")[0], 403)
        # /tv garde sa CSP (l'attribut de requête ne fuit pas)
        st, h, _ = Servers(self, self.app(OPENTV_X_TRIAL="1")).req("GET", "/tv")
        self.assertEqual(h["content-security-policy"].count("connect-src 'self'"), 1)

    def test_trial_entry_demo_only_and_exits_to_tv(self):
        with open(os.path.join(PI4, "ui", "x-trial", "trial.mjs"), encoding="utf-8") as f:
            src = "\n".join(l for l in f.read().splitlines() if not l.lstrip().startswith("//"))
        self.assertIn("createDemoData()", src)
        self.assertIn("mode: 'demo'", src)
        self.assertNotIn("createGatewayData", src)
        self.assertNotRegex(src, r"\bfetch\(|XMLHttpRequest|/api/")
        self.assertIn("location.replace(HOME)", src)
        self.assertIn("const HOME = '/tv';", src)

    def test_installer_lists_match_route(self):
        with open(os.path.join(PI4, "install.sh"), encoding="utf-8") as f:
            sh = f.read()
        host = re.search(r'for u in ([^;]+); do add "\$HERE/ui/x-trial/', sh).group(1).split()
        mods = re.search(r'for u in ([^;]+); do\n  add "\$REPO/apps/x-tv/web/\$u"', sh).group(1).split()
        clips = re.search(r'for u in ([^;]+); do   # clips', sh).group(1).split()
        routed = {v[0] for v in xtrial.FILES.values()}
        self.assertEqual(set(host) | set(mods) | {"demo-media/" + c for c in clips}, routed)
        with open(os.path.join(PI4, "uninstall.sh"), encoding="utf-8") as f:
            self.assertIn("/opt/opentv/share/ui/x-trial/demo-media /opt/opentv/share/ui/x-trial /opt/opentv/share/ui ",
                          f.read())


if __name__ == "__main__":
    unittest.main()
