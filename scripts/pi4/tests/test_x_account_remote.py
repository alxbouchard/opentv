"""Tuile X en MODE COMPTE : Retour PHYSIQUE Samsung (KEY_EXIT 174) court DANS le client X local (/x-account/).

Chaîne : octets evdev sur un vc4-hdmi -> VRAIE aide (xescape.Helper) -> fichier -> VRAI service (même RemoteRelay que
l'extension x.com, routes propres /api/x/remote[/ack] derrière les portes du mode compte) -> ui/x-account/remote.mjs ->
un pas du client (createApp().back(), même réducteur que la touche Retour). Sans accusé : filet de relance inchangé.
"""
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from unittest import mock

from tests._common import PI4
from tests.test_service import make_app, Servers
from tests.test_x_account import FFMPEG, FixtureAdapter, full_chrome, posts, staged_share
from tests.test_x_escape import FakeDevices, NodeDriver, UID, ev, tmp, wait
from opentv_pi import config, xaccount, xcontext, xescape

NODE = shutil.which("node")
REMOTE_JS = os.path.join(PI4, "ui", "x-account", "remote.mjs")
HARNESS = os.path.join(PI4, "tests", "x_account_remote_harness.mjs")
APP_MJS = os.path.join(os.path.dirname(os.path.dirname(PI4)), "apps", "x-tv", "web", "app.mjs")
PG = "00000000000000a1"


def read(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


class _Svc(unittest.TestCase):
    def setUp(self):
        self.a = make_app(self, OPENTV_SHARE_DIR=staged_share(self), OPENTV_X_ACCOUNT="1")
        self.s = Servers(self, self.a)
        self.req = tmp(self)
        self.a.x_remote = xescape.RemoteRelay(self.req, self.a.cfg.run_dir, UID, self.a.boot_id, wait_s=0.3)
        self.origin = "http://127.0.0.1:%d" % self.s.web.tv_port()

    def post(self, path, body, origin=True, key=True, ctype="application/json", extra=None):
        h = {"Content-Type": ctype}
        if key:
            h["X-OpenTV-TV"] = self.a.tv_key
        if origin:
            h["Origin"] = self.origin if origin is True else origin
        h.update(extra or {})
        r = self.s.req("POST", path, body=body if isinstance(body, str) else json.dumps(body), headers=h)
        return r[0], (json.loads(r[2]) if r[2].startswith("{") else r[2])


class TestLocalRoutes(_Svc):
    def test_wait_and_ack_through_real_service(self):
        W = {"since": None, "page": PG}
        self.assertEqual(self.post(xaccount.REMOTE_PATH, W), (200, {"ok": True, "id": None, "op": None}))
        xescape.write_remote(self.req, "back", "00000000000000d1", time.monotonic(), self.a.boot_id)
        self.assertEqual(self.post(xaccount.REMOTE_PATH, W), (200, {"ok": True, "id": "00000000000000d1", "op": "back"}))
        A = {"id": "00000000000000d1", "result": "back", "page": PG}
        self.assertEqual(self.post(xaccount.REMOTE_ACK_PATH, dict(A, page="00000000000000a2")),
                         (409, {"ok": False, "error": "not_delivered"}))                # autre document : jamais
        self.assertEqual(self.post(xaccount.REMOTE_ACK_PATH, A), (200, {"ok": True}))
        self.assertEqual(self.post(xaccount.REMOTE_ACK_PATH, A), (409, {"ok": False, "error": "duplicate"}))
        self.assertEqual(xescape.read_ack(self.a.cfg.run_dir, UID, self.a.boot_id)["result"], "back")

    def test_hold_event_needs_exit_ack(self):
        W = {"since": None, "page": PG}
        self.post(xaccount.REMOTE_PATH, W)
        xescape.write_remote(self.req, "exit", "00000000000000e1", time.monotonic(), self.a.boot_id)
        self.assertEqual(self.post(xaccount.REMOTE_PATH, W)[1]["op"], "exit")
        self.assertEqual(self.post(xaccount.REMOTE_ACK_PATH, {"id": "00000000000000e1", "result": "back", "page": PG})[0], 409)
        self.assertEqual(self.post(xaccount.REMOTE_ACK_PATH, {"id": "00000000000000e1", "result": "exit", "page": PG})[0], 200)

    def test_gates(self):
        P, A, W = xaccount.REMOTE_PATH, xaccount.REMOTE_ACK_PATH, {"since": None, "page": PG}
        self.assertEqual(self.post(P, W, key=False)[0], 403)
        self.assertEqual(self.post(P, W, extra={"X-OpenTV-TV": "faux"})[0], 403)
        self.assertEqual(self.post(P, W, origin=None)[0], 403)
        self.assertEqual(self.post(P, W, origin="https://x.com")[0], 403)
        self.assertEqual(self.post(P, W, origin=xcontext.EXTENSION_ORIGIN)[0], 403)    # l'extension garde SES routes
        self.assertEqual(self.post(P, W, extra={"Sec-Fetch-Site": "cross-site"})[0], 403)
        self.assertEqual(self.post(P, W, ctype="text/plain")[0], 415)
        self.assertEqual(self.post(P, dict(W, url="/x-account/"))[0], 400)
        self.assertEqual(self.post(P, {"since": None})[0], 400)
        self.assertEqual(self.post(P, {"since": None, "page": "../x"})[0], 400)
        self.assertEqual(self.post(P, dict(W, since="../x"))[0], 400)
        self.assertEqual(self.post(P, dict(W, pad="x" * 400))[0], 413)
        ok = {"id": "00000000000000d1", "result": "back", "page": PG}
        for bad in (dict(ok, result="click"), dict(ok, result="stale"), dict(ok, result="like"), dict(ok, text="t"),
                    {"id": ok["id"], "result": "back"}, dict(ok, id="zz")):
            with self.subTest(bad=bad):
                self.assertEqual(self.post(A, bad)[0], 400)
        self.assertEqual(self.post(A, ok)[0], 409)                                      # aucun appui
        self.assertFalse(os.path.exists(os.path.join(self.a.cfg.run_dir, xescape.REMOTE_ACK)))

    def test_extension_routes_unchanged_and_refuse_the_page(self):
        W = {"since": None, "page": PG}
        self.assertEqual(self.post(xescape.REMOTE_PATH, W)[0], 403)                     # Origin de la page : refusé
        self.assertEqual(self.post(xescape.REMOTE_PATH, W, origin=xcontext.EXTENSION_ORIGIN)[0], 200)
        from opentv_pi import xprobe
        self.assertIs(xprobe.POSTS[xescape.REMOTE_PATH], xescape.handle_remote)
        self.assertEqual(set(xaccount.POSTS), {xaccount.ACTION_PATH, xaccount.REMOTE_PATH, xaccount.REMOTE_ACK_PATH,
                                               xaccount.CONNECT_PATH, xaccount.CANCEL_PATH, xaccount.DISCONNECT_PATH})

    def test_flag_off_404(self):
        a = make_app(self, OPENTV_SHARE_DIR=staged_share(self))
        s = Servers(self, a)
        o = "http://127.0.0.1:%d" % s.web.tv_port()
        for p in (xaccount.REMOTE_PATH, xaccount.REMOTE_ACK_PATH):
            r = s.req("POST", p, body=json.dumps({"since": None, "page": PG}),
                      headers={"Content-Type": "application/json", "X-OpenTV-TV": a.tv_key, "Origin": o})
            self.assertEqual(r[0], 404, p)


class TestLocalPhysicalChain(_Svc):
    """Hors navigateur : octets KEY_EXIT 174 (vc4-hdmi simulé) -> VRAI KeyWatcher -> VRAIE aide -> VRAI service HTTP
    (routes du mode compte, Origin de la page) -> accusé -> filet annulé ; sans accusé : relance bornée."""

    def setUp(self):
        super().setUp()
        self.rundir = self.a.cfg.run_dir
        self.a.x_remote = xescape.RemoteRelay(self.req, self.rundir, UID, self.a.boot_id, wait_s=1.0)
        xescape.set_marker(self.rundir, True, boot_id=self.a.boot_id)
        devs = FakeDevices(self)
        self.kbd, self.hdmi = devs.add("USB Keyboard"), devs.add("vc4-hdmi-0")
        self.h = xescape.Helper(self.rundir, self.req, UID, watcher_factory=devs.factory, boot_id=lambda: self.a.boot_id,
                                min_interval_s=0.0, exit_grace_s=1.0)
        stop = threading.Event()
        t = threading.Thread(target=self.h.run, args=(stop,), kwargs={"poll_s": 0.05}, daemon=True)
        t.start()
        self.addCleanup(lambda: (stop.set(), t.join(3)))
        self.assertTrue(wait(lambda: self.h.watcher is not None and self.h.watcher.ready.is_set()))
        self.reqp = os.path.join(self.req, xescape.REQUEST)
        self.assertEqual(self.post(xaccount.REMOTE_PATH, {"since": None, "page": PG})[1]["id"], None)   # document né

    def test_short_press_acked_by_local_page_no_restart(self):
        os.write(self.kbd, ev(174, 1))                                                  # clavier : jamais lu
        got = []
        th = threading.Thread(target=lambda: got.append(self.post(xaccount.REMOTE_PATH, {"since": None, "page": PG})[1]))
        th.start()
        time.sleep(0.1)
        os.write(self.hdmi, ev(174, 1) + ev(174, 0))
        th.join(5)
        self.assertEqual(got[0]["op"], "back")
        self.assertEqual(self.post(xaccount.REMOTE_ACK_PATH, {"id": got[0]["id"], "result": "back", "page": PG})[0], 200)
        self.assertTrue(wait(lambda: self.h.pending is None, 1.0))
        time.sleep(xescape.ACK_S + 0.3)
        self.assertFalse(os.path.exists(self.reqp))

    def test_unacked_falls_back_to_restart(self):
        os.write(self.hdmi, ev(174, 1) + ev(174, 0))
        self.assertTrue(wait(lambda: os.path.exists(os.path.join(self.req, xescape.REMOTE))))
        self.assertTrue(wait(lambda: os.path.exists(self.reqp), xescape.ACK_S + 1.0))
        r = xescape.run_action(self.req, self.rundir, tmp(self), keys_uid=UID, service_uid=UID, restart=lambda: True,
                               boot_id=lambda: self.a.boot_id)
        self.assertEqual(r["action"], "restart")


@unittest.skipUnless(NODE, "node absent")
class TestRemoteModuleHarness(unittest.TestCase):
    """VRAI remote.mjs sous horloge, fetch et visibilité simulés ; mutants : chaque garde est porteuse."""

    def run_h(self, src=REMOTE_JS):
        p = subprocess.run([NODE, HARNESS, src], capture_output=True, text=True, timeout=60)
        try:
            return json.loads(p.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            return {"stderr": p.stderr[-2000:]}

    def check(self, o):
        exp = {"detail": ("back", "back"), "action": ("back", "back"), "feed": ("confirm", "back"),
               "refresh": ("confirm", "back"), "loading": ("confirm", "back"), "error_screen": ("confirm", "back"),
               "exitview": ("feed", "back"), "unlinked": ("exit", "home"), "boot": ("exit", "home"),
               "booterror": ("exit", "home"), "leaving": ("exit", "home"), "hold": ("exit", "home"),
               # intégration X · Compte : menu refermé ; QR / confirmation = Annuler ; jamais Connecter ni Déconnecter
               "menu": ("back", "back"), "menu_status": ("back", "back"),
               "acct_pending": ("back", "back"), "acct_confirm": ("back", "back"),
               "acct_exchanging": ("busy", None), "acct_busy": ("busy", None),
               "acct_disconnected": ("exit", "home"), "acct_blocked": ("exit", "home"),
               "acct_not_configured": ("exit", "home"), "acct_error": ("exit", "home")}
        for k, (ack, act) in exp.items():
            self.assertEqual(o[k], {"acks": [ack], "acts": [act] if act else []}, k)
        for k in ("ack_refuse", "ack_okfalse", "ack_silent", "ack_late"):
            self.assertEqual(o[k], {"acks": ["back"], "acts": [], "waits": 2}, k)    # rien ; l'attente reprend
        for k in ("moved", "phase_moved", "hidden_mid"):
            self.assertEqual(o[k], {"acks": ["back"], "acts": []}, k)
        self.assertEqual(o["hidden"], {"w0": 0, "w1": 1, "acks": [], "acts": [], "after": 1})
        self.assertEqual(o["serial"], {"during": 1, "after": 2, "since": [None, "0000000000000007"]})
        self.assertEqual(o["dedupe"]["acks"], ["back"])
        self.assertEqual(o["dedupe"]["acts"], ["back"])
        rq = o["reqs"]
        for k, path, keys in (("wait", "/api/x/remote", ["page", "since"]), ("ack", "/api/x/remote/ack", ["id", "page", "result"])):
            self.assertEqual(rq[k], {"path": path, "method": "POST", "headers": {"Content-Type": "application/json",
                                     "X-OpenTV-TV": "k" * 40}, "credentials": "same-origin", "redirect": "error",
                                     "keys": keys, "signal": True}, k)
        self.assertRegex(rq["page0"], r"^[0-9a-f]{16}$")
        self.assertEqual((rq["pages"], rq["dataset"]), (2, "on"))                     # nouveau jeton après le cache
        self.assertEqual(o["stop403"], {"waits": 1, "dataset": "off"})
        self.assertEqual(o["stop404"], {"waits": 1, "dataset": "off"})
        self.assertEqual(o["retry"], {"early": 1, "late": 2})
        self.assertEqual(o["wait_timeout"], {"waits": 2})

    def test_real_module(self):
        o = self.run_h()
        self.assertNotIn("stderr", o, o)
        self.check(o)

    def test_mutants_fail(self):
        src = read(REMOTE_JS)
        mutants = {
            "feed_exits": ("  return 'confirm';\n}", "  return 'exit';\n}"),
            "exit_view_quits": ("if (s.nav.view === 'exit') return 'feed';", "if (s.nav.view === 'exit') return 'exit';"),
            "detail_confirms": ("if (s.nav.view === 'detail' || s.nav.zone === 'action') return 'back';", ""),
            "unlinked_stays": ("if (s.phase !== 'connected' || !s.nav) return 'exit';", "if (!s.nav) return 'exit';"),
            "act_without_accepted_ack": ("ok = !!b && b.ok === true;", "ok = true;"),
            "act_when_late_or_hidden": ("if (!ok || now() - t0 > ACK_ACT_MS || !live() || r.page !== page) return;",
                                        "if (!ok) return;"),
            "act_when_state_moved": ("if (s1.phase !== s0.phase || s1.nav !== s0.nav || s1.screen !== s0.screen) return;",
                                     ""),
            "hidden_acks": ("if (!live()) return;                               // masqué",
                            "if (false) return;                               // masqué"),
            "hidden_waits": ("if (r.waiting || !live()) return;", "if (r.waiting) return;"),
            "no_dedupe": ("b.id !== r.since &&", ""),
            "ack_unbounded": ("const cut = later(() => ctl.abort(), 2 * ACK_ACT_MS);", "const cut = 0;"),
            "concurrent_waits": ("        await handle(b.id, b.op);", "        handle(b.id, b.op);"),
            "same_token_after_cache": ("r.page = token(c); loop();", "loop();"),
            "retry_hot_loop": ("      delay = RETRY_MS;\n    } finally", "      delay = 0;\n    } finally"),
            "qr_exits": ("if (s.account === 'pending' || s.account === 'confirm') return 'back';",
                         "if (s.account === 'confirm') return 'back';"),
            "confirm_exits": ("if (s.account === 'pending' || s.account === 'confirm') return 'back';",
                              "if (s.account === 'pending') return 'back';"),
            "account_all_back": ("    return 'exit';\n  }\n  if (s.phase !== 'connected'", "    return 'back';\n  }\n  if (s.phase !== 'connected'"),
            "busy_ignored": ("if (s.busy || s.account === 'exchanging') return 'busy';", ""),
            "busy_acts": ("    if (d === 'busy') return;", ""),
            "menu_confirms": ("  if (s.nav.view === 'menu') return 'back';", ""),
        }
        d = tempfile.mkdtemp(prefix="otvxarm", dir="/tmp")
        self.addCleanup(shutil.rmtree, d, True)
        for name, (a, b) in mutants.items():
            with self.subTest(mutant=name):
                self.assertEqual(src.count(a), 1, name)
                p = os.path.join(d, name + ".mjs")
                with open(p, "w", encoding="utf-8") as f:
                    f.write(src.replace(a, b))
                o = self.run_h(p)
                with self.assertRaises(AssertionError):
                    self.check(o)


class TestStatic(unittest.TestCase):
    def test_module_served_installed_and_isolated(self):
        self.assertEqual(xaccount.FILES["remote.mjs"], ("remote.mjs", xaccount.JS))
        sh = read(os.path.join(PI4, "install.sh"))
        self.assertIn('for u in index.html account.mjs account.css remote.mjs; do add "$HERE/ui/x-account/$u"', sh)
        acc = read(os.path.join(PI4, "ui", "x-account", "account.mjs"))
        self.assertEqual(acc.count("import('./remote.mjs')"), 1)                         # chargé à part (absent : filet)
        self.assertNotIn("from './remote.mjs'", acc)
        code = "\n".join(l for l in read(REMOTE_JS).splitlines() if not l.lstrip().startswith("//"))
        for bad in (r"\.click\(", r"dispatchEvent", r"KeyboardEvent", r"localStorage|sessionStorage|indexedDB|cookie",
                    r"location\.", r"x\.com|twitter", r"/api/x/action", r"evdev|/dev/input", r"chrome\."):
            self.assertNotRegex(code, bad)
        self.assertEqual(sorted(set(__import__("re").findall(r"'(/api/[^']+)'", code))), ["/api/x/remote", "/api/x/remote/ack"])

    def test_app_back_is_return_only(self):
        src = read(APP_MJS)
        i = src.index("    back() {")
        body = src[i:src.index("\n    },", i)]
        self.assertIn("reduce(nav, 'back',", body)
        self.assertIn("if (r.effect && r.effect.type === 'close') run(r.effect);", body)   # jamais act/exit/reload
        self.assertNotRegex(body, r"'ok'|'up'|'down'|'left'|'right'|setAction|onExit")


@unittest.skipUnless(NODE and os.environ.get("OPENTV_TEST_PLAYWRIGHT") and full_chrome() and FFMPEG,
                     "bout en bout : OPENTV_TEST_PLAYWRIGHT + OPENTV_TEST_CHROME_FULL + node + ffmpeg")
class TestXAccountRemoteBrowser(unittest.TestCase):
    """Tuile X -> /x-account/ (fichiers INSTALLÉS, vrai service, Chromium complet) ; Retour = octets KEY_EXIT 174 sur un
    vc4-hdmi simulé, VRAIE aide (défauts : ACK_S, HOLD_S, EXIT_GRACE_S), relais réel ; aucune touche Retour/Échap
    envoyée à la page. Toutes les tentatives d'accusé reçues par le service sont journalisées par le test."""

    def clip(self, d, name, hz):
        out = os.path.join(d, name)
        subprocess.run([FFMPEG, "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=25", "-f", "lavfi",
                        "-i", "sine=frequency=%d:sample_rate=48000" % hz, "-t", "60", "-c:v", "libvpx-vp9",
                        "-deadline", "realtime", "-cpu-used", "8", "-b:v", "300k", "-c:a", "libopus", "-shortest",
                        out], check=True, timeout=120)
        return out

    def test_short_return_in_local_x_then_deliberate_and_fallback_exits(self):
        root = tempfile.mkdtemp(prefix="otvxarme2e", dir="/tmp")
        self.addCleanup(shutil.rmtree, root, True)
        env = dict(os.environ, LC_ALL="C")
        env.pop("OPENTV_ROOT", None)
        p = subprocess.run(["bash", os.path.join(PI4, "install.sh"), "--root", root, "--skip-preflight"],
                           capture_output=True, timeout=180, env=env)
        self.assertEqual(p.returncode, 0, p.stderr.decode()[-2000:])
        share = os.path.join(root, "opt/opentv/share/ui")
        self.assertTrue(os.path.isfile(os.path.join(share, "x-account", "remote.mjs")))
        a = make_app(self, OPENTV_REMOTE_ENABLED="0", OPENTV_X_ACCOUNT="1", OPENTV_SHARE_DIR=share)
        config.save_device(a.cfg, {"name": "Salon"})
        a.reload_device()
        s = Servers(self, a)
        run_dir, req = a.cfg.run_dir, tmp(self)
        # macOS : aucun boot_id réel ('' : jamais accepté par le relais). Témoin (service), aide ET relais partagent celui
        # de l'application ; l'aide le reçoit EXPLICITEMENT (défaut lié à la définition : un patch ne l'atteint pas).
        boot = a.boot_id
        patch = mock.patch.object(xescape, "_boot_id", return_value=boot)
        patch.start()
        self.addCleanup(patch.stop)
        relay = a.x_remote = xescape.RemoteRelay(req, run_dir, UID, boot)
        calls = []   # TOUTES les tentatives d'accusé reçues par le service
        real_ack = relay.ack

        def ack(rid, result, page):
            r = real_ack(rid, result, page)
            calls.append((rid, result, page, r[0], time.monotonic()))
            return r
        relay.ack = ack
        waits = []   # attentes reçues (jeton, réponse) : diagnostic d'un accusé manquant
        real_wait = relay.wait

        def wait_(since, page):
            r = real_wait(since, page)
            waits.append((page, r[0], r[1].get("id")))
            return r
        relay.wait = wait_
        devs = FakeDevices(self)
        kbd, hdmi = devs.add("USB Keyboard"), devs.add("vc4-hdmi-0")
        h = xescape.Helper(run_dir, req, UID, watcher_factory=devs.factory, boot_id=lambda: boot)
        stop = threading.Event()
        t = threading.Thread(target=h.run, args=(stop,), kwargs={"poll_s": 0.05}, daemon=True)
        t.start()
        self.addCleanup(lambda: (stop.set(), t.join(3)))
        tv = "http://127.0.0.1:%d/tv" % s.web.tv_port()
        clips = tmp(self)
        cfg = {"chrome": full_chrome(), "tv": tv, "profile": tempfile.mkdtemp(prefix="otvxarm-prof", dir="/tmp"),
               "clips": {"a440.webm": self.clip(clips, "a440.webm", 440), "b660.webm": self.clip(clips, "b660.webm", 660)}}
        node = NodeDriver(self, os.path.join(PI4, "tests", "e2e_x_account_remote.js"), cfg)
        reqp = os.path.join(req, xescape.REQUEST)
        marker = os.path.join(run_dir, xescape.MARKER)
        timing = {}

        def armed():
            self.assertTrue(xescape.read_marker(run_dir, UID, boot_id=boot))
            self.assertTrue(wait(lambda: h.watcher is not None and h.watcher.ready.is_set(), 5), "aide non armée")

        def press(n_acks=1):
            """Appui court ; -> résultats des tentatives d'accusé de CET appui (toutes acceptées, aucun filet)."""
            time.sleep(xescape.BACK_MIN_INTERVAL_S + 0.1)
            n = len(calls)
            t0 = time.monotonic()
            os.write(hdmi, ev(174, 1) + ev(174, 0))
            self.assertTrue(wait(lambda: len(calls) >= n + n_acks, 3), "aucun accusé de la page : attentes=%r remote=%r"
                            % (waits[-4:], xescape.read_remote(req, UID, boot, time.monotonic(), 60)))
            if calls[n][1] != "exit":   # « exit » accusé : l'aide attend /tv (EXIT_GRACE_S), vérifié par disarmed()
                self.assertTrue(wait(lambda: h.pending is None, 1), "filet toujours armé")
            time.sleep(0.2)
            step = calls[n:]
            self.assertEqual([c[3] for c in step], [200] * n_acks, step)                 # accepté, jamais un doublon
            self.assertFalse(os.path.exists(reqp))
            timing.setdefault("press_to_ack_s", []).append(round(step[0][4] - t0, 3))
            return [c[1] for c in step]

        def state():
            node.send("STATE")
            return node.line("STATE ")

        def disarmed():
            self.assertTrue(wait(lambda: h.watcher is None and h.pending is None, 5), "aide encore armée")
            self.assertFalse(os.path.exists(marker))
            self.assertFalse(os.path.exists(reqp))

        # A. aucun compte relié : Retour court -> OpenTV, sans relance
        u = node.line("UNLINKED_READY ", timeout=90)
        self.assertEqual((u["url"], u["account"], u["remote"]), ("/x-account/", "not_configured", "on"))
        armed()
        os.write(kbd, ev(174, 1) + ev(174, 0))                                           # clavier : jamais lu
        time.sleep(0.3)
        self.assertFalse(os.path.exists(os.path.join(req, xescape.REMOTE)))
        self.assertEqual(press(), ["exit"])
        node.send("WAIT_TV")
        self.assertEqual(node.line("AT_TV ")["url"], tv)
        disarmed()

        # B. compte fictif : détail -> même post (vidéo revenue dans sa carte, toujours en lecture) -> Quitter X ? ->
        #    Rester -> Quitter X ? -> Quitter explicite (→ + OK)
        ad = a.x_account_adapter = FixtureAdapter(feed_posts=posts(tv[:-3]))
        node.send("ACCOUNT")
        d0 = node.line("DETAIL_READY ", timeout=90)
        self.assertEqual((d0["view"], d0["sel"], d0["vb"]["inDetail"], d0["vb"]["paused"]), ("detail", "m-b", True, False))
        armed()
        self.assertEqual(press(), ["back"])
        f1 = state()
        self.assertEqual((f1["url"], f1["doc"], f1["view"], f1["sel"], f1["detailOpen"]),
                         ("/x-account/", d0["doc"], "feed", "m-b", False))               # même document, même post
        self.assertEqual((f1["vb"]["inCard"], f1["vb"]["inDetail"], f1["vb"]["paused"]), (True, False, False))
        self.assertGreater(f1["vb"]["t"], d0["vb"]["t"])                                 # lecture conservée
        self.assertEqual(press(), ["confirm"])
        c1 = state()
        self.assertEqual((c1["view"], c1["focus"], c1["url"]), ("exit", "stay", "/x-account/"))   # Rester au focus
        self.assertEqual(press(), ["feed"])
        r1 = state()
        self.assertEqual((r1["view"], r1["sel"], r1["url"]), ("feed", "m-b", "/x-account/"))
        self.assertEqual(press(), ["confirm"])
        node.send("QUIT")
        self.assertEqual(node.line("AT_TV ")["url"], tv)                                  # Quitter explicite
        disarmed()
        self.assertEqual(ad.calls, [])                                                    # aucune action de compte
        self.assertEqual(r1["clicks"], 0)

        # C. appui TENU (répétitions du même appui) depuis le fil : « exit » -> OpenTV, sans relance
        node.send("OPEN")
        node.line("FEED_READY ", timeout=60)
        armed()
        time.sleep(xescape.BACK_MIN_INTERVAL_S + 0.1)
        n = len(calls)
        os.write(hdmi, ev(174, 1))
        time.sleep(xescape.HOLD_S + 0.1)
        os.write(hdmi, ev(174, 2))
        os.write(hdmi, ev(174, 2) + ev(174, 0))
        node.send("WAIT_TV")
        self.assertEqual(node.line("AT_TV ", timeout=30)["url"], tv)
        self.assertEqual([(c[1], c[3]) for c in calls[n:]], [("confirm", 200), ("exit", 200)])
        disarmed()
        time.sleep(xescape.EXIT_GRACE_S + 0.3)
        self.assertFalse(os.path.exists(reqp))

        # D. appui ANTÉRIEUR au document (rechargement, 1re attente retenue) : jamais rejoué ; « stale » : aucune relance
        node.send("OPEN")
        node.line("FEED_READY ", timeout=60)
        armed()
        node.send("STALE")
        sh = node.line("STALE_HELD ", timeout=30)
        self.assertNotEqual(sh["before"], sh["after"])
        time.sleep(xescape.BACK_MIN_INTERVAL_S + 0.1)
        n = len(calls)
        os.write(hdmi, ev(174, 1) + ev(174, 0))
        self.assertTrue(wait(lambda: os.path.exists(os.path.join(req, xescape.REMOTE))))
        time.sleep(0.3)
        node.send("RELEASE")
        self.assertTrue(wait(lambda: (xescape.read_ack(run_dir, UID, boot) or {}).get("result") == "stale", 3))
        st = state()
        self.assertEqual((st["view"], st["url"], st["doc"]), ("feed", "/x-account/", sh["after"]))   # rien fait
        self.assertTrue(wait(lambda: h.pending is None, 1))
        time.sleep(xescape.ACK_S)
        self.assertEqual(calls[n:], [])                                                  # aucune tentative d'accusé
        self.assertFalse(os.path.exists(reqp))                                           # page vivante : pas de relance

        # E. document X MASQUÉ (visibilité simulée : Chromium headless reste « visible ») : ni accusé ni action ; filet
        node.send("HIDE")
        hd = node.line("HIDDEN ", timeout=30)
        self.assertEqual((hd["visibility"], hd["view"]), ("hidden", "feed"))
        time.sleep(xescape.BACK_MIN_INTERVAL_S + 0.1)
        n = len(calls)
        os.write(hdmi, ev(174, 1) + ev(174, 0))
        self.assertTrue(wait(lambda: os.path.exists(reqp), xescape.ACK_S + 1.5))
        self.assertEqual(calls[n:], [])
        st = state()
        self.assertEqual((st["view"], st["url"], st["visibility"]), ("feed", "/x-account/", "hidden"))
        res = xescape.run_action(req, run_dir, tmp(self), keys_uid=UID, service_uid=UID,
                                 restart=lambda: (node.send("RESTART"), True)[1], boot_id=lambda: boot)
        self.assertEqual((res["action"], res["ok"]), ("restart", True))
        self.assertEqual(node.line("AT_TV ", timeout=30)["url"], tv)
        disarmed()

        # F. page FIGÉE dans le détail : aucun accusé à temps -> filet ≈ ACK_S ; au dégel, accusé tardif refusé, rien fait
        node.send("OPEN")
        node.line("FEED_READY ", timeout=60)
        armed()
        node.send("FREEZE")
        node.line("FROZEN ", timeout=30)
        time.sleep(xescape.BACK_MIN_INTERVAL_S + 0.1)
        n = len(calls)
        t0 = time.monotonic()
        os.write(hdmi, ev(174, 1) + ev(174, 0))
        self.assertTrue(wait(lambda: os.path.exists(reqp), xescape.ACK_S + 1.5))
        timing["frozen_fallback_s"] = round(time.monotonic() - t0, 2)
        self.assertGreaterEqual(timing["frozen_fallback_s"], xescape.ACK_S - 0.2)
        st = state()
        self.assertEqual((st["view"], st["url"], st["detailOpen"]), ("detail", "/x-account/", True))   # aucun pas tardif
        self.assertTrue(all(c[3] != 200 for c in calls[n:]), calls[n:])                  # accusé tardif : refusé
        res = xescape.run_action(req, run_dir, tmp(self), keys_uid=UID, service_uid=UID,
                                 restart=lambda: (node.send("RESTART"), True)[1], boot_id=lambda: boot)
        self.assertEqual(res["action"], "restart")
        self.assertEqual(node.line("AT_TV ", timeout=30)["url"], tv)
        disarmed()

        out = node.finish()
        self.assertEqual(node.leftovers(), [])
        self.assertEqual(out["pageErrors"], [])
        self.assertEqual(out["offLoopback"], [])
        self.assertEqual(out["escapes"], [])                                             # aucune touche Retour/Échap DOM
        self.assertEqual(ad.calls, [])
        timing["late_acks"] = [c[3] for c in calls[n:]]
        print("\n[x-account remote e2e] %s" % json.dumps(timing))


if __name__ == "__main__":
    unittest.main()
