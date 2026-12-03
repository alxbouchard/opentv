"""Tests stdlib de hdmi_handoff : décision sur arbres procfs/sysfs simulés, horloge simulée, CLI réelle.

Preuve LOGICIELLE seulement : formats procfs/sysfs reproduits d'après le rapport audio-route-0729 (Pi salon) et le
banc snd-dummy ; le comportement sur la vraie vc4hdmi reste un gate matériel.
Lancer : python3 -I -m unittest -v test_hdmi_handoff   (depuis apps/x-tv/audio)
"""
import errno
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import hdmi_handoff as H  # noqa: E402

RUNNING = "state: RUNNING\nowner_pid   : %d\ntrigger_time: 1.0\ntstamp      : 1.0\ndelay       : 0\navail       : 0\n"
SALON_DRM = {"card1-HDMI-A-1": ("connected", "enabled"), "card1-HDMI-A-2": ("disconnected", "disabled")}


class Tree:
    def __init__(self, tc):
        self.d = tempfile.mkdtemp(prefix="otvho")
        tc.addCleanup(shutil.rmtree, self.d, True)
        self.procfs = os.path.join(self.d, "asound")
        self.sysfs = os.path.join(self.d, "drm")
        self.proc = os.path.join(self.d, "proc")
        for p in (self.procfs, self.sysfs, self.proc):
            os.makedirs(p)

    def card(self, n, cid, subs=("closed",), link=True, pcm="pcm0p"):
        c = os.path.join(self.procfs, "card%d" % n)
        os.makedirs(c, exist_ok=True)
        with open(os.path.join(c, "id"), "w") as f:
            f.write(cid + "\n")
        for i, s in enumerate(subs):
            sd = os.path.join(c, pcm, "sub%d" % i)
            os.makedirs(sd, exist_ok=True)
            if s is not None:
                with open(os.path.join(sd, "status"), "w") as f:
                    f.write(s if s != "closed" else "closed\n")
        if link:
            os.symlink("card%d" % n, os.path.join(self.procfs, cid))
        return c

    def set_status(self, n, text, sub=0, pcm="pcm0p"):
        with open(os.path.join(self.procfs, "card%d" % n, pcm, "sub%d" % sub, "status"), "w") as f:
            f.write(text)

    def drm(self, conns):
        for name, (st, en) in conns.items():
            c = os.path.join(self.sysfs, name)
            os.makedirs(c)
            for k, v in (("status", st), ("enabled", en)):
                if v is not None:
                    with open(os.path.join(c, k), "w") as f:
                        f.write(v + "\n")

    def comm(self, pid, name):
        os.makedirs(os.path.join(self.proc, str(pid)))
        with open(os.path.join(self.proc, str(pid), "comm"), "w") as f:
            f.write(name + "\n")

    def probe(self, card="vc4hdmi0", connector="HDMI-A-1"):
        return H.probe(card, connector, self.procfs, self.sysfs)


class FakeClock:
    def __init__(self):
        self.t = 100.0
        self.sleeps = []

    def __call__(self):
        return self.t

    def sleep(self, s):
        assert s >= 0
        self.sleeps.append(s)
        self.t += s


def salon(tc, hdmi_status="closed"):
    t = Tree(tc)
    t.card(0, "Headphones")
    t.card(1, "vc4hdmi0", (hdmi_status,))
    t.card(2, "vc4hdmi1")
    t.drm(SALON_DRM)
    return t


class TestProbe(unittest.TestCase):
    def test_salon_free_and_busy(self):
        t = salon(self)
        self.assertEqual(t.probe(), {"state": "free", "reason": "closed", "owners": []})
        t.set_status(1, RUNNING % 4242)
        self.assertEqual(t.probe(), {"state": "busy", "reason": "held", "owners": [4242]})
        for st in ("OPEN", "SETUP", "PREPARED", "DRAINING", "PAUSED", "XRUN", "SUSPENDED"):
            t.set_status(1, "state: %s\nowner_pid   : 7\n" % st)
            self.assertEqual(t.probe()["state"], "busy", st)
        t.set_status(1, "state: RUNNING\n")      # propriétaire absent du texte : tenue quand même
        self.assertEqual(t.probe(), {"state": "busy", "reason": "held", "owners": []})

    def test_card_order_and_other_cards_do_not_matter(self):
        t = Tree(self)
        t.card(0, "vc4hdmi0")
        t.card(1, "Headphones", (RUNNING % 9,))   # le jack occupé ne bloque pas HDMI
        t.drm(SALON_DRM)
        self.assertEqual(t.probe()["state"], "free")

    def test_every_playback_substream_counts(self):
        t = Tree(self)
        t.card(1, "vc4hdmi0", ("closed", RUNNING % 11))
        t.drm(SALON_DRM)
        self.assertEqual(t.probe(), {"state": "busy", "reason": "held", "owners": [11]})
        t.card(1, "vc4hdmi0", (RUNNING % 12,), link=False, pcm="pcm1p")
        self.assertEqual(t.probe()["owners"], [11, 12])

    def test_capture_substreams_are_ignored(self):
        t = Tree(self)
        t.card(1, "vc4hdmi0")
        t.card(1, "vc4hdmi0", (RUNNING % 5,), link=False, pcm="pcm0c")
        t.drm(SALON_DRM)
        self.assertEqual(t.probe()["state"], "free")

    def test_unreadable_status_fails_closed(self):
        t = Tree(self)
        t.card(1, "vc4hdmi0", (None,))
        t.drm(SALON_DRM)
        self.assertEqual(t.probe(), {"state": "busy", "reason": "status_unreadable", "owners": []})

    def test_unavailable_cases(self):
        cases = []
        t = Tree(self); t.card(0, "Headphones"); t.drm(SALON_DRM); cases.append((t, "card_missing"))
        t = Tree(self); t.card(1, "vc4hdmi0", ()); t.drm(SALON_DRM); cases.append((t, "no_playback_substream"))
        t = Tree(self); c = t.card(1, "other", link=False); os.symlink("card1", os.path.join(t.procfs, "vc4hdmi0"))
        t.drm(SALON_DRM); cases.append((t, "card_id_mismatch"))
        t = Tree(self); t.card(1, "vc4hdmi0", link=False); os.symlink("../card1", os.path.join(t.procfs, "vc4hdmi0"))
        t.drm(SALON_DRM); cases.append((t, "card_missing"))
        t = Tree(self); t.card(1, "vc4hdmi0"); t.drm({"card1-HDMI-A-1": ("disconnected", "disabled")})
        cases.append((t, "connector_disconnected_disabled"))
        t = Tree(self); t.card(1, "vc4hdmi0"); t.drm({"card1-HDMI-A-1": ("connected", "disabled")})
        cases.append((t, "connector_connected_disabled"))
        t = Tree(self); t.card(1, "vc4hdmi0"); t.drm({"card1-HDMI-A-1": (None, None)})
        cases.append((t, "connector_unknown_unknown"))
        t = Tree(self); t.card(1, "vc4hdmi0"); t.drm({}); cases.append((t, "connector_count_0"))
        t = Tree(self); t.card(1, "vc4hdmi0")
        t.drm({"card1-HDMI-A-1": ("connected", "enabled"), "card2-HDMI-A-1": ("connected", "enabled")})
        cases.append((t, "connector_count_2"))
        for t, reason in cases:
            with self.subTest(reason=reason):
                self.assertEqual(t.probe(), {"state": "unavailable", "reason": reason, "owners": []})

    def test_connector_matched_exactly(self):
        t = salon(self)
        t.drm({"card1-HDMI-A-11": ("connected", "enabled")})
        self.assertEqual(t.probe()["state"], "free")

    def test_connector_check_is_optional_but_validated(self):
        t = Tree(self)
        t.card(0, "Dummy")
        self.assertEqual(H.probe("Dummy", None, t.procfs, t.sysfs)["state"], "free")
        for bad in ("vc4hdmi0/../x", "", "a b", "x" * 33):
            with self.assertRaises(ValueError):
                H.probe(bad, None, t.procfs, t.sysfs)
        for bad in ("HDMI-A-1 ", "DSI-1", "HDMI-A-1/..", "card1-HDMI-A-1"):
            with self.assertRaises(ValueError):
                H.probe("vc4hdmi0", bad, t.procfs, t.sysfs)


class TestWait(unittest.TestCase):
    def seq(self, states):
        it = iter(states)
        last = {}

        def f():
            try:
                last["v"] = next(it)
            except StopIteration:
                pass
            return last["v"]
        return f

    def test_released_within_deadline(self):
        clk = FakeClock()
        busy = {"state": "busy", "reason": "held", "owners": [5]}
        free = {"state": "free", "reason": "closed", "owners": []}
        r = H.wait_free("vc4hdmi0", 8, 0.1, probe_fn=self.seq([busy] * 50 + [free]), clock=clk, sleep=clk.sleep)
        self.assertEqual(r["outcome"], "free")
        self.assertAlmostEqual(r["waited_s"], 5.0, places=2)
        self.assertEqual(r["polls"], 51)

    def test_busy_at_deadline_names_owner_and_never_overruns(self):
        t = salon(self, RUNNING % 321)
        t.comm(321, "chromium")
        clk = FakeClock()
        r = H.wait_free("vc4hdmi0", 2.05, 0.3, "HDMI-A-1", probe_fn=lambda: t.probe(), clock=clk, sleep=clk.sleep,
                        proc=t.proc)
        self.assertEqual(r["outcome"], "busy")
        self.assertEqual(r["owners"], [{"pid": 321, "comm": "chromium"}])
        self.assertAlmostEqual(r["waited_s"], 2.05, places=3)
        self.assertLessEqual(max(clk.sleeps), 0.3)
        self.assertAlmostEqual(sum(clk.sleeps), 2.05, places=6)

    def test_unavailable_is_immediate(self):
        t = salon(self)
        t2 = Tree(self); t2.card(1, "vc4hdmi0"); t2.drm({"card1-HDMI-A-1": ("disconnected", "disabled")})
        clk = FakeClock()
        r = H.wait_free("vc4hdmi0", 15, 0.1, "HDMI-A-1", probe_fn=lambda: t2.probe(), clock=clk, sleep=clk.sleep)
        self.assertEqual((r["outcome"], r["reason"], r["waited_s"], clk.sleeps), ("unavailable", "connector_disconnected_disabled", 0.0, []))

    def test_deadline_and_poll_are_clamped(self):
        clk = FakeClock()
        busy = {"state": "busy", "reason": "held", "owners": []}
        r = H.wait_free("vc4hdmi0", 3600, 0.0, probe_fn=lambda: busy, clock=clk, sleep=clk.sleep)
        self.assertAlmostEqual(r["waited_s"], H.DEADLINE_MAX_S, places=3)
        self.assertGreaterEqual(min(clk.sleeps[:-1]), H.POLL_MIN_S)
        clk = FakeClock()
        r = H.wait_free("vc4hdmi0", -5, 99, probe_fn=lambda: busy, clock=clk, sleep=clk.sleep)
        self.assertEqual((r["outcome"], r["waited_s"], r["polls"]), ("busy", 0.0, 1))
        with self.assertRaises(ValueError):
            H.wait_free("vc4hdmi0", float("nan"), 0.1, probe_fn=lambda: busy, clock=clk, sleep=clk.sleep)


class TestAcquire(unittest.TestCase):
    def test_open_race_retried_within_same_deadline(self):
        clk = FakeClock()
        free = {"state": "free", "reason": "closed", "owners": []}
        calls = []

        def opener():
            calls.append(clk())
            if len(calls) < 3:
                raise OSError(errno.EBUSY, "busy")
            return "pcm"
        r = H.acquire(opener, "vc4hdmi0", 8, 0.1, probe_fn=lambda: free, clock=clk, sleep=clk.sleep)
        self.assertEqual((r["outcome"], r["handle"], r["open_tries"]), ("acquired", "pcm", 3))

    def test_open_race_never_beyond_deadline(self):
        clk = FakeClock()
        free = {"state": "free", "reason": "closed", "owners": []}

        def opener():
            raise OSError(errno.EBUSY, "busy")
        r = H.acquire(opener, "vc4hdmi0", 1.0, 0.25, probe_fn=lambda: free, clock=clk, sleep=clk.sleep)
        self.assertEqual(r["outcome"], "busy")
        self.assertEqual(r["reason"], "open_ebusy")
        self.assertLessEqual(r["waited_s"], 1.0)

    def test_other_open_errors_are_unavailable_and_busy_card_never_opened(self):
        clk = FakeClock()
        free = {"state": "free", "reason": "closed", "owners": []}

        def opener():
            raise OSError(errno.ENOENT, "gone")
        r = H.acquire(opener, "vc4hdmi0", 8, 0.1, probe_fn=lambda: free, clock=clk, sleep=clk.sleep)
        self.assertEqual((r["outcome"], r["reason"]), ("unavailable", "open_errno_%d" % errno.ENOENT))
        opened = []
        busy = {"state": "busy", "reason": "held", "owners": [1]}
        r = H.acquire(lambda: opened.append(1), "vc4hdmi0", 0.5, 0.1, probe_fn=lambda: busy, clock=clk, sleep=clk.sleep)
        self.assertEqual((r["outcome"], opened), ("busy", []))


class TestCli(unittest.TestCase):
    def run_cli(self, *args):
        p = subprocess.run([sys.executable, "-I", os.path.join(HERE, "hdmi_handoff.py")] + list(args),
                           capture_output=True, text=True, timeout=30)
        return p.returncode, (json.loads(p.stdout) if p.stdout.strip() else None)

    def test_exit_codes(self):
        t = salon(self)
        common = ["--procfs", t.procfs, "--sysfs", t.sysfs, "--card", "vc4hdmi0", "--connector", "HDMI-A-1"]
        code, out = self.run_cli("wait", *common, "--deadline", "1")
        self.assertEqual((code, out["outcome"], out["card"]), (0, "free", "vc4hdmi0"))
        t.set_status(1, RUNNING % 77)
        code, out = self.run_cli("wait", *common, "--deadline", "0.3", "--poll", "0.05")
        self.assertEqual((code, out["outcome"]), (75, "busy"))
        self.assertTrue(0.3 <= out["waited_s"] < 1.5, out)
        code, out = self.run_cli("probe", *common[:-2], "--connector", "HDMI-A-2")
        self.assertEqual((code, out["outcome"], out["reason"]), (69, "unavailable", "connector_disconnected_disabled"))
        code, out = self.run_cli("probe", "--card", "../x")
        self.assertEqual(code, 64)

    def test_source_is_read_only(self):
        import ast
        with open(os.path.join(HERE, "hdmi_handoff.py"), encoding="utf-8") as f:
            tree = ast.parse(f.read())
        imported = {a.name for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
        self.assertEqual(imported, {"argparse", "errno", "json", "os", "re", "sys", "time"})
        attrs = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
        for bad in ("kill", "killpg", "unlink", "remove", "rename", "O_WRONLY", "O_RDWR", "O_CREAT",
                    "system", "popen", "execv", "execvp", "chmod", "symlink"):
            self.assertFalse(bad in attrs, bad)
        writes = [n for n in ast.walk(tree) if isinstance(n, ast.Attribute) and n.attr == "write"]
        self.assertTrue(all(isinstance(w.value, ast.Attribute) and w.value.attr == "stdout" for w in writes))
        strings = " ".join(n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)
                           and not n.value.startswith(("Restitution", "Lecture", "card :", "Nom court", "Attend")))
        for bad in ("amixer", "alsactl", "--alsa-output-device", "ALSA_CARD", "systemctl", "asoundrc"):
            self.assertFalse(bad in strings, bad)


class TestRecordedBench(unittest.TestCase):
    """Le résultat brut du banc committé porte chaque affirmation du README ; une copie altérée doit être refusée."""
    RESULT = os.path.join(HERE, "bench", "results", "2026-12-02-snd-dummy.json")

    def setUp(self):
        sys.path.insert(0, os.path.join(HERE, "bench"))
        import check_results
        self.cr = check_results
        with open(self.RESULT, encoding="utf-8") as f:
            self.data = json.load(f)

    def test_recorded_claims_hold(self):
        errs, rel = self.cr.check(self.data)
        self.assertEqual(errs, [])
        self.assertTrue(all(14000 <= x <= 16500 for x in rel["mute"] + rel["pause"]), rel)
        self.assertTrue(all(4500 <= x <= 6000 for x in rel["navigate"] + rel["exit"]), rel)

    def test_altered_copies_are_rejected(self):
        import copy
        alter = [
            lambda d: [r for r in d["runs"] if r.get("deadline", 0) is None][0]["playerImmediate"].update(code=0),
            lambda d: [r for r in d["runs"] if r.get("deadline") == 1][0].update(player={"code": 0}),
            lambda d: [r for r in d["runs"] if r.get("kind") == "exit"][0]["after"].update(hasSrc=True),
            lambda d: d["idle"].update(pcm="RUNNING"),
            lambda d: d["runs"].__setitem__(slice(None), [r for r in d["runs"] if r.get("kind") != "navigate"]),
        ]
        for i, f in enumerate(alter):
            d = copy.deepcopy(self.data)
            f(d)
            self.assertNotEqual(self.cr.check(d)[0], [], i)


if __name__ == "__main__":
    unittest.main()
