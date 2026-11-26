"""X TV — Retour Samsung COURT dans X (KEY_EXIT 174 -> navigation dans X, plus une relance du kiosque à chaque appui).

Cause terrain : Chromium/Wayland ne livre jamais KEY_EXIT à la page ; l'aide opentv-x-escape transformait CHAQUE appui
en `systemctl restart opentv-kiosk.service`, donc un Retour depuis un post ou une fenêtre quittait X. Contrat vérifié :
- aide (opentv-keys, sans réseau) : appui -> événement `remote` « back » (id aléatoire, horloge monotone, boot) ; tenue
  ≥ HOLD_S prouvée par une répétition/relâché du MÊME appui -> « exit » ; accusé de la page attendu ACK_S, sinon la
  relance bornée historique (filet) ; « exit » sans retour à /tv dans EXIT_GRACE_S -> relance ; OPENTV_X_BACK=0 =
  ancien contrat ;
- opentv.service : attente bornée (portes TV + Origin de l'extension, champs fermés), événement livré ≤ DELIVER_S après
  l'appui et jamais deux fois après accusé ; accusé écrit dans son dossier d'exécution (lu par l'aide, O_PATH) ;
- extension : xremote.js décide SANS clic ni touche simulée (page précédente, fil, focus sur Fermer, bandeau puis
  OpenTV au fil, OpenTV en connexion/sans fil) et accuse AVANT d'agir ; background.js relaie des champs fermés.
"""
import json
import os
import shutil
import stat
import subprocess
import tempfile
import threading
import time
import unittest
from unittest import mock

from tests._common import PI4
from tests.test_service import make_app, Servers
from tests.test_x_escape import FakeDevices, FakeWatcher, NodeDriver, Clock, ev, tmp, wait, read, UID
from opentv_pi import config, xcontext, xescape

EXT = os.path.join(PI4, "x-tv-extension")
NODE = shutil.which("node")
HARNESS = os.path.join(PI4, "tests", "x_return_harness.js")
B = "0badc0de-0000-4000-8000-000000000001"


def remote_doc(d):
    p = os.path.join(d, xescape.REMOTE)
    return json.loads(read(p)) if os.path.exists(p) else None


class TestReturnDecoder(unittest.TestCase):
    def test_exit_press_repeat_release_only_classes_otherwise(self):
        d = xescape.ReturnDecoder()
        data = ev(174, 1) + ev(174, 2) + ev(174, 0) + ev(103, 1) + ev(103, 2) + ev(28, 1) + ev(28, 0) + ev(30, 1) + \
            ev(174, 1, typ=4) + ev(174, 3)
        self.assertEqual(d.feed(data), ["exit", "exit_repeat", "exit_up", "move", "ok"])
        self.assertIsInstance(d, xescape.NavClassDecoder)
        # décodeurs historiques inchangés (ancien contrat)
        self.assertEqual(xescape.NavClassDecoder().feed(ev(174, 2) + ev(174, 0)), [])


class TestHelperBack(unittest.TestCase):
    def setUp(self):
        self.rdir, self.req = tmp(self), tmp(self)
        FakeWatcher.instances = []
        self.clock = Clock()
        self.events = []
        self.n = 0

        def rid():
            self.n += 1
            return "%016x" % self.n
        self.h = xescape.Helper(self.rdir, self.req, UID, watcher_factory=FakeWatcher, mono=self.clock,
                                log=lambda e, **f: self.events.append((e, f)), boot_id=lambda: "b", rid=rid)
        xescape.set_marker(self.rdir, True, boot_id="b")
        self.h.tick()
        self.key = FakeWatcher.instances[0].on_key

    def restart(self):
        return os.path.exists(os.path.join(self.req, xescape.REQUEST))

    def later(self, s):
        self.clock.t += s
        self.h.tick()

    def test_armed_with_return_decoder(self):
        self.assertIs(FakeWatcher.instances[0].kw["decoder_factory"], xescape.ReturnDecoder)

    def test_short_press_posts_back_event_never_restarts_when_acked(self):
        self.key("exit")
        self.key("exit_up")
        doc = remote_doc(self.req)
        self.assertEqual(doc, {"v": 1, "op": "back", "id": "0000000000000001", "t": 100.0, "boot_id": "b"})
        self.assertEqual(os.stat(os.path.join(self.req, xescape.REMOTE)).st_mode & 0o777, 0o644)
        self.assertFalse(self.restart())                                    # plus jamais une relance par appui
        self.assertTrue(xescape.write_ack(self.rdir, "0000000000000001", "back", "b"))
        self.later(0.5)
        self.assertIsNone(self.h.pending)
        self.later(xescape.ACK_S * 3)
        self.assertFalse(self.restart())
        self.assertTrue(all(set(f) <= {"reason"} for _, f in self.events))  # aucun code de touche journalisé

    def test_unacked_back_falls_back_to_bounded_restart(self):
        self.key("exit")
        self.later(xescape.ACK_S - 0.01)
        self.assertFalse(self.restart())
        self.later(0.02)
        self.assertEqual(read(os.path.join(self.req, xescape.REQUEST)), xescape.REQUEST_BODY)
        self.assertIn(("x_escape_fallback", {"reason": "unacked"}), self.events)

    def test_wrong_or_foreign_ack_does_not_cancel_fallback(self):
        self.key("exit")
        xescape.write_ack(self.rdir, "00000000000000ff", "back", "b")        # autre appui
        self.later(0.5)
        self.assertIsNotNone(self.h.pending)
        xescape.write_ack(self.rdir, "0000000000000001", "back", "other-boot")
        self.later(xescape.ACK_S)
        self.assertTrue(self.restart())

    def test_burst_never_postpones_the_fallback(self):
        for _ in range(5):
            self.key("exit")
            self.key("exit_up")
            self.clock.t += 0.5
        self.assertEqual(remote_doc(self.req)["id"], "0000000000000005")
        self.assertAlmostEqual(self.h.pending["deadline"], 100.0 + xescape.ACK_S)
        self.later(0.6)                                                      # 103.1 > 100 + ACK_S
        self.assertTrue(self.restart())

    def test_latest_ack_clears_a_burst(self):
        self.key("exit")
        self.clock.t += 0.4
        self.key("exit")
        xescape.write_ack(self.rdir, "0000000000000002", "back", "b")
        self.later(0.1)
        self.assertIsNone(self.h.pending)
        self.later(10)
        self.assertFalse(self.restart())

    def test_debounce(self):
        self.key("exit")
        self.clock.t += xescape.BACK_MIN_INTERVAL_S / 2
        self.key("exit")
        self.assertEqual(self.n, 1)
        self.clock.t += xescape.BACK_MIN_INTERVAL_S
        self.key("exit")
        self.assertEqual(self.n, 2)

    def test_hold_by_repeat_sends_exit_once_then_restart_if_still_x(self):
        self.key("exit")
        self.clock.t += xescape.HOLD_S / 2
        self.key("exit_repeat")
        self.assertEqual(remote_doc(self.req)["op"], "back")                 # trop court : rien de plus
        self.clock.t += xescape.HOLD_S / 2
        self.key("exit_repeat")
        self.assertEqual(remote_doc(self.req)["op"], "exit")
        self.key("exit_repeat")
        self.key("exit_up")
        self.assertEqual(self.n, 2)                                          # une seule sortie par appui
        self.later(xescape.EXIT_GRACE_S - 0.01)
        self.assertFalse(self.restart())
        self.key("exit")                                                     # appui court pendant la sortie : son filet reste
        self.later(0.02)
        self.assertTrue(self.restart())
        self.assertIn(("x_escape_fallback", {"reason": "still_x"}), self.events)

    def test_hold_by_late_release_without_repeat(self):
        self.key("exit")
        self.clock.t += xescape.HOLD_S + 0.1
        self.key("exit_up")
        self.assertEqual(remote_doc(self.req)["op"], "exit")

    def test_release_or_repeat_without_press_is_not_a_hold(self):
        self.clock.t += 10
        self.key("exit_repeat")
        self.key("exit_up")
        self.assertIsNone(remote_doc(self.req))

    def test_exit_returns_to_tv_no_restart(self):
        self.key("exit")
        self.clock.t += xescape.HOLD_S
        self.key("exit_repeat")
        xescape.set_marker(self.rdir, False)                                 # /tv chargée (goTv de l'extension)
        self.later(xescape.EXIT_GRACE_S * 2)
        self.assertFalse(self.restart())
        self.assertIsNone(self.h.pending)

    def test_page_alive_but_nothing_done_never_restarts(self):
        for result in ("stale", "busy"):                                     # service : appui antérieur ; page : traversée
            with self.subTest(result=result):
                self.clock.t += 1
                self.key("exit")
                self.key("exit_up")
                xescape.write_ack(self.rdir, "%016x" % self.n, result, "b")
                self.later(0.1)
                self.assertIsNone(self.h.pending)
                self.later(xescape.ACK_S * 2)
                self.assertFalse(self.restart())

    def test_page_exit_decision_waits_for_tv(self):
        self.key("exit")
        xescape.write_ack(self.rdir, "0000000000000001", "exit", "b")      # 2e Retour au fil : OpenTV
        self.later(0.1)
        self.assertEqual(self.h.pending["op"], "exit")
        self.later(xescape.EXIT_GRACE_S)
        self.assertTrue(self.restart())                                      # goTv raté : filet

    def test_back_on_tv_never_acts(self):
        xescape.set_marker(self.rdir, False)
        self.key("exit")
        self.assertIsNone(remote_doc(self.req))
        self.later(10)
        self.assertFalse(self.restart())

    def test_event_write_failure_restarts_immediately(self):
        with mock.patch.object(xescape, "write_remote", return_value=False):
            self.key("exit")
        self.assertTrue(self.restart())
        self.assertIn(("x_escape_remote_failed", {}), self.events)

    def test_legacy_flag(self):
        self.assertTrue(config.Config(dict(os.environ)).x_back if "OPENTV_X_BACK" not in os.environ else True)
        self.assertFalse(config.Config({"OPENTV_X_BACK": "0"}).x_back)
        self.assertEqual(config.DEFAULTS["OPENTV_X_BACK"], "1")
        with open(os.path.join(PI4, "opentv-pi.env.example"), encoding="utf-8") as f:
            self.assertIn("#OPENTV_X_BACK=1", f.read())


class TestBridgeFiles(unittest.TestCase):
    def setUp(self):
        self.req, self.rundir = tmp(self), tmp(self)

    def put(self, doc, name=xescape.REMOTE, d=None):
        with open(os.path.join(d or self.req, name), "w") as f:
            f.write(doc if isinstance(doc, str) else json.dumps(doc))

    def test_read_remote_closed_and_fresh(self):
        good = {"v": 1, "op": "back", "id": "0123456789abcdef", "t": 50.0, "boot_id": B}
        self.put(good)
        self.assertEqual(xescape.read_remote(self.req, UID, B, 50.5, 1.5),
                         {"id": "0123456789abcdef", "op": "back", "t": 50.0})
        self.assertIsNotNone(xescape.read_remote(self.req, UID, B, 49.99, 1.5))   # lecture immédiate (tolérance)
        for now in (49.9, 51.6):                                             # futur, trop vieux
            self.assertIsNone(xescape.read_remote(self.req, UID, B, now, 1.5))
        self.assertIsNone(xescape.read_remote(self.req, UID + 1, B, 50.5, 1.5))   # propriétaire
        self.assertIsNone(xescape.read_remote(self.req, None, B, 50.5, 1.5))      # compte de l'aide inconnu
        self.assertIsNone(xescape.read_remote(self.req, UID, "autre", 50.5, 1.5))
        self.assertIsNone(xescape.read_remote(self.req, UID, "", 50.5, 1.5))
        for bad in (dict(good, url="https://x.com"), dict(good, op="home"), dict(good, id="0123456789ABCDEF"),
                    dict(good, id="../../etc"), dict(good, t=True), dict(good, t="50"), dict(good, v=2), [good], "{"):
            with self.subTest(bad=bad):
                self.put(bad)
                self.assertIsNone(xescape.read_remote(self.req, UID, B, 50.5, 1.5))
        os.unlink(os.path.join(self.req, xescape.REMOTE))
        other = tmp(self)
        self.put(good, d=other)
        os.symlink(os.path.join(other, xescape.REMOTE), os.path.join(self.req, xescape.REMOTE))
        self.assertIsNone(xescape.read_remote(self.req, UID, B, 50.5, 1.5))      # lien : jamais suivi

    def test_ack_round_trip_and_hardening(self):
        self.assertTrue(xescape.write_ack(self.rundir, "0123456789abcdef", "feed", B))
        p = os.path.join(self.rundir, xescape.REMOTE_ACK)
        self.assertEqual(os.stat(p).st_mode & 0o777, 0o644)
        self.assertEqual(xescape.read_ack(self.rundir, UID, B), {"id": "0123456789abcdef", "result": "feed"})
        self.assertIsNone(xescape.read_ack(self.rundir, UID + 1, B))
        self.assertIsNone(xescape.read_ack(self.rundir, UID, "x"))
        self.put({"v": 1, "id": "0123456789abcdef", "result": "click", "boot_id": B}, xescape.REMOTE_ACK, self.rundir)
        self.assertIsNone(xescape.read_ack(self.rundir, UID, B))
        self.assertFalse(xescape.write_ack(os.path.join(self.rundir, "absent"), "0123456789abcdef", "back", B))


class TestRelay(unittest.TestCase):
    P1, P2 = "00000000000000e1", "00000000000000e2"

    def setUp(self):
        self.req, self.rundir = tmp(self), tmp(self)
        self.t = [100.0]
        self.r = xescape.RemoteRelay(self.req, self.rundir, UID, B, mono=lambda: self.t[0],
                                     sleep=lambda s: self.t.__setitem__(0, self.t[0] + s), wait_s=0.5)

    def press(self, rid, op="back", at=None):
        xescape.write_remote(self.req, op, rid, self.t[0] if at is None else at, B)

    def ack_file(self):
        return xescape.read_ack(self.rundir, UID, B)

    def test_wait_delivers_fresh_unacked_once(self):
        self.assertEqual(self.r.wait(None, self.P1), (200, {"ok": True, "id": None, "op": None}))   # naissance de P1
        self.t[0] += 1
        self.press("00000000000000a1")
        self.assertEqual(self.r.wait(None, self.P1), (200, {"ok": True, "id": "00000000000000a1", "op": "back"}))
        self.assertEqual(self.r.wait("00000000000000a1", self.P1)[1]["id"], None)   # déjà reçu par ce document
        self.assertEqual(self.r.ack("00000000000000a1", "back", self.P1), (200, {"ok": True}))
        self.assertEqual(self.ack_file(), {"id": "00000000000000a1", "result": "back"})
        self.assertEqual(self.r.wait(None, self.P1)[1]["id"], None)                 # jamais rejoué après accusé
        self.assertLess(xescape.DELIVER_S, 2.0)
        self.press("00000000000000a2", at=self.t[0] - 2.0)                         # âge littéral (mutant d'âge : tué)
        self.assertEqual(self.r.wait(None, self.P1)[1]["id"], None)

    def test_press_before_document_never_replayed_and_marked_stale(self):
        self.r.wait(None, self.P1)
        self.t[0] += 1
        self.press("00000000000000b1")                                             # P1 visible au moment de l'appui
        self.assertEqual(self.r.wait(None, self.P1)[1]["id"], "00000000000000b1")
        self.t[0] += 0.2                                                           # P1 remplacé AVANT d'accuser
        self.assertEqual(self.r.wait(None, self.P2)[1]["id"], None)                # P2 né après : jamais livré
        self.assertEqual(self.ack_file(), {"id": "00000000000000b1", "result": "stale"})   # page vivante : pas de relance
        self.assertEqual(self.r.ack("00000000000000b1", "back", self.P1), (409, {"ok": False, "error": "duplicate"}))
        self.t[0] += 0.1
        self.press("00000000000000b2")                                             # appui pendant la vie de P2
        self.assertEqual(self.r.wait(None, self.P2)[1]["id"], "00000000000000b2")

    def test_single_decision_per_press(self):
        for p in (self.P1, self.P2):
            self.r.wait(None, p)
        self.t[0] += 1
        self.press("00000000000000c0")
        self.assertEqual(self.r.wait(None, self.P1)[1]["id"], "00000000000000c0")
        self.assertEqual(self.r.wait(None, self.P2)[1]["id"], "00000000000000c0")   # deux documents vivants
        self.assertEqual(self.r.ack("00000000000000c0", "back", self.P2)[0], 200)
        self.assertEqual(self.r.ack("00000000000000c0", "back", self.P1), (409, {"ok": False, "error": "duplicate"}))
        self.assertEqual(self.r.ack("00000000000000c0", "back", self.P2)[1]["error"], "duplicate")   # rejeu
        self.assertEqual(self.r.ack("00000000000000c0", "back", "00000000000000ee")[1]["error"], "not_delivered")

    def test_ack_must_match_current_event_and_receiver(self):
        self.r.wait(None, self.P1)
        self.t[0] += 1
        self.assertEqual(self.r.ack("00000000000000c1", "back", self.P1)[0], 409)
        self.press("00000000000000c2", op="exit")
        self.assertEqual(self.r.ack("00000000000000c2", "exit", self.P1)[1]["error"], "not_delivered")
        self.assertEqual(self.r.wait(None, self.P1)[1]["op"], "exit")
        self.assertEqual(self.r.ack("00000000000000c1", "back", self.P1)[0], 409)
        self.assertEqual(self.r.ack("00000000000000c2", "back", self.P1)[0], 409)  # tenue : seule « exit » s'accuse
        self.assertEqual(self.r.ack("00000000000000c2", "exit", self.P1)[0], 200)
        self.assertFalse(os.path.exists(os.path.join(self.req, xescape.REQUEST)))   # le relais n'agit jamais

    def test_pages_bounded(self):
        for i in range(xescape.REMOTE_PAGES_MAX + 5):
            self.r.wait(None, "%016x" % i)
        self.assertEqual(len(self.r.pages), xescape.REMOTE_PAGES_MAX)

    def test_waiters_bounded(self):
        r = xescape.RemoteRelay(self.req, self.rundir, UID, B, wait_s=0.4)
        out = []
        ts = [threading.Thread(target=lambda i=i: out.append(r.wait(None, "%016x" % i)[0]))
              for i in range(xescape.REMOTE_WAITERS_MAX)]
        for t in ts:
            t.start()
        self.assertTrue(wait(lambda: r.waiters == xescape.REMOTE_WAITERS_MAX))
        self.assertEqual(r.wait(None, self.P1)[0], 429)
        for t in ts:
            t.join(3)
        self.assertEqual(out, [200] * xescape.REMOTE_WAITERS_MAX)
        self.assertEqual(r.waiters, 0)

    def test_default_relay_unknown_keys_account_never_delivers(self):
        app = mock.Mock(spec=["cfg", "boot_id"])
        app.cfg.player_keys_user, app.cfg.run_dir, app.boot_id = "opentv-absent-zz", self.rundir, B
        r = xescape._relay(app)
        self.assertIsNone(r.keys_uid)
        self.assertEqual(r.request_dir, xescape.REQUEST_DIR)
        self.assertIs(xescape._relay(app), r)


class TestRoutes(unittest.TestCase):
    def setUp(self):
        self.a = make_app(self)
        self.s = Servers(self, self.a)
        self.req = tmp(self)
        self.a.x_remote = xescape.RemoteRelay(self.req, self.a.cfg.run_dir, UID, self.a.boot_id, wait_s=0.3)

    def post(self, path, body, origin=xcontext.EXTENSION_ORIGIN, key=True, ctype="application/json", extra=None):
        h = {"Content-Type": ctype}
        if key:
            h["X-OpenTV-TV"] = self.a.tv_key
        if origin:
            h["Origin"] = origin
        h.update(extra or {})
        r = self.s.req("POST", path, body=body if isinstance(body, str) else json.dumps(body), headers=h)
        return r[0], (json.loads(r[2]) if r[2].startswith("{") else r[2])

    PG = "00000000000000f1"

    def test_wait_and_ack_through_real_service(self):
        W = {"since": None, "page": self.PG}
        self.assertEqual(self.post(xescape.REMOTE_PATH, W), (200, {"ok": True, "id": None, "op": None}))
        xescape.write_remote(self.req, "back", "00000000000000d1", time.monotonic(), self.a.boot_id)
        self.assertEqual(self.post(xescape.REMOTE_PATH, W), (200, {"ok": True, "id": "00000000000000d1", "op": "back"}))
        A = {"id": "00000000000000d1", "result": "back", "page": self.PG}
        self.assertEqual(self.post(xescape.REMOTE_ACK_PATH, A), (200, {"ok": True}))
        self.assertEqual(self.post(xescape.REMOTE_ACK_PATH, A), (409, {"ok": False, "error": "duplicate"}))
        self.assertEqual(xescape.read_ack(self.a.cfg.run_dir, UID, self.a.boot_id)["result"], "back")

    def test_gates(self):
        P, A, W = xescape.REMOTE_PATH, xescape.REMOTE_ACK_PATH, {"since": None, "page": self.PG}
        self.assertEqual(self.post(P, W, key=False)[0], 403)
        self.assertEqual(self.post(P, W, origin=None)[0], 403)
        self.assertEqual(self.post(P, W, origin="https://x.com")[0], 403)
        self.assertEqual(self.post(P, W, extra={"Referer": "https://x.com/home"})[0], 403)
        self.assertEqual(self.post(P, W, ctype="text/plain")[0], 415)
        self.assertEqual(self.post(P, dict(W, url="https://x.com/home"))[0], 400)
        self.assertEqual(self.post(P, {"since": None})[0], 400)                           # jeton de document requis
        self.assertEqual(self.post(P, {"since": None, "page": "../x"})[0], 400)
        self.assertEqual(self.post(P, dict(W, since="../x"))[0], 400)
        self.assertEqual(self.post(P, dict(W, pad="x" * 400))[0], 413)
        ok = {"id": "00000000000000d1", "result": "back", "page": self.PG}
        for bad in (dict(ok, result="click"), dict(ok, result="stale"), dict(ok, text="t"), {"id": ok["id"], "result": "back"}):
            with self.subTest(bad=bad):
                self.assertEqual(self.post(A, bad)[0], 400)
        self.assertEqual(self.post(A, ok)[0], 409)                                        # aucun appui
        self.assertFalse(os.path.exists(os.path.join(self.a.cfg.run_dir, xescape.REMOTE_ACK)))

    def test_opt_out(self):
        a = make_app(self, OPENTV_X_TV="0")
        s = Servers(self, a)
        r = s.req("POST", xescape.REMOTE_PATH, body=json.dumps({"since": None, "page": self.PG}),
                  headers={"Content-Type": "application/json", "X-OpenTV-TV": a.tv_key,
                           "Origin": xcontext.EXTENSION_ORIGIN})
        self.assertEqual(r[0], 404)


class TestPhysicalChain(unittest.TestCase):
    """Bout en bout hors navigateur : octets evdev KEY_EXIT (174) sur un périphérique vc4-hdmi simulé -> VRAI KeyWatcher
    -> VRAIE aide -> fichier -> VRAI service HTTP (portes TV) -> client « extension » (Origin de l'extension) -> accusé
    -> l'aide annule son filet. Sans accusé : relance bornée. Tenue : « exit », puis filet si X reste ouvert."""

    def setUp(self):
        self.a = make_app(self)
        self.s = Servers(self, self.a)
        self.rundir, self.req = self.a.cfg.run_dir, tmp(self)
        self.a.x_remote = xescape.RemoteRelay(self.req, self.rundir, UID, self.a.boot_id, wait_s=1.0)
        xescape.set_marker(self.rundir, True, boot_id=self.a.boot_id)
        self.devs = FakeDevices(self)
        self.kbd = self.devs.add("USB Keyboard")
        self.hdmi = self.devs.add("vc4-hdmi-0")
        self.h = xescape.Helper(self.rundir, self.req, UID, watcher_factory=self.devs.factory,
                                boot_id=lambda: self.a.boot_id, min_interval_s=0.0, exit_grace_s=1.0)
        stop = threading.Event()
        t = threading.Thread(target=self.h.run, args=(stop,), kwargs={"poll_s": 0.05}, daemon=True)
        t.start()
        self.addCleanup(lambda: (stop.set(), t.join(3)))
        self.assertTrue(wait(lambda: self.h.watcher is not None and self.h.watcher.ready.is_set()))
        self.reqp = os.path.join(self.req, xescape.REQUEST)
        self.assertEqual(self.client()["id"], None)                          # le document attend AVANT les appuis

    PG = "00000000000000f2"

    def client(self, since=None):
        h = {"Content-Type": "application/json", "X-OpenTV-TV": self.a.tv_key, "Origin": xcontext.EXTENSION_ORIGIN}
        r = self.s.req("POST", xescape.REMOTE_PATH, body=json.dumps({"since": since, "page": self.PG}), headers=h)
        return json.loads(r[2])

    def ack(self, rid, result):
        h = {"Content-Type": "application/json", "X-OpenTV-TV": self.a.tv_key, "Origin": xcontext.EXTENSION_ORIGIN}
        body = json.dumps({"id": rid, "result": result, "page": self.PG})
        return self.s.req("POST", xescape.REMOTE_ACK_PATH, body=body, headers=h)[0]

    def test_short_press_reaches_page_and_stays_in_x(self):
        os.write(self.kbd, ev(174, 1))                                       # clavier : jamais lu
        self.assertEqual(self.client()["id"], None)
        t0 = time.monotonic()
        got = []
        th = threading.Thread(target=lambda: got.append(self.client()))
        th.start()
        time.sleep(0.1)
        os.write(self.hdmi, ev(174, 1) + ev(174, 0))                         # Retour Samsung, appui court
        th.join(5)
        self.assertEqual(got[0]["op"], "back")
        self.assertLess(time.monotonic() - t0, 1.5)
        self.assertEqual(self.ack(got[0]["id"], "back"), 200)
        time.sleep(xescape.ACK_S + 0.4)
        self.assertFalse(os.path.exists(self.reqp))                          # resté dans X : aucune relance
        self.assertIsNone(self.h.pending)

    def test_press_before_new_document_is_stale_not_replayed_no_restart(self):
        os.write(self.hdmi, ev(174, 1) + ev(174, 0))                         # appui pendant le chargement d'un document
        self.assertTrue(wait(lambda: os.path.exists(os.path.join(self.req, xescape.REMOTE))))
        h = {"Content-Type": "application/json", "X-OpenTV-TV": self.a.tv_key, "Origin": xcontext.EXTENSION_ORIGIN}
        r = self.s.req("POST", xescape.REMOTE_PATH, body=json.dumps({"since": None, "page": "00000000000000f3"}),
                       headers=h)
        self.assertEqual(json.loads(r[2])["id"], None)                       # jamais rejoué au nouveau document
        time.sleep(xescape.ACK_S + 0.4)
        self.assertFalse(os.path.exists(self.reqp))                          # page vivante (« stale ») : pas de relance
        self.assertIsNone(self.h.pending)

    def test_page_silent_device_safety_restart(self):
        os.write(self.hdmi, ev(174, 1) + ev(174, 0))
        self.assertTrue(wait(lambda: os.path.exists(os.path.join(self.req, xescape.REMOTE))))
        self.assertFalse(os.path.exists(self.reqp))
        self.assertTrue(wait(lambda: os.path.exists(self.reqp), xescape.ACK_S + 1.0))
        r = xescape.run_action(self.req, self.rundir, tmp(self), keys_uid=UID, service_uid=UID,
                               restart=lambda: True, boot_id=lambda: self.a.boot_id)
        self.assertEqual(r["action"], "restart")                             # filet root inchangé

    def test_hold_exits(self):
        os.write(self.hdmi, ev(174, 1))
        b = self.client()
        self.assertEqual(b["op"], "back")
        self.assertEqual(self.ack(b["id"], "back"), 200)                     # la page recule d'un pas
        time.sleep(xescape.HOLD_S + 0.05)
        os.write(self.hdmi, ev(174, 2))                                      # répétition du MÊME appui
        e = self.client(since=b["id"])
        self.assertEqual(e["op"], "exit")
        self.assertEqual(self.ack(e["id"], "exit"), 200)
        os.write(self.hdmi, ev(174, 0))
        self.assertTrue(wait(lambda: os.path.exists(self.reqp), 2.5))        # X toujours ouvert : relance
        os.unlink(self.reqp)
        xescape.set_marker(self.rundir, False)                                  # /tv
        self.assertTrue(wait(lambda: self.h.watcher is None))
        os.write(self.hdmi, ev(174, 1))
        time.sleep(0.3)
        self.assertFalse(os.path.exists(self.reqp))


@unittest.skipUnless(NODE, "node absent")
class TestExtensionHarness(unittest.TestCase):
    def run_h(self, src=None):
        argv = [NODE, HARNESS, EXT] + ([src] if src else [])
        p = subprocess.run(argv, capture_output=True, text=True, timeout=60)
        try:
            return json.loads(p.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            return {"stderr": p.stderr[-2000:]}

    def check(self, o):
        pb = o["post_back"]
        self.assertEqual(pb["acks"], ["back"])
        self.assertEqual(pb["order"], ["msg:xremote_ack:back", "traverse:k0"])   # accusé accepté AVANT l'action
        self.assertEqual((pb["path"], pb["homes"], pb["assigned"], pb["assigned_after"]), ("/home", 0, [], []))
        self.assertEqual(pb["since"], [None, "0000000000000001"])
        self.assertEqual(len(pb["pages"]), 1)                                    # un jeton par document
        self.assertRegex(pb["pages"][0], r"^[0-9a-f]{16}$")
        for k, v in o["prev_guard"].items():                                     # jamais hors d'X ni vers la connexion
            self.assertEqual(v, {"acks": ["feed"], "acts": ["assign:/home"]}, k)
        self.assertEqual(o["traverse_reject"]["acts"], ["traverse:k0", "assign:/home"])
        th = o["traverse_hang"]
        self.assertEqual(th["mid"], {"acks": ["back", "busy"], "acts": ["traverse:k0"]})   # jamais deux reculs
        self.assertEqual(th["acts"], ["traverse:k0", "assign:/home"])
        self.assertEqual(o["transition_busy"], {"acks": ["busy"], "acts": []})
        self.assertEqual(o["post_no_history"], {"acks": ["feed"], "acts": ["assign:/home"]})
        hc = o["home_confirm"]
        self.assertEqual(hc["first"], {"acks": ["confirm"], "homes": 0, "hint": "Retour encore : OpenTV"})
        self.assertEqual(hc["second"], {"acks": ["confirm", "exit"], "homes": 1})
        self.assertEqual(hc["late"], {"acks": ["confirm", "confirm"], "homes": 0, "hintGone": None})
        self.assertEqual(hc["new_entry"], {"acks": ["confirm", "confirm"], "homes": 0})
        for k in ("home_nofeed", "landing", "login", "onboarding"):
            self.assertEqual(o[k], {"acks": ["exit"], "homes": 1, "acts": []}, k)
        self.assertEqual(o["dialog_routed"], {"acks": ["back"], "acts": ["traverse:k0"], "path": "/home"})
        du = o["dialog_unrouted"]
        self.assertEqual(du["first"], {"acks": ["modal"], "focused": 1, "clicks": 0,
                                       "hint": "OK : fermer la fenêtre · Retour encore : OpenTV", "active": True, "acts": []})
        self.assertEqual(du["second"], {"acks": ["modal", "exit"], "homes": 1, "clicks": 0, "dispatched": 0, "acts": []})
        self.assertEqual(o["dialog_noclose"], {"acks": ["confirm"], "hint": "Retour encore : OpenTV", "homes": 0})
        self.assertEqual(o["hold_exit"], {"acks": ["exit"], "homes": 1, "acts": []})
        ag = o["ack_gate"]
        for k in ("refused", "silent", "late"):
            self.assertEqual(ag[k], {"acks": ["back"], "acts": [], "homes": 0}, k)
        self.assertEqual(ag["exit_refused"], {"homes": 0})
        self.assertEqual(ag["moved"], {"acks": ["back"], "acts": []})
        self.assertEqual(o["hidden"], {"w0": 0, "w1": 1, "acks": [], "acts": [], "after": 0, "resumed": 1})
        self.assertEqual(o["dedupe"], {"acks": ["back"], "traverses": ["traverse:k0"]})
        self.assertEqual(o["retry"], {"n0": 0, "n1": 0, "n2": 1, "after_idle": 1})

    def test_real_xremote_and_background_relay(self):
        o = self.run_h()
        self.assertNotIn("stderr", o, o)
        self.check(o)
        bg = o["background"]
        P = "0000000000000063"
        self.assertEqual(bg["wait"], {"ok": True, "id": "0000000000000014", "op": "back"})
        self.assertEqual(bg["wait_req"], {"url": "http://127.0.0.1:8099/api/tv/x/remote", "method": "POST",
                                          "headers": {"Content-Type": "application/json", "X-OpenTV-TV": "k" * 40},
                                          "body": {"since": None, "page": P}, "credentials": "omit", "redirect": "error"})
        self.assertEqual(bg["wait_since"], {"since": "0000000000000013", "page": P})   # champ en trop jamais relayé
        self.assertEqual(bg["wait_bad_since"], {"since": None, "page": P})
        self.assertEqual(bg["wait_bad_id"], {"ok": True, "id": None, "op": None})
        self.assertEqual(bg["ack_req"]["url"], "http://127.0.0.1:8099/api/tv/x/remote/ack")
        self.assertEqual(bg["ack_req"]["body"], {"id": "0000000000000014", "result": "back", "page": P})
        self.assertEqual(bg["ack_dup"], {"ok": False})                            # 409 doublon : la page n'agit pas
        self.assertEqual((bg["refused"], bg["refused_fetches"]), ([{"ok": False}] * 5, 0))
        self.assertEqual((bg["tv_sender"], bg["sub_frame"], bg["other_ext"]), ("sync:false",) * 3)
        self.assertEqual((bg["hidden_tab"], bg["hidden_ack"], bg["no_tab"], bg["foreign_fetches"]),
                         ({"ok": False}, {"ok": False}, {"ok": False}, 0))       # onglet caché : jamais relayé
        self.assertEqual((bg["stale_key"], bg["key_after_stale"], bg["no_key"]), ({"ok": False}, True, {"ok": False}))

    def test_mutants_fail(self):
        src = read(os.path.join(EXT, "xremote.js"))
        mutants = {
            "home_exits_at_once": ('if (p === "/home") { return s.feed && !s.confirm ? "confirm" : "exit"; }',
                                   'if (p === "/home") { return "exit"; }'),
            "post_exits": ('return s.canBack ? "back" : "feed";', 'return "exit";'),
            "unrouted_dialog_uses_history": ("return s.routed && s.canBack ?", "return s.canBack ?"),
            "routed_dialog_never_back": ("return s.routed && s.canBack ?", "return false ?"),
            "act_without_accepted_ack": ("if (chrome.runtime.lastError || !r || r.ok !== true) { return; }",
                                         "void chrome.runtime.lastError;"),
            "act_when_late_or_moved": ("if (performance.now() - t0 > ACK_ACT_MS || !live() || location.href !== href || "
                                       "entryKey() !== key) { return; }", ""),
            "no_busy": ("if (s.busy) { return \"busy\"; }", ""),
            "no_failsafe": ('if (entryKey() === key && live()) { location.assign("/home"); }', ""),
            "prev_any_host": ('if (!u || u.protocol !== "https:" || u.hostname !== location.hostname) { return null; }',
                              "if (!u) { return null; }"),
            "hidden_waits": ("if (waiting || !live()) { return; }", "if (waiting) { return; }"),
            "hidden_acks": ("if (!live()) { return; }   // onglet caché", "if (false) { return; }   // onglet caché"),
            "no_dedupe": ("r.id !== since && ", ""),
            "modal_never_confirms": ('confirm = d === "confirm" || d === "modal"', 'confirm = d === "confirm"'),
            "confirm_any_entry": ("confirm: confirm.key === key && ", "confirm: "),
        }
        d = tmp(self)
        for name, (a, b) in mutants.items():
            with self.subTest(mutant=name):
                self.assertEqual(src.count(a), 1, name)
                p = os.path.join(d, name + ".js")
                with open(p, "w", encoding="utf-8") as f:
                    f.write(src.replace(a, b))
                o = self.run_h(p)
                with self.assertRaises(AssertionError):
                    self.check(o)


class TestStaticContract(unittest.TestCase):
    def test_manifest_install_and_no_dangerous_api(self):
        m = json.loads(read(os.path.join(EXT, "manifest.json")))
        xr = [c for c in m["content_scripts"] if "xremote.js" in c["js"]]
        self.assertEqual(xr, [{"matches": ["https://x.com/*", "https://twitter.com/*"], "js": ["xremote.js"],
                               "run_at": "document_start", "all_frames": False}])
        self.assertEqual(m["permissions"], ["storage"])
        self.assertIn(" xremote.js; do", read(os.path.join(PI4, "install.sh")))
        src = read(os.path.join(EXT, "xremote.js"))
        for bad in (".click(", "dispatchEvent", "KeyboardEvent", "innerHTML", "document.cookie", "chrome.cookies",
                    "fetch(", "XMLHttpRequest", "localStorage", "chrome.tabs", "textContent =  ", "tweetText", "eval(",
                    "new Function", "postMessage"):
            self.assertNotIn(bad, src, bad)
        self.assertEqual(src.count("textContent = "), 1)                     # bandeau seulement, jamais lu ailleurs
        self.assertNotIn(".textContent;", src)

    def test_units_unchanged_privileges(self):
        h = read(os.path.join(PI4, "systemd", "opentv-x-escape.service"))
        for want in ("PrivateNetwork=yes", "RestrictAddressFamilies=AF_UNIX", "DeviceAllow=char-input r",
                     "CapabilityBoundingSet=\n", "User=opentv-keys", "RuntimeDirectoryMode=0755"):
            self.assertIn(want, h)
        self.assertNotIn("x-escape", read(os.path.join(PI4, "systemd", "opentv-kiosk.service")))
        self.assertNotIn("input", read(os.path.join(PI4, "bin", "opentv-kiosk-browser")).lower().replace("input-", ""))
        svc = read(os.path.join(PI4, "systemd", "opentv.service"))
        self.assertNotIn("opentv-x-escape", svc)                             # lu par nom (ProtectSystem : lecture)
        self.assertIn("RuntimeDirectoryMode=0751", svc)                      # accusé lu par l'aide (O_PATH, exécution)

    def test_routes_registered_behind_tv_gates(self):
        from opentv_pi import xprobe
        self.assertIs(xprobe.POSTS[xescape.REMOTE_PATH], xescape.handle_remote)
        self.assertIs(xprobe.POSTS[xescape.REMOTE_ACK_PATH], xescape.handle_remote_ack)
        self.assertTrue(xescape.DELIVER_S + 1.0 <= xescape.ACK_S)            # jamais page ET relance pour un appui
        self.assertLess(xescape.REMOTE_WAIT_S, 15)                            # < échéance d'une connexion


def full_chrome():
    c = os.environ.get("OPENTV_TEST_CHROME_FULL")
    return c if c and os.path.exists(c) else None


@unittest.skipUnless(NODE and os.environ.get("OPENTV_TEST_PLAYWRIGHT") and full_chrome(),
                     "navigateur : OPENTV_TEST_PLAYWRIGHT + OPENTV_TEST_CHROME_FULL (Chromium complet) + node")
class TestXReturnBrowser(unittest.TestCase):
    """Chaîne réelle hors matériel : /tv (Chromium + extension INSTALLÉE par install.sh) -> OK humain -> témoin posé par
    le VRAI service -> fil X synthétique -> octets KEY_EXIT 174 sur un vc4-hdmi simulé -> VRAIE aide -> VRAI service ->
    VRAI background.js/xremote.js. Post -> entrée précédente ; 2e onglet : seul l'onglet actif agit ; fenêtre non routée
    -> focus Fermer (URL inchangée) ; fenêtre routée -> entrée précédente ; fil -> bandeau ; 2e Retour -> /tv.
    Aucune relance du kiosque demandée (aucun fichier `request`) ; aucun processus node/Chromium restant."""

    def test_short_press_back_in_x_then_deliberate_exit(self):
        root = tempfile.mkdtemp(prefix="otvxrete2e", dir="/tmp")
        self.addCleanup(shutil.rmtree, root, True)
        env = dict(os.environ, LC_ALL="C")
        env.pop("OPENTV_ROOT", None)
        p = subprocess.run(["bash", os.path.join(PI4, "install.sh"), "--root", root, "--skip-preflight"],
                           capture_output=True, timeout=180, env=env)
        self.assertEqual(p.returncode, 0, p.stderr.decode()[-2000:])
        a = make_app(self, OPENTV_REMOTE_ENABLED="0")
        config.save_device(a.cfg, {"name": "Salon"})
        a.reload_device()
        # macOS : aucun boot_id réel. Témoin (service), aide ET relais partagent celui de l'application ; l'aide le
        # reçoit EXPLICITEMENT (son défaut `_boot_id` est lié à la définition : un patch du module ne l'atteint pas)
        patch = mock.patch.object(xescape, "_boot_id", return_value=a.boot_id)
        patch.start()
        self.addCleanup(patch.stop)
        s = Servers(self, a)
        run_dir, req = a.cfg.run_dir, tmp(self)
        relay = a.x_remote = xescape.RemoteRelay(req, run_dir, UID, a.boot_id)
        calls = []   # TOUTES les tentatives d'accusé reçues par le service (onglet caché : aucune, jamais un doublon)
        real_ack = relay.ack

        def ack(rid, result, page):
            r = real_ack(rid, result, page)
            calls.append((rid, result, page, r[0]))
            return r
        relay.ack = ack
        tv = "http://127.0.0.1:%d/tv" % s.web.tv_port()
        cfg = {"chrome": full_chrome(), "ext": os.path.join(root, "opt/opentv/share/x-tv-extension"), "tv": tv,
               "profile": tempfile.mkdtemp(prefix="otvxret-prof", dir="/tmp")}
        devs = FakeDevices(self)
        hdmi = devs.add("vc4-hdmi-0")
        h = xescape.Helper(run_dir, req, UID, watcher_factory=devs.factory, boot_id=lambda: a.boot_id)
        stop = threading.Event()
        t = threading.Thread(target=h.run, args=(stop,), kwargs={"poll_s": 0.05}, daemon=True)
        t.start()
        self.addCleanup(lambda: (stop.set(), t.join(3)))
        reqp = os.path.join(req, xescape.REQUEST)
        node = NodeDriver(self, os.path.join(PI4, "tests", "e2e_x_return.js"), cfg)
        acks = []

        def press(expect):
            time.sleep(xescape.BACK_MIN_INTERVAL_S + 0.1)
            n = len(calls)
            os.write(hdmi, ev(174, 1) + ev(174, 0))                              # Retour Samsung, appui court
            node.send("PRESS")
            got = node.line(expect)
            time.sleep(0.3)                                                      # un accusé tardif d'un autre document
            step = calls[n:]
            self.assertEqual([c[3] for c in step], [200], (expect, step))        # UNE tentative, acceptée
            acks.append(step[0][1])
            self.assertFalse(os.path.exists(reqp), expect)                       # jamais une relance du kiosque
            return got

        post = node.line("POST ")
        self.assertTrue(post["post"], post)
        self.assertTrue(xescape.read_marker(run_dir, UID, boot_id=a.boot_id))
        self.assertTrue(wait(lambda: h.watcher is not None and h.watcher.ready.is_set(), 5), "aide non armée")
        home = press("HOME ")
        self.assertEqual(home, {"url": "https://x.com/home", "ok": True, "same": True})
        time.sleep(xescape.ACK_S + 0.3)
        self.assertFalse(os.path.exists(reqp))                                   # accusé : aucun filet déclenché
        self.assertIsNone(h.pending)
        vis = node.line("TABS_READY ")
        tabs = press("TABS ")
        self.assertEqual(tabs, {"a": "https://x.com/home", "b": "https://x.com/someone/status/1", "hint_a": True,
                                "hint_b": None}, vis)
        node.line("MODAL_READY ")
        modal = press("MODAL ")                                                  # post avec historique + menu
        self.assertEqual(modal, {"url": "https://x.com/someone/status/1", "focus": True,
                                 "hint": "OK : fermer la fenêtre · Retour encore : OpenTV"})
        self.assertEqual(press("BACK2 "), {"url": "https://x.com/home"})
        node.line("ROUTED_READY ")
        routed = press("ROUTED ")
        self.assertEqual(routed, {"url": "https://x.com/home", "dialog": False})
        hint = press("HINT ")
        self.assertEqual(hint, {"hint": True, "url": "https://x.com/home"})
        back = press("TV ")
        self.assertEqual((back["url"], back["focus"]), (tv, "X"))
        self.assertEqual(acks, ["back", "confirm", "modal", "back", "back", "confirm", "exit"])   # une décision par appui
        self.assertEqual(len({c[2] for c in calls}), 1, calls)                   # toujours le MÊME document (A)
        self.assertTrue(wait(lambda: h.watcher is None, 5))                      # /tv : témoin retiré, aide désarmée
        time.sleep(xescape.EXIT_GRACE_S + 0.3)
        self.assertFalse(os.path.exists(reqp))
        res = node.finish()
        self.assertTrue(res["opened"] and res["same_document"] and res["still_home"] and res["routed_home"], res)
        self.assertEqual(node.leftovers(), [])                                   # aucun Chromium restant


if __name__ == "__main__":
    unittest.main()
