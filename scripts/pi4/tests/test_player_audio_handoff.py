"""« Regarder » après X sur HDMI : restitution bornée de la PCM HDMI exclusive AVANT le lancement du lecteur.

Contexte mesuré (rapport audio-route-0729 + banc snd-dummy de apps/x-tv/audio) : quand le kiosque sort sur HDMI
(OPENTV_KIOSK_HDMI_AUDIO=1), son Chromium garde vc4hdmiN ~5 s après avoir quitté une page sonore ; un lecteur ouvert
dans cette fenêtre reçoit EBUSY et joue muet en affichant « lecture ».

On prouve ici, avec la vraie Session de playerd (faux navigateur, vrai groupe de processus) et le vrai module
hdmi_handoff sur un /proc/asound simulé :
  libre       -> lancement immédiat ;
  retardé     -> aucun lancement tant que la PCM est tenue, lancement dès qu'elle se ferme ;
  occupé      -> AUCUN lancement, fin « error / audio_busy », « Lecture indisponible » côté service ;
  annulation  -> Retour pendant l'attente : fin « cancelled / back » au sondage suivant, rien de lancé ;
  sans opt-in -> aucune sonde, comportement d'avant ;
  pendant l'attente : aucun verrou de séance ni du contrôleur tenu ; état « audio_wait » honnête.
Ce que ces tests NE prouvent PAS : le pilote vc4hdmi réel, le son entendu sur la TV (gates terrain).
"""
import os
import shutil
import tempfile
import threading
import time
import unittest

from unittest import mock

from tests._common import PI4, ROOT
from tests.test_player import Harness, no_url
from tests.test_playback import FakeClient, FakeSource, wait_state
from opentv_pi import config, hdmi_handoff, playback as pbmod, playerd

APPS_MODULE = os.path.join(ROOT, "apps", "x-tv", "audio", "hdmi_handoff.py")
PKG_MODULE = os.path.join(PI4, "opentv_pi", "hdmi_handoff.py")

FREE = {"state": "free", "reason": "closed", "owners": []}
BUSY = {"state": "busy", "reason": "held", "owners": [4242]}


class Probe:
    """Sonde scriptée : renvoie la suite donnée puis répète le dernier verdict ; horodate chaque appel."""

    def __init__(self, seq):
        self.seq, self.calls, self.lock = list(seq), [], threading.Lock()

    def __call__(self):
        with self.lock:
            self.calls.append(time.monotonic())
            r = self.seq.pop(0) if len(self.seq) > 1 else self.seq[0]
        if isinstance(r, Exception):
            raise r
        return dict(r)


def spawned_at(h):
    """Instant du lancement du navigateur (popen) — None s'il n'a jamais eu lieu."""
    return getattr(h, "spawn_t", None)


def harness(tc, probe=None, handoff=8.0, **kw):
    h = Harness(tc, alsa_card="vc4hdmi0", audio_handoff_s=handoff, audio_poll_s=0.02, audio_probe=probe, **kw)
    real = h.s.popen

    def popen(argv, env, fds):
        h.spawn_t = time.monotonic()
        return real(argv, env, fds)
    h.s.popen = popen
    return h


def wait_for(pred, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred():
            return True
        time.sleep(0.005)
    return pred()


class TestHandoffBeforeLaunch(unittest.TestCase):

    def audio_logs(self, h):
        return [l for l in h.logs if l["event"] == "player_audio"]

    def test_free_launches_at_once(self):
        p = Probe([FREE])
        h = harness(self, p)
        self.assertEqual(h.run(), "revealed", (h.s.status(), h.logs))
        st = h.s.status()
        self.assertEqual(st["audio"]["outcome"], "free")
        self.assertLess(st["audio"]["waited_ms"], 500)
        self.assertEqual(len(p.calls), 1)
        self.assertLess(p.calls[-1], spawned_at(h))                   # sondé AVANT le lancement
        self.assertEqual(h.env.get("ALSA_CARD"), "vc4hdmi0")          # lecteur inchangé : même carte qu'avant
        self.assertEqual([(l["outcome"], l["card"]) for l in self.audio_logs(h)], [("free", "vc4hdmi0")])
        self.assertTrue(h.s.close("back"))
        no_url(self, h.logs)

    def test_delayed_release_waits_then_launches(self):
        p = Probe([BUSY] * 15 + [FREE])
        h = harness(self, p)
        seen = []
        h.s.start()
        wait_for(lambda: h.s.state == "audio_wait" and seen.append(h.s.status()) is None, 3)
        self.assertTrue(seen, "état audio_wait jamais visible")
        self.assertEqual(seen[0]["state"], "audio_wait")
        self.assertIsNone(spawned_at(h))                               # rien lancé pendant l'attente
        self.assertTrue(wait_for(lambda: h.s.state in ("revealed", "ended"), 8))
        self.assertEqual(h.s.state, "revealed", (h.s.status(), h.logs))
        self.assertEqual(len(p.calls), 16)
        self.assertGreater(spawned_at(h), p.calls[-1])                # lancé seulement après le verdict libre
        self.assertGreater(spawned_at(h), p.calls[-2])
        st = h.s.status()
        self.assertEqual(st["audio"]["outcome"], "free")
        self.assertGreaterEqual(st["audio"]["waited_ms"], 200)
        self.assertTrue(h.s.close("back"))

    def test_still_busy_at_deadline_never_launches_and_says_so(self):
        p = Probe([BUSY])
        h = harness(self, p, handoff=0.3)
        t0 = time.monotonic()
        self.assertEqual(h.run(timeout=5), "ended")
        took = time.monotonic() - t0
        st = h.s.status()
        self.assertEqual((st["outcome"], st["reason"], st["gone"]), ("error", "audio_busy", True))
        self.assertEqual(st["audio"]["outcome"], "busy")
        self.assertIsNone(spawned_at(h))
        self.assertIsNone(h.cdp)
        self.assertEqual(h.procs, [])
        self.assertEqual(os.listdir(h.dir), [])                       # aucun profil créé
        self.assertGreaterEqual(took, 0.28)
        self.assertLess(took, 2.0)                                     # borné (échéance + un sondage)
        self.assertEqual(self.audio_logs(h)[0]["outcome"], "busy")
        ended = [l for l in h.logs if l["event"] == "player_ended"]
        self.assertEqual((ended[0]["outcome"], ended[0]["reason"]), ("error", "audio_busy"))

    def test_deadline_is_capped_by_the_module(self):
        p = Probe([BUSY])
        h = harness(self, p, handoff=1e9)
        with mock.patch.object(hdmi_handoff, "DEADLINE_MAX_S", 0.2):
            self.assertEqual(h.run(timeout=5), "ended")
        self.assertEqual(h.s.status()["reason"], "audio_busy")

    def test_back_during_wait_cancels_promptly_without_launch(self):
        p = Probe([BUSY])
        h = harness(self, p, handoff=8.0)
        h.s.start()
        self.assertTrue(wait_for(lambda: h.s.state == "audio_wait", 3))
        # aucun verrou dur tenu pendant l'attente : démontage et clic restent acquérables
        self.assertTrue(h.s.td_lock.acquire(blocking=False))
        h.s.td_lock.release()
        self.assertTrue(h.s.click_lock.acquire(blocking=False))
        h.s.click_lock.release()
        t0 = time.monotonic()
        self.assertTrue(h.s.close("back"))
        self.assertLess(time.monotonic() - t0, 1.0)
        st = h.s.status()
        self.assertEqual((st["state"], st["outcome"], st["reason"], st["gone"]), ("ended", "cancelled", "back", True))
        n = len(p.calls)
        time.sleep(0.2)
        self.assertLessEqual(len(p.calls), n + 1)                     # le sondage cesse
        self.assertEqual(h.s.state, "ended")                           # jamais réécrit après la fin
        self.assertIsNone(spawned_at(h))
        self.assertEqual(h.procs, [])
        self.assertEqual(os.listdir(h.dir), [])

    def test_back_interrupts_a_long_poll_sleep(self):
        # sondage espacé (1 s, plafond du module) : Retour réveille l'attente, le fil de séance se termine aussitôt
        p = Probe([BUSY])
        h = Harness(self, alsa_card="vc4hdmi0", audio_handoff_s=8.0, audio_poll_s=1.0, audio_probe=p)
        h.s.start()
        self.assertTrue(wait_for(lambda: h.s.state == "audio_wait" and len(p.calls) >= 1, 3))
        self.assertTrue(h.s.close("back"))
        h.s.thread.join(0.4)
        self.assertFalse(h.s.thread.is_alive())
        self.assertEqual(len(p.calls), 1)

    def test_cancel_racing_the_free_verdict_never_launches(self):
        h = None

        def probe():
            h.s.cancel.set()      # Retour reçu pendant la sonde qui rend « libre »
            return dict(FREE)
        h = harness(self, probe)
        self.assertEqual(h.run(timeout=5), "ended")
        self.assertEqual(h.s.status()["outcome"], "cancelled")
        self.assertIsNone(spawned_at(h))

    def test_unavailable_or_unreadable_probe_keeps_previous_behaviour(self):
        for seq, reason in (([{"state": "unavailable", "reason": "card_missing", "owners": []}], "card_missing"),
                            ([OSError("boom")], "probe_error"), ([ValueError("card")], "probe_error")):
            with self.subTest(reason=reason):
                h = harness(self, Probe(seq))
                self.assertEqual(h.run(), "revealed", (h.s.status(), h.logs))
                self.assertEqual(h.s.status()["audio"], {"outcome": "unavailable", "reason": reason,
                                                         "waited_ms": h.s.status()["audio"]["waited_ms"]})
                self.assertTrue(h.s.close("back"))

    def test_without_opt_in_nothing_is_probed(self):
        for handoff, card in ((0.0, "vc4hdmi0"), (None, "vc4hdmi0"), (8.0, None)):
            with self.subTest(handoff=handoff, card=card):
                p = Probe([BUSY])
                h = Harness(self, alsa_card=card, audio_handoff_s=handoff, audio_probe=p)
                self.assertEqual(h.run(), "revealed")
                self.assertEqual(p.calls, [])
                self.assertIsNone(h.s.status()["audio"])
                self.assertEqual([l for l in h.logs if l["event"] == "player_audio"], [])
                self.assertTrue(h.s.close("back"))
        h = Harness(self)                                              # défaut du constructeur : désactivé
        self.assertEqual(h.s.audio_handoff_s, 0.0)

    def test_real_module_on_simulated_procfs_delayed_then_free(self):
        d = tempfile.mkdtemp(prefix="otvah")
        self.addCleanup(shutil.rmtree, d, True)
        sub = os.path.join(d, "card1", "pcm0p", "sub0")
        os.makedirs(sub)
        with open(os.path.join(d, "card1", "id"), "w") as f:
            f.write("vc4hdmi0\n")
        os.symlink("card1", os.path.join(d, "vc4hdmi0"))
        status = os.path.join(sub, "status")
        with open(status, "w") as f:
            f.write("state: RUNNING\nowner_pid   : 4242\ntrigger_time: 1.0\n")
        probe = lambda: hdmi_handoff.probe("vc4hdmi0", procfs=d)   # noqa: E731
        h = harness(self, probe)
        h.s.start()
        self.assertTrue(wait_for(lambda: h.s.state == "audio_wait", 3))
        time.sleep(0.3)
        self.assertIsNone(spawned_at(h))
        released = time.monotonic()
        with open(status, "w") as f:
            f.write("closed\n")
        self.assertTrue(wait_for(lambda: h.s.state in ("revealed", "ended"), 8))
        self.assertEqual(h.s.state, "revealed", (h.s.status(), h.logs))
        self.assertGreater(spawned_at(h), released)
        self.assertEqual(h.s.status()["audio"]["outcome"], "free")
        self.assertTrue(h.s.close("back"))


class TestControllerDuringWait(unittest.TestCase):
    def test_controller_answers_status_and_close_while_session_waits(self):
        made = []

        def factory(*a, **kw):
            h = harness(self, Probe([BUSY]), handoff=kw.pop("audio_handoff_s"))
            h.s.sid = a[0]                     # séance du contrôleur : même identifiant que la requête
            made.append((h, kw))
            return h.s
        c = playerd.Controller(session_factory=factory, env={"WAYLAND_DISPLAY": "w"}, gate=lambda: True,
                               audio_handoff_s=8.0)
        sid = playerd.new_sid()
        self.assertTrue(c.handle({"op": "open", "sid": sid, "url": "https://films-mirror.net/b/1",
                                  "origin": "https://films-mirror.net"})["ok"])
        h = made[0][0]
        self.assertTrue(wait_for(lambda: h.s.state == "audio_wait", 3))
        self.assertTrue(c.lock.acquire(blocking=False))
        c.lock.release()
        t0 = time.monotonic()
        self.assertEqual(c.handle({"op": "status", "sid": sid})["status"]["state"], "audio_wait")
        r = c.handle({"op": "close", "sid": sid, "reason": "back"})
        self.assertLess(time.monotonic() - t0, 1.0)
        self.assertEqual((r["status"]["outcome"], r["status"]["reason"], r["gone"]), ("cancelled", "back", True))
        self.assertIsNone(h.spawn_t if hasattr(h, "spawn_t") else None)
        self.assertEqual(made[0][1].get("alsa_card"), None)   # rien d'autre injecté par le contrôleur


class TestSwitches(unittest.TestCase):
    """OPT-IN exact : seule la valeur « 1 » active la sortie HDMI du kiosque ET l'attente du lecteur."""

    def test_config_switch(self):
        for v, want in ((None, 0.0), ("", 0.0), ("0", 0.0), ("true", 0.0), ("yes", 0.0), (" 1", 0.0),
                        ("01", 0.0), ("2", 0.0), ("1", 8.0)):
            with self.subTest(v=v):
                cfg = config.Config({} if v is None else {"OPENTV_KIOSK_HDMI_AUDIO": v})
                self.assertEqual(cfg.kiosk_hdmi_audio, want > 0)
                self.assertEqual(cfg.player_audio_handoff_s, want)
        self.assertEqual(config.PLAYER_AUDIO_HANDOFF_S, hdmi_handoff.DEADLINE_DEFAULT_S)
        self.assertLessEqual(config.PLAYER_AUDIO_HANDOFF_S, hdmi_handoff.DEADLINE_MAX_S)

    def test_env_file_switch_reaches_player_daemon(self):
        import signal
        from opentv_pi import cli
        for sig in (signal.SIGTERM, signal.SIGINT):   # cmd_player_daemon installe ses gestionnaires : restaurés
            self.addCleanup(signal.signal, sig, signal.getsignal(sig))
        d = tempfile.mkdtemp(prefix="otvsw")
        self.addCleanup(shutil.rmtree, d, True)
        for line, want in (("", 0.0), ("OPENTV_KIOSK_HDMI_AUDIO=0\n", 0.0), ("OPENTV_KIOSK_HDMI_AUDIO=1\n", 8.0),
                           ('OPENTV_KIOSK_HDMI_AUDIO="1"\n', 8.0), ("OPENTV_KIOSK_HDMI_AUDIO=true\n", 0.0)):
            with self.subTest(line=line):
                env = os.path.join(d, "opentv.env")
                with open(env, "w") as f:
                    f.write(line)
                got = {}
                with mock.patch.object(playerd, "serve", lambda *a, **kw: got.update(kw)), \
                        mock.patch.dict(os.environ, {}, clear=False):
                    os.environ.pop("OPENTV_KIOSK_HDMI_AUDIO", None)
                    self.assertEqual(cli.cmd_player_daemon(mock.Mock(env=env)), 0)
                self.assertEqual(got["audio_handoff_s"], want)
                self.assertEqual(got["alsa_card"], "vc4hdmi0")

    def test_player_unit_can_read_alsa_procfs(self):
        # la sonde lit /proc/asound (et /proc/<pid>/comm du kiosque, même compte) : l'unité ne doit pas les masquer,
        # sinon le verdict serait « unavailable » à chaque fois (repli = lancement comme avant, attente inopérante)
        with open(os.path.join(PI4, "systemd", "opentv-player.service"), encoding="utf-8") as f:
            unit = [l.strip() for l in f if l.strip() and not l.lstrip().startswith("#")]
        for l in unit:
            k, _, v = l.partition("=")
            self.assertNotIn(k, ("ProcSubset", "ProtectProc", "PrivateUsers", "PrivateDevices"), l)
            if k in ("InaccessiblePaths", "TemporaryFileSystem"):
                self.assertNotRegex(v, r"(^|\s)-?/proc(/asound)?(\s|$)", l)
        self.assertIn("User=opentv-kiosk", unit)   # même compte que le Chromium du kiosque

    def test_service_wiring_passes_the_same_budget(self):
        with open(os.path.join(PI4, "opentv_pi", "app.py"), encoding="utf-8") as f:
            self.assertIn("handoff_s=cfg.player_audio_handoff_s", f.read())


class TestPlaybackSide(unittest.TestCase):
    class BusyClient(FakeClient):
        def call(self, req, timeout=None):
            r = super().call(req, timeout)
            if req["op"] == "status" and self.s and self.s["state"] == "ended" and self.s["outcome"] == "error":
                self.s["reason"] = "audio_busy"
                r["status"]["reason"] = "audio_busy"
            return r

    def test_audio_busy_is_reported_as_unavailable_with_its_reason(self):
        p = pbmod.Playback(FakeSource(), self.BusyClient(outcome="error"), poll_s=0.01, gate=lambda: "promoted")
        p.refresh(force=True)
        self.assertEqual(p.start("films/101", {"site_id": "101", "detail_path": "b/tok/101", "title": "F"}),
                         (True, None))
        v = wait_state(p, ("unavailable",))
        self.assertEqual((v["state"], v["reason"], v["message"]), ("unavailable", "audio_busy", "Lecture indisponible"))
        # autres échecs inchangés : raison = issue du contrôleur
        p2 = pbmod.Playback(FakeSource(), FakeClient(outcome="error"), poll_s=0.01, gate=lambda: "promoted")
        p2.refresh(force=True)
        p2.start("films/101", {"site_id": "101", "detail_path": "b/tok/101", "title": "F"})
        self.assertEqual(wait_state(p2, ("unavailable",))["reason"], "error")

    def test_loading_deadline_includes_the_handoff_budget_only_when_enabled(self):
        def timed(handoff):
            c = FakeClient(reveal_after=10 ** 6)
            p = pbmod.Playback(FakeSource(), c, poll_s=0.01, load_margin_s=0.0, gate=lambda: "promoted",
                               handoff_s=handoff)
            p.source.cfg.assist_s = 0.2
            p.refresh(force=True)
            t0 = time.monotonic()
            p.start("films/101", {"site_id": "101", "detail_path": "b/tok/101", "title": "F"})
            v = wait_state(p, ("unavailable",), timeout=5)
            self.assertEqual(v["reason"], "timeout")
            return time.monotonic() - t0
        self.assertLess(timed(0.0), 0.6)
        self.assertGreaterEqual(timed(0.6), 0.75)
        self.assertEqual(pbmod.Playback(FakeSource(), FakeClient()).handoff_s, 0.0)


class TestModuleInstalled(unittest.TestCase):
    def test_package_copy_is_byte_identical_to_the_tested_module(self):
        with open(APPS_MODULE, "rb") as a, open(PKG_MODULE, "rb") as b:
            self.assertEqual(a.read(), b.read(), "opentv_pi/hdmi_handoff.py doit rester la copie exacte de "
                                                 "apps/x-tv/audio/hdmi_handoff.py")

    def test_installer_ships_module_importable_with_isolated_python(self):
        import stat
        import subprocess
        from tests.test_install import INSTALL, sh
        r = tempfile.mkdtemp(prefix="otvinst")
        self.addCleanup(shutil.rmtree, r, True)
        p = sh([INSTALL, "--root", r, "--skip-preflight"])
        self.assertEqual(p.returncode, 0, p.stdout.decode()[-2000:] + p.stderr.decode()[-2000:])
        dst = os.path.join(r, "opt/opentv/lib/opentv_pi/hdmi_handoff.py")
        self.assertEqual(stat.S_IMODE(os.stat(dst).st_mode), 0o644)
        with open(dst, "rb") as a, open(PKG_MODULE, "rb") as b:
            self.assertEqual(a.read(), b.read())
        with open(os.path.join(r, "opt/opentv/MANIFEST.sha256")) as f:
            self.assertIn("/opt/opentv/lib/opentv_pi/hdmi_handoff.py", f.read())
        lib = os.path.join(r, "opt/opentv/lib")
        q = subprocess.run(["python3", "-I", "-c", "import sys; sys.path.insert(0, sys.argv[1]); "
                            "from opentv_pi import playerd, hdmi_handoff; "
                            "assert playerd.hdmi_handoff is hdmi_handoff; print(hdmi_handoff.__file__)", lib],
                           capture_output=True, timeout=60)
        self.assertEqual(q.returncode, 0, q.stderr.decode()[-1500:])
        self.assertTrue(q.stdout.decode().strip().startswith(lib), q.stdout)


if __name__ == "__main__":
    unittest.main()
