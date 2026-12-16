"""Tuile « X · Compte » (OPENTV_X_ACCOUNT, xaccount ; 0.7.37 : à CÔTÉ de la tuile X, qui garde x.com) : client X
autonome sur une route locale distincte ; transport /api/x/* à adaptation injectable ; aucune démo implicite.

Hors compte : l'adaptateur est une fixture Python (FixtureAdapter) qui compte chaque appel ; aucun réseau, aucun X."""
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import unittest

from tests._common import PI4
from tests.test_service import make_app, Servers
from tests.test_x_escape import FakeDevices, NodeDriver, UID, ev, tmp, wait
from opentv_pi import config, xaccount, xescape

REPO = os.path.dirname(os.path.dirname(PI4))
WEB = os.path.join(REPO, "apps", "x-tv", "web")
HOST_FILES = ("index.html", "account.mjs", "account.css", "remote.mjs")
WEB_FILES = ("app.mjs", "data.mjs", "media.mjs", "model.mjs", "nav.mjs", "styles.css")


def staged_share(tc):
    """share_dir comme après install.sh : ui/ + ui/x-account/ (hôte compte + modules du client X tels quels)."""
    d = tempfile.mkdtemp(prefix="otvxa", dir="/tmp")
    tc.addCleanup(shutil.rmtree, d, True)
    share = os.path.join(d, "ui")
    shutil.copytree(os.path.join(PI4, "ui"), share)
    for u in WEB_FILES:
        shutil.copy(os.path.join(WEB, u), os.path.join(share, "x-account", u))
    return share


def posts(video_base=None):
    out = [{"id": "t-1", "author": {"name": "Texte (fictif)", "handle": "t1"}, "text": "Premier post texte.",
            "liked": False, "bookmarked": False},
           {"id": "m-a", "author": "Clip A (fictif)", "text": "Vidéo A 440 Hz.", "liked": False, "bookmarked": False},
           {"id": "m-b", "author": "Clip B (fictif)", "text": "Vidéo B 660 Hz.", "liked": False, "bookmarked": None},
           {"id": "t-2", "author": "Cite (fictif)", "text": "Post qui cite.", "liked": None, "bookmarked": True,
            "quote": {"id": "q-9", "author": "Source citée", "text": "Cité, lecture seule."}}]
    if video_base:
        out[1]["videoUrl"] = video_base + "/fixture-media/a440.webm"
        out[2]["videoUrl"] = video_base + "/fixture-media/b660.webm"
    return out


class FixtureAdapter:
    """Adaptation de compte FICTIVE (contrat xaccount) : compte chaque appel, n'écrit nulle part."""

    def __init__(self, feed_posts=None, caps=None, status="connected", reply=None, delay=0.0):
        self.feed_posts = feed_posts if feed_posts is not None else posts()
        self.caps = dict(caps or {"like": True, "bookmark": True})
        self.now_caps = dict(self.caps)
        self.state, self.reply, self.delay = status, reply, delay
        self.calls, self.feeds, self.lock = [], 0, threading.Lock()
        self.feed_error = None

    def status(self):
        return self.state

    def view(self):   # compte relié, budget ouvert (fixture) : la page monte le fil
        return {"account": {"state": self.state}, "feed": "following",
                "api": {"enabled": True, "reason": "ok", "limit": 100, "used": 0, "remaining": 100}}

    def capabilities(self):
        return dict(self.now_caps)

    def feed(self):
        if self.feed_error:
            raise self.feed_error
        self.feeds += 1
        return {"posts": [dict(p) for p in self.feed_posts], "capabilities": dict(self.caps)}

    def set_action(self, post_id, kind, desired):
        time.sleep(self.delay)
        with self.lock:
            self.calls.append((post_id, kind, desired))
        return self.reply if self.reply is not None else {"status": "confirmed", "value": desired}


class Base(unittest.TestCase):
    def app(self, **env):
        return make_app(self, OPENTV_SHARE_DIR=staged_share(self), **env)

    def h(self, a, **extra):
        h = {"X-OpenTV-TV": a.tv_key}
        h.update(extra)
        return h

    def post_action(self, s, a, body, **extra):
        port = s.web.tv_port()
        h = self.h(a, **{"Content-Type": "application/json", "Origin": "http://127.0.0.1:%d" % port})
        h.update(extra)
        st, _, b = s.req("POST", xaccount.ACTION_PATH, body=body if isinstance(body, str) else json.dumps(body),
                         headers=h)
        return st, (json.loads(b) if b.startswith("{") else b)

    def get(self, s, a, path, **extra):
        st, h, b = s.req("GET", path, headers=self.h(a, **extra))
        return st, h, (json.loads(b) if b.startswith("{") else b)


class TestFlagAndRollback(Base):
    def test_default_off_tile_is_xcom_routes_404(self):
        self.assertEqual(config.DEFAULTS["OPENTV_X_ACCOUNT"], "0")
        a = self.app()
        self.assertFalse(a.cfg.x_account)
        self.assertIsNone(a.x_account_adapter)
        self.assertEqual(a.tv_state()["apps"], [{"id": "x", "title": "X"}])   # tuile X réelle : x.com, inchangée
        s = Servers(self, a)
        for p in ("/x-account/", "/x-account/account.mjs", "/x-account", xaccount.STATUS_PATH, xaccount.FEED_PATH):
            self.assertEqual(s.req("GET", p, headers=self.h(a))[0], 404, p)
        self.assertEqual(self.post_action(s, a, {"postId": "t-1", "kind": "like", "desired": True})[0], 404)

    def test_needs_x_tv(self):
        a = self.app(OPENTV_X_TV="0", OPENTV_X_ACCOUNT="1")
        self.assertEqual(a.tv_state()["apps"], [])
        self.assertEqual(Servers(self, a).req("GET", "/x-account/")[0], 404)

    def test_on_adds_separate_account_tile_x_keeps_xcom_trial_stays_distinct(self):
        """0.7.37 : « X » vise TOUJOURS x.com ; le mode compte AJOUTE « X · Compte » juste à côté, jamais à sa place."""
        a = self.app(OPENTV_X_ACCOUNT="1")
        self.assertEqual(a.tv_state()["apps"], [{"id": "x", "title": "X"}, {"id": "xaccount", "title": "X · Compte"}])
        b = self.app(OPENTV_X_ACCOUNT="1", OPENTV_X_TRIAL="1")
        self.assertEqual(b.tv_state()["apps"], [{"id": "x", "title": "X"}, {"id": "xaccount", "title": "X · Compte"},
                                                {"id": "xtrial", "title": "X · Essai"}])
        c = self.app(OPENTV_X_TRIAL="1")                                     # compte OFF : rien d'autre ne bouge
        self.assertEqual(c.tv_state()["apps"], [{"id": "x", "title": "X"}, {"id": "xtrial", "title": "X · Essai"}])

    def test_rollback_flag_back_to_zero_restores_xcom_tile(self):
        on = self.app(OPENTV_X_ACCOUNT="1")
        off = make_app(self, OPENTV_SHARE_DIR=on.cfg.share_dir, OPENTV_STATE_DIR=on.cfg.state_dir,
                       OPENTV_RUN_DIR=on.cfg.run_dir, OPENTV_X_ACCOUNT="0")
        self.assertEqual(off.tv_state()["apps"], [{"id": "x", "title": "X"}])
        self.assertEqual(Servers(self, off).req("GET", "/x-account/")[0], 404)

    def test_tv_js_tiles(self):
        with open(os.path.join(PI4, "ui", "tv.js"), encoding="utf-8") as f:
            js = f.read()
        self.assertIn('x: { id: "app:x", app: "x", kind: "app", title: "X", url: "https://x.com/home" }', js)
        self.assertIn('xaccount: { id: "app:xaccount", app: "xaccount", kind: "app", title: "X · Compte", mark: "X",\n'
                      '                           tag: "Compte", url: "/x-account/" }', js)
        self.assertIn('url: "/x-trial/" }', js)
        # une seule tuile vers x.com, et c'est « x » : le client compte ne pointe jamais x.com
        self.assertEqual(re.findall(r'url: "https://[^"]*"', js), ['url: "https://x.com/home"'])
        # trois présentations distinctes au focus (titre rendu par it.title, texte propre à chaque tuile)
        for marker in ('it.app === "xtrial"', 'it.app === "xaccount"', '"Ton fil X en grand, à la télécommande"',
                       '"Ton compte X relié dans le client OpenTV, à part de x.com"'):
            self.assertEqual(js.count(marker), 1, marker)

    def test_no_cookie_no_storage_no_xcom_no_demo(self):
        """Profil du kiosque jamais touché : aucun Set-Cookie, aucun stockage, aucune navigation vers x.com, aucune démo."""
        a = self.app(OPENTV_X_ACCOUNT="1")
        a.x_account_adapter = FixtureAdapter()
        s = Servers(self, a)
        for p in ["/x-account/" + n for n in ("",) + HOST_FILES + WEB_FILES + ("qrcode.js",)] + \
                [xaccount.STATUS_PATH, xaccount.FEED_PATH, xaccount.ACCOUNT_PATH]:
            st, h, _ = s.req("GET", p, headers=self.h(a))
            self.assertEqual(st, 200, p)
            self.assertNotIn("set-cookie", h, p)
        sources = {}
        for n in ("account.mjs", "remote.mjs"):
            with open(os.path.join(PI4, "ui", "x-account", n), encoding="utf-8") as f:
                sources[n] = f.read()
        for n in ("app.mjs", "data.mjs", "media.mjs", "model.mjs", "nav.mjs"):
            with open(os.path.join(WEB, n), encoding="utf-8") as f:
                sources[n] = f.read()
        for n, src in sources.items():
            code = "\n".join(l for l in src.splitlines() if not l.lstrip().startswith("//"))
            self.assertNotRegex(code, r"localStorage|sessionStorage|indexedDB|document\.cookie|caches\.|serviceWorker",
                                n)
        acc = "\n".join(l for l in sources["account.mjs"].splitlines() if not l.lstrip().startswith("//"))
        self.assertNotIn("createDemoData", acc)
        self.assertNotIn("mode: 'demo'", acc)
        self.assertIn("mode: 'compte'", acc)
        # Deux destinations de QR uniquement : consentement et intention de J’aime sur le téléphone. Jamais
        intent = "const qr = drawQR('https://x.com/intent/like?tweet_id=' + id, 510);"
        self.assertEqual(acc.count(intent), 1)
        self.assertIn(r"if (typeof id !== 'string' || !/^[1-9][0-9]{0,19}$/.test(id)) return null;", acc)
        acc = acc.replace(intent, '')
        # une navigation (seul location.replace(HOME) existe)
        auth = "const AUTHORIZE = 'https://x.com/i/oauth2/authorize?';"
        self.assertEqual(acc.count(auth), 1)
        self.assertEqual(re.findall(r"\bAUTHORIZE\b", acc), ["AUTHORIZE", "AUTHORIZE"])
        self.assertIn("!url.startsWith(AUTHORIZE)", acc)
        self.assertNotRegex(acc.replace(auth, ""), r"//(www\.)?(x|twitter)\.com|location\.(assign|href\s*=)|window\.open")
        self.assertEqual(re.findall(r"location\.\w+\(", acc), ["location.reload(", "location.replace("])
        self.assertEqual(re.findall(r"https?://[^'\"\s)]+", acc.replace(auth, "")), ["https://video.twimg.com"])
        self.assertIn("const HOME = '/tv';", acc)


class TestStaticRoute(Base):
    def test_closed_list_csp_key_and_gates(self):
        a = self.app(OPENTV_X_ACCOUNT="1")
        s = Servers(self, a)
        st, h, body = s.req("GET", "/x-account/")
        self.assertEqual(st, 200)
        self.assertIn('src="account.mjs"', body)
        self.assertIn('content="%s"' % a.tv_key, body)          # clé TV de ce démarrage, comme tv.html
        self.assertNotIn("{{TV_KEY}}", body)
        self.assertEqual(h["content-security-policy"], xaccount.CSP)
        self.assertIn("connect-src 'self'", xaccount.CSP)
        self.assertIn("img-src 'self' data: https://pbs.twimg.com;", xaccount.CSP)
        self.assertIn("media-src 'self' https://video.twimg.com;", xaccount.CSP)
        for name in ("account.mjs", "app.mjs", "data.mjs", "media.mjs", "model.mjs", "nav.mjs"):
            st, h, b = s.req("GET", "/x-account/" + name)
            self.assertEqual((st, h["content-type"]), (200, "text/javascript; charset=utf-8"), name)
            self.assertNotIn(a.tv_key, b, name)                   # la clé n'est jamais dans un autre fichier
        self.assertEqual(s.req("GET", "/x-account")[0], 308)
        for p in ("/x-account/main.mjs", "/x-account/trial.mjs", "/x-account/../tv.js", "/x-account/%2e%2e/tv.html",
                  "/x-account/demo-media/clip-a-aurore.webm", "/x-account/test/e2e.mjs", "/x-account/api/x/feed",
                  "/fixture-media/a440.webm"):
            self.assertEqual(s.req("GET", p)[0], 404, p)
        self.assertEqual(s.req("GET", "/x-account/", headers={"Host": "evil.example"})[0], 421)
        st, h, _ = s.req("GET", "/tv")
        self.assertEqual(h["content-security-policy"].count("connect-src 'self'"), 1)   # CSP de /tv inchangée
        self.assertNotIn("twimg", h["content-security-policy"])
        a.tv_client_uids = frozenset({4242})
        a.peer_uid_fn = lambda ip, port, sport: 1
        self.assertEqual(s.req("GET", "/x-account/")[0], 403)    # kiosque seulement

    def test_index_csp_meta_matches_route(self):
        with open(os.path.join(PI4, "ui", "x-account", "index.html"), encoding="utf-8") as f:
            html = f.read()
        meta = re.search(r'http-equiv="Content-Security-Policy" content="([^"]+)"', html).group(1)
        self.assertEqual(meta + "; frame-ancestors 'none'", xaccount.CSP)
        with open(os.path.join(PI4, "ui", "x-account", "account.mjs"), encoding="utf-8") as f:
            self.assertIn("MEDIA_ORIGINS = Object.freeze(['https://video.twimg.com'])", f.read())

    def test_installer_lists_match_route(self):
        with open(os.path.join(PI4, "install.sh"), encoding="utf-8") as f:
            sh = f.read()
        host = re.search(r'for u in ([^;]+); do add "\$HERE/ui/x-account/', sh).group(1).split()
        mods = re.search(r'for u in ([^;]+); do\n  add "\$REPO/apps/x-tv/web/\$u" "/opt/opentv/share/ui/x-account/',
                         sh).group(1).split()
        # qrcode.js : le générateur déjà livré pour /tv (cfg.qrcode_js), servi par la route, pas recopié
        self.assertEqual(set(host) | set(mods) | {"qrcode.js"}, {v[0] for v in xaccount.FILES.values()})
        self.assertEqual(tuple(host), HOST_FILES)
        with open(os.path.join(PI4, "uninstall.sh"), encoding="utf-8") as f:
            self.assertIn("/opt/opentv/share/ui/x-account /opt/opentv/share/ui/x-trial/demo-media ", f.read())
        with open(os.path.join(PI4, "opentv-pi.env.example"), encoding="utf-8") as f:
            self.assertIn("#OPENTV_X_ACCOUNT=0\n", f.read())


class TestTransportContract(Base):
    def setUp(self):
        self.a = self.app(OPENTV_X_ACCOUNT="1")
        self.s = Servers(self, self.a)

    def test_not_configured_is_never_ready(self):
        st, _, b = self.get(self.s, self.a, xaccount.STATUS_PATH)
        self.assertEqual((st, b), (200, {"ok": True, "mode": "compte", "state": "not_configured"}))
        st, _, b = self.get(self.s, self.a, xaccount.FEED_PATH)
        self.assertEqual((st, b["error"]), (503, "not_configured"))
        st, b = self.post_action(self.s, self.a, {"postId": "t-1", "kind": "like", "desired": True})
        self.assertEqual((st, b["status"]), (200, "denied"))

    def test_adapter_states(self):
        ad = self.a.x_account_adapter = FixtureAdapter(status="disconnected")
        self.assertEqual(self.get(self.s, self.a, xaccount.STATUS_PATH)[2]["state"], "disconnected")
        ad.state = "connected"
        self.assertEqual(self.get(self.s, self.a, xaccount.STATUS_PATH)[2]["state"], "connected")
        ad.state = "ready"   # toute autre valeur : jamais « connected »
        self.assertEqual(self.get(self.s, self.a, xaccount.STATUS_PATH)[2]["state"], "disconnected")

        class Broken(FixtureAdapter):
            def status(self):
                raise RuntimeError("panne")
        self.a.x_account_adapter = Broken()
        self.assertEqual(self.get(self.s, self.a, xaccount.STATUS_PATH)[2]["state"], "disconnected")

    def test_feed_contract_and_errors(self):
        ad = self.a.x_account_adapter = FixtureAdapter()
        st, h, b = self.get(self.s, self.a, xaccount.FEED_PATH)
        self.assertEqual(st, 200)
        self.assertEqual([p["id"] for p in b["posts"]], ["t-1", "m-a", "m-b", "t-2"])
        self.assertEqual(b["capabilities"], {"like": True, "bookmark": True})
        ad.feed_error = xaccount.AuthRequired()
        self.assertEqual(self.get(self.s, self.a, xaccount.FEED_PATH)[0], 401)
        ad.feed_error = RuntimeError("jeton=secret")
        st, _, b = self.get(self.s, self.a, xaccount.FEED_PATH)
        self.assertEqual((st, b), (502, {"ok": False, "error": "upstream"}))   # jamais le détail de l'erreur
        ad.feed_error = None
        for bad in ([{"id": "a"}, {"id": "a"}], [{"id": ""}], [{"id": 3}], ["x"]):
            ad.feed_posts = bad
            self.assertEqual(self.get(self.s, self.a, xaccount.FEED_PATH)[0], 502, bad)

    def test_gates(self):
        self.a.x_account_adapter = FixtureAdapter()
        self.assertEqual(self.s.req("GET", xaccount.FEED_PATH)[0], 403)                      # sans clé TV
        self.assertEqual(self.get(self.s, self.a, xaccount.FEED_PATH, **{"Sec-Fetch-Site": "cross-site"})[0], 403)
        self.assertEqual(self.get(self.s, self.a, xaccount.FEED_PATH, **{"Sec-Fetch-Site": "same-origin"})[0], 200)
        body = {"postId": "t-1", "kind": "like", "desired": True}
        self.assertEqual(self.post_action(self.s, self.a, body, Origin="https://x.com")[0], 403)
        self.assertEqual(self.post_action(self.s, self.a, body, **{"Content-Type": "text/plain"})[0], 415)
        self.assertEqual(self.post_action(self.s, self.a, body, **{"X-OpenTV-TV": "faux"})[0], 403)
        self.assertEqual(self.post_action(self.s, self.a, "x" * 600)[0], 413)
        for bad in ({"postId": "t-1", "kind": "like"}, {"postId": "t-1", "kind": "repost", "desired": True},
                    {"postId": "", "kind": "like", "desired": True}, {"postId": "t-1", "kind": "like", "desired": 1},
                    {"postId": "t-1", "kind": "like", "desired": True, "extra": 1}):
            self.assertEqual(self.post_action(self.s, self.a, bad)[0], 400, bad)
        self.assertEqual(self.a.x_account_adapter.calls, [])

    def test_action_gates_zero_write_unless_eligible(self):
        ad = self.a.x_account_adapter = FixtureAdapter(caps={"like": True, "bookmark": False})
        act = lambda pid, kind, d: self.post_action(self.s, self.a, {"postId": pid, "kind": kind, "desired": d})[1]
        self.assertEqual(act("t-1", "like", True)["reason"], "unknown_post")   # aucun fil servi encore
        self.get(self.s, self.a, xaccount.FEED_PATH)
        self.assertEqual(act("q-9", "like", True)["reason"], "unknown_post")   # post cité : jamais une cible
        self.assertEqual(act("t-1", "bookmark", True)["reason"], "capability")  # capacité fausse au fil
        ad.now_caps["bookmark"] = True
        self.assertEqual(act("t-1", "bookmark", True)["reason"], "capability")  # vraie maintenant, fausse au fil servi
        self.assertEqual(act("t-2", "like", True)["reason"], "unknown_state")   # état inconnu : rien envoyé
        self.assertEqual(act("t-1", "like", False)["reason"], "already")         # déjà dans cet état
        ad.now_caps["like"] = False
        self.assertEqual(act("t-1", "like", True)["reason"], "capability")      # droit COURANT retiré
        self.assertEqual(ad.calls, [])
        ad.now_caps["like"] = True
        self.assertEqual(act("t-1", "like", True), {"status": "confirmed", "value": True})
        self.assertEqual(act("t-1", "like", True)["reason"], "already")          # 2e OK : jamais une 2e écriture
        self.assertEqual(ad.calls, [("t-1", "like", True)])
        ad.reply = {"status": "accepted"}
        self.assertEqual(act("m-a", "like", True), {"status": "accepted"})
        self.assertEqual(act("m-a", "like", False)["reason"], "unknown_state")   # accepté = inconnu jusqu'au fil
        ad.reply = {"status": "confirmed", "value": "oui"}
        self.assertEqual(act("t-1", "like", False), {"status": "unknown"})       # réponse non booléenne : inconnu
        self.assertEqual(len(ad.calls), 3)
        logs = json.dumps(self.a.test_logs)
        self.assertNotIn("t-1", logs)
        self.assertNotIn("m-a", logs)                                            # jamais d'identifiant journalisé

    def test_recheck_after_a_write_settled_between_gate_and_lock(self):
        """2e requête : porte passée PENDANT la 1re écriture, verrou obtenu APRÈS qu'elle a fini -> revérifiée, refusée."""
        a = self.a
        bridge_ready = threading.Event()

        class Racing(FixtureAdapter):
            def __init__(self):
                super().__init__(delay=0.3)
                self.n = 0

            def capabilities(self):
                self.n += 1
                if self.n == 2:   # 2e requête : attendre que la 1re ait écrit, réglé l'état et rendu le verrou
                    bridge_ready.set()
                    end = time.monotonic() + 3
                    while (len(self.calls) < 1 or a.x_account_bridge.inflight.locked()) and time.monotonic() < end:
                        time.sleep(0.01)
                    time.sleep(0.05)
                return dict(self.now_caps)
        ad = a.x_account_adapter = Racing()
        self.get(self.s, a, xaccount.FEED_PATH)
        res = []
        body = {"postId": "t-1", "kind": "like", "desired": True}
        t1 = threading.Thread(target=lambda: res.append(self.post_action(self.s, a, body)[1]))
        t1.start()
        time.sleep(0.1)
        res.append(self.post_action(self.s, a, body)[1])
        t1.join(5)
        self.assertTrue(bridge_ready.is_set())
        self.assertEqual(ad.calls, [("t-1", "like", True)])
        self.assertIn({"status": "denied", "reason": "already"}, res)

    def test_concurrent_presses_one_write(self):
        ad = self.a.x_account_adapter = FixtureAdapter(delay=0.4)
        self.get(self.s, self.a, xaccount.FEED_PATH)
        res = []
        ts = [threading.Thread(target=lambda: res.append(self.post_action(
            self.s, self.a, {"postId": "t-1", "kind": "like", "desired": True})[1])) for _ in range(4)]
        for t in ts:
            t.start()
        for t in ts:
            t.join(5)
        self.assertEqual(ad.calls, [("t-1", "like", True)])
        self.assertEqual(sorted(r["status"] for r in res), ["confirmed", "denied", "denied", "denied"])


def full_chrome():
    c = os.environ.get("OPENTV_TEST_CHROME_FULL")
    return c if c and os.path.exists(c) else None


FFMPEG = shutil.which("ffmpeg")


@unittest.skipUnless(shutil.which("node") and os.environ.get("OPENTV_TEST_PLAYWRIGHT") and full_chrome() and FFMPEG,
                     "bout en bout : OPENTV_TEST_PLAYWRIGHT + OPENTV_TEST_CHROME_FULL + node + ffmpeg")
class TestXAccountTileBrowser(unittest.TestCase):
    """Chemin réel depuis la tuile, fichiers INSTALLÉS (install.sh --root), vrai service, vrai Chromium :
    1. sans adaptateur : écran « aucun compte relié », aucun fil ni démo, Échap -> /tv ;
    2. adaptateur fictif : ↑↓ démarre la vidéo sélectionnée AVEC le son, la précédente coupée et en pause ; aucune
       écriture au défilement ; OK tenu sur J'aime = UNE écriture ; détail et Retour clavier ; Quitter X -> /tv sans
       nouveau lecteur ni requête média ;
    3. TÉMOIN NÉGATIF du Retour court relayé : ui/x-account/remote.mjs RETIRÉ de l'installation, Retour PHYSIQUE
       KEY_EXIT 174 (vc4-hdmi simulé, VRAIE aide OPENTV_X_BACK=1, VRAIE action root) depuis le détail : aucune page
       n'accuse -> filet de relance du kiosque -> /tv ; le clavier n'est jamais lu (chemin positif :
       test_x_account_remote.TestXAccountRemoteBrowser)."""

    def clip(self, d, name, hz):
        out = os.path.join(d, name)
        subprocess.run([FFMPEG, "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=25", "-f", "lavfi",
                        "-i", "sine=frequency=%d:sample_rate=48000" % hz, "-t", "60", "-c:v", "libvpx-vp9",
                        "-deadline", "realtime", "-cpu-used", "8", "-b:v", "300k", "-c:a", "libopus", "-shortest",
                        out], check=True, timeout=120)
        return out

    def test_tile_to_account_client_remote_paths(self):
        root = tempfile.mkdtemp(prefix="otvxacce2e", dir="/tmp")
        self.addCleanup(shutil.rmtree, root, True)
        env = dict(os.environ, LC_ALL="C")
        env.pop("OPENTV_ROOT", None)
        p = subprocess.run(["bash", os.path.join(PI4, "install.sh"), "--root", root, "--skip-preflight"],
                           capture_output=True, timeout=180, env=env)
        self.assertEqual(p.returncode, 0, p.stderr.decode()[-2000:])
        share = os.path.join(root, "opt/opentv/share/ui")
        self.assertEqual(set(os.listdir(os.path.join(share, "x-account"))) | {"qrcode.js"},
                         {v[0] for v in xaccount.FILES.values()})
        a = make_app(self, OPENTV_REMOTE_ENABLED="0", OPENTV_X_ACCOUNT="1", OPENTV_SHARE_DIR=share)
        config.save_device(a.cfg, {"name": "Salon"})
        a.reload_device()
        s = Servers(self, a)
        run_dir = a.cfg.run_dir
        tv = "http://127.0.0.1:%d/tv" % s.web.tv_port()
        clips = tmp(self)
        cfg = {"chrome": full_chrome(), "tv": tv, "clips": {"a440.webm": self.clip(clips, "a440.webm", 440),
                                                           "b660.webm": self.clip(clips, "b660.webm", 660)}}
        cfg["profile"] = tempfile.mkdtemp(prefix="otvxacc-prof", dir="/tmp")
        shots = os.environ.get("OPENTV_TEST_SHOT_DIR")   # captures facultatives, hors dépôt
        if shots and not os.path.abspath(shots).startswith(REPO + os.sep):
            cfg["shots"] = shots
        node = NodeDriver(self, os.path.join(PI4, "tests", "e2e_x_account.js"), cfg)
        line = node.line
        marker = os.path.join(run_dir, xescape.MARKER)

        # 1. non relié
        u = line("UNLINKED ", timeout=90)
        self.assertTrue(u["url"].endswith("/x-account/"), u)
        self.assertEqual(u["state"], "not_configured")
        self.assertIn("compte non configuré", u["text"])
        self.assertIn("aucune démo", u["text"])
        self.assertIn("OPENTV_X_ACCOUNT=0", u["text"])
        self.assertEqual((u["focus"], u["videos"], u["posts"], u["demo"]), ("home", 0, 0, False))
        self.assertEqual(u["after"], "/tv")
        self.assertNotIn("/api/x/feed|GET", u["requests"])                 # aucun fil demandé sans compte
        self.assertIn("/api/x/account|GET", u["requests"])
        self.assertFalse(os.path.exists(marker))                            # /tv rechargée : témoin retiré

        # 2. compte fictif
        ad = a.x_account_adapter = FixtureAdapter(feed_posts=posts(tv[:-3]))
        node.send("ACCOUNT")
        sc = line("SCROLLED ", timeout=90)
        self.assertTrue(xescape.read_marker(run_dir, UID))   # témoin posé par le VRAI service
        self.assertEqual(ad.calls, [])                                       # défilement : zéro écriture
        node.send("COUNT")
        r = line("ACCOUNT ", timeout=90)
        self.assertEqual((r["badge"], r["state"], r["first"]), ("Compte", "connected", "t-1"))
        self.assertEqual(r["burst_unpaused"], [] if sc["sel"] not in ("m-a", "m-b") else [sc["sel"]])
        self.assertEqual(r["clicks_after_scroll"], 0)
        self.assertEqual(r["action_focus"], "like")
        self.assertEqual(ad.calls, [("m-b", "like", True)])                  # OK tenu : UNE écriture
        self.assertEqual(r["back_to_post"], "m-b")
        self.assertTrue(r["detail_video_in_detail"])
        self.assertEqual(r["after_detail_sel"], "m-b")
        self.assertTrue(r["video_back_in_card"])
        self.assertEqual(r["exit_focus"], "stay")                            # Rester au focus par défaut
        self.assertEqual(r["after_exit"], "/tv")
        self.assertEqual(r["videos_before_exit"], 2)
        self.assertEqual(r["videos_on_tv"], 0)
        self.assertEqual(r["after_exit_requests"], [])                       # aucun lecteur ni média après Quitter X
        self.assertEqual(r["rejects"], [])
        self.assertEqual(r["plays"][:3], ["m-a", "m-b", "m-a"])
        self.assertFalse(os.path.exists(marker))

        # 3. Retour physique 174 depuis le détail : filet (aucun accusé de page) -> relance -> /tv
        req, stamp = tmp(self), tmp(self)
        devs = FakeDevices(self)
        kbd = devs.add("USB Keyboard")
        hdmi = devs.add("vc4-hdmi-0")
        h = xescape.Helper(run_dir, req, UID, watcher_factory=devs.factory)   # back=True (OPENTV_X_BACK=1)
        stop = threading.Event()
        t = threading.Thread(target=h.run, args=(stop,), kwargs={"poll_s": 0.05}, daemon=True)
        t.start()
        self.addCleanup(lambda: (stop.set(), t.join(3)))
        os.unlink(os.path.join(share, "x-account", "remote.mjs"))                 # témoin négatif : module absent
        node.send("DETAIL")
        d = line("X_DETAIL ", timeout=90)
        self.assertEqual((d["url"], d["sel"], d["remote"]), ("/x-account/", "m-b", "absent"))   # client X intact
        self.assertTrue(wait(lambda: h.watcher is not None and h.watcher.ready.is_set()))
        reqp = os.path.join(req, xescape.REQUEST)
        os.write(kbd, ev(174, 1))                                            # clavier : jamais lu
        time.sleep(0.3)
        self.assertFalse(os.path.exists(os.path.join(req, xescape.REMOTE)))
        t0 = time.monotonic()
        os.write(hdmi, ev(174, 1) + ev(174, 0))                              # Retour Samsung, appui court
        self.assertTrue(wait(lambda: os.path.exists(os.path.join(req, xescape.REMOTE))))
        self.assertTrue(wait(lambda: os.path.exists(reqp), xescape.ACK_S + 1.5))
        waited = time.monotonic() - t0
        self.assertGreaterEqual(waited, xescape.ACK_S - 0.2)                 # filet après l'attente d'accusé
        restarts = []

        def restart():
            restarts.append(1)
            node.send("RESTART")
            return True
        res = xescape.run_action(req, run_dir, stamp, keys_uid=UID, service_uid=UID, restart=restart)
        self.assertEqual((res["action"], res["ok"]), ("restart", True))
        back = line("TV ", timeout=60)
        self.assertEqual(back["before_restart"], "/x-account/")
        self.assertEqual(back["url"], tv)
        self.assertFalse(os.path.exists(marker))
        self.assertTrue(wait(lambda: h.watcher is None))
        self.assertEqual(len(restarts), 1)
        out = node.finish()
        self.assertEqual(node.leftovers(), [])
        self.assertEqual(out["pageErrors"], [])
        self.assertEqual(out["fromAccount"], [])                             # /x-account/ : jamais x.com ni autre origine
        self.assertEqual(out["offLoopback"], [])                             # hors affiches du catalogue de /tv
        self.assertEqual(len(ad.calls), 1)
        self.fallback_s = waited
        print("\n[x-account e2e] filet 174 après %.2f s ; écritures=%d" % (waited, len(ad.calls)))


@unittest.skipUnless(shutil.which("node") and os.environ.get("OPENTV_TEST_PLAYWRIGHT") and full_chrome(),
                     "bout en bout : OPENTV_TEST_PLAYWRIGHT + OPENTV_TEST_CHROME_FULL + node")
class TestXTilesBrowser(unittest.TestCase):
    """0.7.37, fichiers INSTALLÉS, vrai service (OPENTV_X_ACCOUNT=1 + OPENTV_X_TRIAL=1), vrai Chromium, AUCUN réseau :
    la rangée Applications rend trois tuiles distinctes ; OK sur « X » ouvre https://x.com/home (servi par une
    fixture locale, rien d'autre de x.com), OK sur « X · Compte » ouvre /x-account/ sans aucune requête vers x.com.
    Chaque ouverture passe par le témoin « X ouvert » du VRAI service."""

    def test_two_destinations_from_tv(self):
        root = tempfile.mkdtemp(prefix="otvxtiles", dir="/tmp")
        self.addCleanup(shutil.rmtree, root, True)
        env = dict(os.environ, LC_ALL="C")
        env.pop("OPENTV_ROOT", None)
        p = subprocess.run(["bash", os.path.join(PI4, "install.sh"), "--root", root, "--skip-preflight"],
                           capture_output=True, timeout=180, env=env)
        self.assertEqual(p.returncode, 0, p.stderr.decode()[-2000:])
        share = os.path.join(root, "opt/opentv/share/ui")
        a = make_app(self, OPENTV_REMOTE_ENABLED="0", OPENTV_X_ACCOUNT="1", OPENTV_X_TRIAL="1", OPENTV_SHARE_DIR=share)
        config.save_device(a.cfg, {"name": "Salon"})
        a.reload_device()
        self.assertIsNone(a.x_account_adapter)                               # aucun compte, aucune fabrique réelle
        s = Servers(self, a)
        tv = "http://127.0.0.1:%d/tv" % s.web.tv_port()
        cfg = {"chrome": full_chrome(), "tv": tv, "profile": tempfile.mkdtemp(prefix="otvxtiles-prof", dir="/tmp")}
        node = NodeDriver(self, os.path.join(PI4, "tests", "e2e_x_tiles.js"), cfg)

        row = node.line("ROW ", timeout=90)
        self.assertEqual(row[0]["row"], ["X", "X · Compte", "X · Essai", "Tableau de bord"])   # ordre : X, puis le compte À CÔTÉ
        self.assertEqual([c["card"] for c in row], ["X", "X · Compte", "X · Essai"])
        self.assertEqual([c["htitle"] for c in row], ["X", "X · Compte", "X · Essai"])   # titre réellement rendu
        self.assertEqual([c["tag"] for c in row], [None, "Compte", "Essai"])            # cartes différenciées
        self.assertEqual([c["letter"] for c in row], ["X", "X", "X"])
        self.assertEqual([c["kind"] for c in row], ["Application"] * 3)
        self.assertEqual(len({c["hmeta"] for c in row}), 3)
        self.assertEqual(row[0]["hmeta"], "Ton fil X en grand, à la télécommande")
        self.assertIn("à part de x.com", row[1]["hmeta"])
        self.assertIn("sans x.com", row[1]["hdesc"])
        self.assertIn("Démo", row[2]["hmeta"])

        x = node.line("XCOM ", timeout=60)
        self.assertEqual(x["url"], "https://x.com/home")
        self.assertEqual(x["title"], "Accueil / X")
        self.assertEqual(x["xcom"], ["/home|GET|nav"])                       # une navigation, vers la fixture seulement
        self.assertTrue(xescape.read_marker(a.cfg.run_dir, UID))              # témoin posé par le VRAI service
        node.send("BACK")

        acc = node.line("ACCOUNT ", timeout=60)
        self.assertEqual(acc["url"], acc["origin"] + "/x-account/")
        self.assertEqual(acc["state"], "not_configured")
        self.assertEqual(acc["xcom"], [])                                    # « X · Compte » : jamais x.com
        self.assertTrue(xescape.read_marker(a.cfg.run_dir, UID))
        out = node.finish()
        self.assertEqual(node.leftovers(), [])
        self.assertEqual(out["xcom"], ["/home|GET|nav"])
        self.assertNotIn("https://x.com", out["refused"])
        self.assertEqual([o for o in out["refused"] if o != "https://img.example"], [])   # affiches du catalogue de test


if __name__ == "__main__":
    unittest.main()