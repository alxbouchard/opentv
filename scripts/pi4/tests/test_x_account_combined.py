"""Intégration X · Compte officiel × Retour Samsung court : UN parcours traversant depuis la tuile, sur les fichiers
INSTALLÉS (install.sh --root), la fabrique de production (xaccountlink.build, seule couture = le transport vers le faux
X TLS loopback) et la VRAIE aide opentv-x-escape (octets KEY_EXIT 174 sur un vc4-hdmi simulé, relais réel).

Parcours (télécommande seule : flèches + OK au clavier, Retour = 174 physique, jamais Échap dans la page) :
  tuile -> Connecter -> QR1 -> 174 : Annuler (demande invalidée, retour HTTPS fermé, ancien QR mort, même document)
  -> 174 sur « Connecter » : OpenTV, AUCUNE demande -> tuile -> Connecter -> QR2 décodé depuis la capture 1080p
  -> téléphone (consentement fixture côté faux X) -> relié, budget à zéro (0 requête API) -> budget -> fil -> détail
  -> 174 : même post, même document, aucune relance du kiosque ni du fil -> menu Compte X -> 174 : refermé, aucun choix
  -> Déconnecter -> confirmation -> 174 : Annuler (rien validé, jetons intacts) -> fil -> appui TENU : OpenTV.
Bilan : aucune écriture vers X, une seule liaison (un échange de code), aucune révocation, aucune relance du kiosque.
Service dans le processus du test (les accusés sont journalisés) ; le service lancé depuis l'arborescence installée
est prouvé à part (test_x_account_link.TestXAccountLinkBrowser).
"""
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
import urllib.parse
from unittest import mock

from tests import test_x_account_link as xl
from tests import x_account_bench as xb
from tests._common import PI4
from tests.test_service import make_app, Servers
from tests.test_x_account import FFMPEG, REPO, full_chrome
from tests.test_x_escape import FakeDevices, NodeDriver, UID, ev, tmp, wait
from opentv_pi import config, xescape

NODE = shutil.which("node")


def setUpModule():
    xl.setUpModule()


def tearDownModule():
    xl.tearDownModule()


@unittest.skipUnless(NODE and os.environ.get("OPENTV_TEST_PLAYWRIGHT") and full_chrome() and FFMPEG and xl._cv2(),
                     "bout en bout : OPENTV_TEST_PLAYWRIGHT + OPENTV_TEST_CHROME_FULL + node + ffmpeg + cv2")
class TestXAccountCombinedBrowser(unittest.TestCase):
    def test_qr_consent_feed_detail_174_same_post_and_safe_returns(self):
        o = xb.Owner(self, xl.LB, xl.PKI)
        root = tempfile.mkdtemp(prefix="otvxcomb", dir="/tmp")
        self.addCleanup(shutil.rmtree, root, True)
        env = dict(os.environ, LC_ALL="C")
        env.pop("OPENTV_ROOT", None)
        p = subprocess.run(["bash", os.path.join(PI4, "install.sh"), "--root", root, "--skip-preflight"],
                           capture_output=True, timeout=180, env=env)
        self.assertEqual(p.returncode, 0, p.stderr.decode()[-2000:])
        share = os.path.join(root, "opt/opentv/share/ui")
        for f in ("account.mjs", "remote.mjs", "app.mjs", "nav.mjs"):
            self.assertTrue(os.path.isfile(os.path.join(share, "x-account", f)), f)
        a = make_app(self, OPENTV_REMOTE_ENABLED="0", OPENTV_X_TV="1", OPENTV_X_ACCOUNT="1", OPENTV_SHARE_DIR=share,
                     OPENTV_QRCODE_JS=os.path.join(share, "qrcode.js"), OPENTV_X_ACCOUNT_CONFIG=o.config,
                     app_kw={"x_account_transport": o.transport()})
        self.assertEqual(a.x_account_reason, "ready")                           # fabrique de production
        self.addCleanup(a.x_account_adapter.close)
        config.save_device(a.cfg, {"name": "Salon"})
        a.reload_device()
        s = Servers(self, a)
        run_dir, req = a.cfg.run_dir, tmp(self)
        boot = a.boot_id                    # macOS : aucun boot_id réel ; aide ET relais reçoivent celui de l'app
        patch = mock.patch.object(xescape, "_boot_id", return_value=boot)
        patch.start()
        self.addCleanup(patch.stop)
        relay = a.x_remote = xescape.RemoteRelay(req, run_dir, UID, boot)
        calls, waits = [], []
        real_ack, real_wait = relay.ack, relay.wait

        def ack(rid, result, page):
            r = real_ack(rid, result, page)
            calls.append((rid, result, page, r[0]))
            return r

        def wait_(since, page):
            waits.append((page, time.monotonic()))       # jeton du document et instant de l'attente
            return real_wait(since, page)
        relay.ack, relay.wait = ack, wait_
        devs = FakeDevices(self)
        hdmi = devs.add("vc4-hdmi-0")
        h = xescape.Helper(run_dir, req, UID, watcher_factory=devs.factory, boot_id=lambda: boot)
        stop = threading.Event()
        t = threading.Thread(target=h.run, args=(stop,), kwargs={"poll_s": 0.05}, daemon=True)
        t.start()
        self.addCleanup(lambda: (stop.set(), t.join(3)))
        reqp = os.path.join(req, xescape.REQUEST)
        tokens = os.path.join(o.state, "x-oauth-tokens.json")
        tv = "http://127.0.0.1:%d/tv" % s.web.tv_port()
        clip = os.path.join(tmp(self), "x.mp4")
        subprocess.run([FFMPEG, "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=25", "-f", "lavfi",
                        "-i", "sine=frequency=440:sample_rate=48000", "-t", "30", "-c:v", "libx264", "-pix_fmt",
                        "yuv420p", "-c:a", "aac", "-movflags", "+faststart", "-shortest", clip], check=True, timeout=120)
        shots = os.environ.get("OPENTV_TEST_SHOT_DIR")
        if not shots or os.path.abspath(shots).startswith(REPO + os.sep):
            shots = tmp(self)
        node = NodeDriver(self, os.path.join(PI4, "tests", "e2e_x_account_combined.js"),
                          {"chrome": full_chrome(), "tv": tv, "clip": clip, "shots": shots,
                           "profile": tempfile.mkdtemp(prefix="otvxcomb-prof", dir="/tmp")})

        def armed():
            self.assertTrue(xescape.read_marker(run_dir, UID, boot_id=boot))
            self.assertTrue(wait(lambda: h.watcher is not None and h.watcher.ready.is_set(), 5), "aide non armée")

        def press():
            """Appui COURT -> résultat de l'unique accusé (accepté) ; le filet n'est jamais déclenché."""
            time.sleep(xescape.BACK_MIN_INTERVAL_S + 0.1)
            n = len(calls)
            os.write(hdmi, ev(174, 1) + ev(174, 0))
            self.assertTrue(wait(lambda: len(calls) > n, 3), "aucun accusé de la page")
            if calls[n][1] != "exit":
                self.assertTrue(wait(lambda: h.pending is None, 1), "filet toujours armé")
            time.sleep(0.3)
            self.assertEqual([c[3] for c in calls[n:]], [200], calls[n:])          # un seul accusé, accepté
            self.assertFalse(os.path.exists(reqp))                                  # aucune relance du kiosque
            return calls[n][1]

        def state():
            node.send("STATE")
            return node.line("STATE ")

        def disarmed():
            self.assertTrue(wait(lambda: h.watcher is None and h.pending is None, 5), "aide encore armée")
            self.assertFalse(os.path.exists(reqp))

        # 1. tuile -> « Connecter » au focus ; OK -> QR1 (retour HTTPS ouvert)
        d0 = node.line("DISCONNECTED ", timeout=90)
        self.assertEqual((d0["account"], d0["focus"], d0["remote"]), ("disconnected", "connect", "on"))
        armed()
        node.send("CONNECT")
        q1 = node.line("QR ", timeout=30)
        url1 = xl.decode_qr(q1["full"])
        self.assertTrue(url1 and url1.startswith("https://x.com/i/oauth2/authorize?"), url1)
        self.assertTrue(o.listener_open())

        # 2. Retour court sur le QR : Annuler — demande invalidée, port refermé, ancien QR mort, on reste dans X
        self.assertEqual(press(), "back")
        node.send("SCREEN disconnected")
        c1 = node.line("ACCOUNT_SCREEN ", timeout=30)
        self.assertEqual((c1["account"], c1["focus"], c1["url"], c1["doc"]), ("disconnected", "connect", "/x-account/",
                                                                              q1["doc"]))
        self.assertIn("Connexion annulée", c1["text"])
        self.assertEqual(c1["posts"], ["/api/x/account/cancel|POST"])               # Annuler, rien d'autre
        self.assertTrue(wait(lambda: not o.listener_open()))
        st_x, cb, _ = o.phone(url1)
        self.assertEqual(st_x, 302)
        self.assertIsInstance(cb, OSError)                                          # le QR quitté ne sert plus
        self.assertEqual((o.x.oauth.token_calls, os.path.exists(tokens)), ([], False))

        # 3. Retour court sur « Connecter » (au focus) : OpenTV, aucune demande d'autorisation
        self.assertEqual(press(), "exit")
        node.send("WAIT_TV")
        at = node.line("AT_TV ", timeout=30)
        self.assertEqual(at["posts"], [])                                           # aucune opération de compte
        self.assertFalse(o.listener_open())
        disarmed()

        # 4. tuile -> Connecter -> QR2 (décodé depuis la capture) -> téléphone : consentement simulé côté faux X
        node.send("OPEN")
        self.assertEqual(node.line("DISCONNECTED ", timeout=60)["focus"], "connect")
        t5 = time.monotonic()                                                       # nouveau document X
        armed()
        node.send("CONNECT")
        q2 = node.line("QR ", timeout=30)
        url2 = xl.decode_qr(q2["full"])
        self.assertTrue(url2 and url2 != url1 and url2.startswith("https://x.com/i/oauth2/authorize?"), url2)
        qs = urllib.parse.parse_qs(url2.split("?", 1)[1], strict_parsing=True)
        self.assertEqual((qs["code_challenge_method"], qs["redirect_uri"]), (["S256"], [o.redirect]))
        res = o.phone(url2)
        self.assertEqual(res[:2], (302, 200), res)
        node.send("LINKED")
        lk = node.line("ACCOUNT_SCREEN ", timeout=30)
        self.assertEqual((lk["account"], lk["focus"]), ("blocked", "home"))
        self.assertIn("aucun budget d’API", lk["text"])
        self.assertEqual(o.api_calls(), [])                                         # budget fermé : zéro appel
        self.assertNotIn("/api/x/feed|GET", lk["api"])

        # 5. budget du propriétaire -> ← OK Réessayer -> fil -> post vidéo -> OK détail
        o.budget(20)
        node.send("FEED")
        fd = node.line("DETAIL_READY ", timeout=60)
        self.assertEqual((fd["view"], fd["detailOpen"], fd["account"]), ("detail", True, "connected"))
        n_api, n_feed = len(o.api_calls()), fd["feedGets"]
        self.assertEqual(n_api, 2)                                                  # users/me + fil

        # 6. Retour court depuis le détail : même post au fil, même document, aucune relance (kiosque ni fil)
        self.assertEqual(press(), "back")
        f1 = state()
        self.assertEqual((f1["url"], f1["doc"], f1["view"], f1["sel"], f1["detailOpen"]),
                         ("/x-account/", fd["doc"], "feed", fd["sel"], False))
        self.assertEqual((f1["vb"]["post"], f1["vb"]["inCard"]), (fd["sel"], True))   # même <video>, revenu en carte
        self.assertEqual((f1["feedGets"], len(o.api_calls())), (n_feed, n_api))   # fil NON redemandé
        self.assertEqual(f1["accountPosts"], fd["accountPosts"])                   # aucune opération de compte

        # 7. menu « Compte X » ouvert -> Retour court : refermé, aucun choix (ni déconnexion ni sortie)
        node.send("MENU")
        m = node.line("MENU_OPEN ", timeout=30)
        self.assertEqual((m["view"], m["focus"]), ("menu", "stay"))
        self.assertEqual(press(), "back")
        m1 = state()
        self.assertEqual((m1["view"], m1["url"], m1["doc"], m1["account"]), ("feed", "/x-account/", fd["doc"], "connected"))
        self.assertEqual(m1["accountPosts"], fd["accountPosts"])

        # 8. menu -> Déconnecter -> confirmation (Annuler au focus) -> Retour court : Annuler, rien validé
        node.send("CONFIRM")
        cf = node.line("ACCOUNT_SCREEN ", timeout=30)
        self.assertEqual((cf["account"], cf["focus"]), ("confirm", "back"))
        self.assertEqual(press(), "back")
        node.send("BACK_TO_FEED")
        bf = node.line("FEED_AGAIN ", timeout=60)
        self.assertEqual((bf["account"], bf["url"], bf["doc"]), ("connected", "/x-account/", fd["doc"]))
        self.assertEqual(bf["posts"], [])                                           # ni déconnexion ni autre
        self.assertTrue(os.path.exists(tokens))                                     # jetons intacts
        self.assertEqual(o.x.oauth.revoked, [])

        # 9. le Retour relayé survit au remontage du fil (aucun 2e départ) : appui TENU -> OpenTV, sans relance
        armed()
        time.sleep(xescape.BACK_MIN_INTERVAL_S + 0.1)
        n = len(calls)
        os.write(hdmi, ev(174, 1))
        time.sleep(xescape.HOLD_S + 0.1)
        os.write(hdmi, ev(174, 2) + ev(174, 2) + ev(174, 0))
        node.send("WAIT_TV")
        node.line("AT_TV ", timeout=30)
        self.assertEqual([(c[1], c[3]) for c in calls[n:]], [("confirm", 200), ("exit", 200)])
        disarmed()
        time.sleep(xescape.EXIT_GRACE_S + 0.3)
        self.assertFalse(os.path.exists(reqp))

        out = node.finish()
        self.assertEqual(node.leftovers(), [])
        self.assertEqual(out["pageErrors"], [])
        self.assertEqual(out["escapes"], [])                                       # aucune touche Retour/Échap DOM
        self.assertEqual([x for x in out["aborted"] if not x.startswith("https://img.example/")], [])
        self.assertEqual([r for r in out["requests"] if r.startswith(("https://x.com", "https://api.x.com"))], [])
        # une seule liaison, aucune écriture, aucune révocation ; chaque appui : un seul accusé accepté
        self.assertEqual([c.get("grant_type") for c in o.x.oauth.token_calls], ["authorization_code"])
        self.assertEqual((o.mutations(), o.x.oauth.revoked), ([], []))
        self.assertTrue(os.path.exists(tokens))
        ops = [(e.get("op"), e.get("outcome")) for e in a.test_logs if e["event"] == "x_account"]
        self.assertEqual(ops, [("connect", "ok"), ("cancel", "ok"), ("connect", "ok")])
        self.assertEqual(sum(r == "/api/x/account/connect|POST" for r in out["requests"]), 2)
        # remount du fil (étape 8) : le module Retour n'a PAS redémarré — un seul jeton de document depuis l'ouverture
        self.assertEqual(len({pg for pg, ts in waits if ts > t5 + 0.5}), 1, waits[-6:])
        for x in o.secrets():
            self.assertNotIn(x, json.dumps(out))
        print("\n[x-account combined e2e] accusés=%s ; requêtes API=%d" % ([c[1] for c in calls], len(o.api_calls())))


if __name__ == "__main__":
    unittest.main()
