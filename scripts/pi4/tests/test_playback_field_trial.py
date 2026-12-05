"""Essai terrain HDMI borné de « Regarder » (0.7.30) : autorisation d'essai SÉPARÉE de la promotion réelle.

Témoin /etc/opentv/playback-field-trial (root, jamais livré ni écrit par install.sh) : vraie promotion antérieure
intacte (empreinte), livraison entière vérifiée, version exacte, opt-in HDMI, 24 h au plus (futur/échu/mal typé
refusés). Même état pour le service, le contrôleur du lecteur et la CLI ; field_validated:false distinct ; promote
après essai (opt-in HDMI) ; demote retire les deux ; trial-end garde la promotion antérieure (rollback)."""
import contextlib
import hashlib
import io
import json
import os
import shutil
import stat
import tempfile
import unittest

from unittest import mock

from tests._common import PI4
from tests.test_canvas_packaging import Root, copy_repo, read, INSTALL, UNINSTALL
from tests.test_playback import (FakeClient, FakeSource, ITEM, OK_ENV, install_delivery, trust_test_user, wait_state,
                                 write_env)
from tests.test_service import make_app
from opentv_pi import cli, config, fsutil, playback as pbmod, playerd, promotion

OLD = {"promoted": True, "field_validated": True, "version": "0.7.29", "code": "ab" * 32, "at": 1764700000}
T0 = 1764800000


def write_json(path, doc, mode=0o644):
    with open(path, "w") as f:
        f.write(json.dumps(doc, sort_keys=True) + "\n")
    os.chmod(path, mode)


def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


class Fixture(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="otvtrial", dir="/tmp")
        self.addCleanup(shutil.rmtree, self.d, True)
        self.m = os.path.join(self.d, "playback-promoted")
        self.t = promotion.trial_path(self.m)
        self.root = os.path.join(self.d, "root")
        self.man = install_delivery(self.root)
        self.ok = (0, os.geteuid())

    def base(self, doc=OLD):
        write_json(self.m, doc)          # vraie promotion terrain d'une livraison antérieure (caduque ici)
        return sha(self.m)

    def trial(self, hours=4, hdmi=True, now=T0):
        return promotion.trial_write(self.t, self.m, self.man, hours=hours, hdmi_audio=hdmi, uid_ok=self.ok, now=now)

    def state(self, hdmi=True, now=T0 + 60, **kw):
        return promotion.state(self.m, self.man, hdmi, trial=self.t, now=now, uid_ok=self.ok, **kw)

    def tcheck(self, hdmi=True, now=T0 + 60, **kw):
        return promotion.trial_check(self.t, self.m, self.ok, self.man, hdmi_audio=hdmi, now=now, **kw)


class TestTrialMarker(Fixture):
    def test_trial_opens_gate_distinct_from_promotion(self):
        h = self.base()
        self.assertEqual(self.state(), {"gate": "stale", "promotion": "stale", "trial": "missing", "owner": "missing"})
        doc = self.trial()
        self.assertEqual(stat.S_IMODE(os.stat(self.t).st_mode), 0o644)
        self.assertEqual((doc["trial"], doc["promoted"], doc["field_validated"], doc["hdmi_audio"]),
                         (True, False, False, True))
        self.assertEqual((doc["base"], doc["expires"] - doc["at"], doc["version"]), (h, 4 * 3600, promotion.VERSION))
        self.assertEqual(self.state(), {"gate": "trial", "promotion": "stale", "trial": "active", "owner": "missing"})
        self.assertEqual(sha(self.m), h)                          # la promotion antérieure n'est jamais touchée
        self.assertEqual(self.state(hdmi=False)["gate"], "stale")           # opt-in HDMI retiré : fermé
        self.assertEqual(self.tcheck(hdmi=False), "hdmi_off")
        self.assertEqual(promotion.trial_expires(self.t, uid_ok=self.ok), doc["expires"])

    def test_refused_without_real_field_base(self):
        for bad in (None, b"", b"{", b"[]", json.dumps(dict(OLD, field_validated=False)).encode(),
                    json.dumps(dict(OLD, promoted=1)).encode(), json.dumps(dict(OLD, code="zz")).encode(),
                    json.dumps(dict(OLD, version=7)).encode(), json.dumps(dict(OLD, hdmi_audio="yes")).encode()):
            if os.path.lexists(self.m):
                os.unlink(self.m)
            if bad is not None:
                with open(self.m, "wb") as f:
                    f.write(bad)
                os.chmod(self.m, 0o644)
            with self.assertRaises(ValueError) as cm:
                self.trial()
            self.assertEqual(str(cm.exception), "no_field_base", bad)
            self.assertFalse(os.path.lexists(self.t))
        self.base()
        for mode in (0o664, 0o666):                                          # témoin de base inscriptible : refusé
            os.chmod(self.m, mode)
            with self.assertRaises(ValueError):
                self.trial()
        os.chmod(self.m, 0o644)
        link = os.path.join(self.d, "elsewhere")
        os.rename(self.m, link)
        os.symlink(link, self.m)
        with self.assertRaises(ValueError) as cm:
            self.trial()
        self.assertEqual(str(cm.exception), "no_field_base")
        os.unlink(self.m)
        os.rename(link, self.m)
        with self.assertRaises(ValueError) as cm:                           # propriétaire non admis (root seulement)
            promotion.trial_write(self.t, self.m, self.man, hours=4, hdmi_audio=True, uid_ok=(os.geteuid() + 7,))
        self.assertEqual(str(cm.exception), "no_field_base")
        self.assertFalse(os.path.lexists(self.t))

    def test_other_write_refusals(self):
        self.base()
        for hours, hdmi, err in ((4, False, "hdmi_opt_in_required"), (4, None, "hdmi_opt_in_required"),
                                 (4, 1, "hdmi_opt_in_required"), (0, True, "bad_hours"), (25, True, "bad_hours"),
                                 (None, True, "bad_hours"), (True, True, "bad_hours"), ("4", True, "bad_hours"),
                                 (4.0, True, "bad_hours")):
            with self.assertRaises(ValueError) as cm:
                self.trial(hours=hours, hdmi=hdmi)
            self.assertEqual(str(cm.exception), err, (hours, hdmi))
        self.assertFalse(os.path.lexists(self.t))
        self.trial(hours=24)
        with self.assertRaises(ValueError) as cm:                           # jamais de prolongation silencieuse
            self.trial()
        self.assertEqual(str(cm.exception), "trial_exists")
        os.unlink(self.t)
        promotion.write(self.m, manifest=self.man, uid_ok=self.ok, hdmi_audio=True)   # déjà promu sur l'HDMI
        with self.assertRaises(ValueError) as cm:
            self.trial()
        self.assertEqual(str(cm.exception), "already_promoted")
        self.base()
        with open(self.man, "a") as f:                                      # livraison invérifiable
            f.write("pas une ligne\n")
        with self.assertRaises(ValueError) as cm:
            self.trial()
        self.assertEqual(str(cm.exception), "delivery_unverified")
        self.assertFalse(os.path.lexists(self.t))

    def test_strict_expiry_and_future(self):
        self.base()
        doc = self.trial(hours=4)
        self.assertEqual(self.tcheck(now=doc["at"]), "active")
        self.assertEqual(self.tcheck(now=doc["expires"] - 1), "active")
        self.assertEqual(self.tcheck(now=doc["expires"]), "expired")
        self.assertEqual(self.tcheck(now=doc["expires"] + 86400 * 30), "expired")
        self.assertEqual(self.tcheck(now=doc["at"] - 1), "future")       # horloge revenue en arrière : refus
        self.assertEqual(self.state(now=doc["expires"])["gate"], "stale")
        os.unlink(self.t)
        self.trial(hours=4, now=int(__import__("time").time()) + 3600)    # émis « dans une heure »
        self.assertEqual(promotion.trial_check(self.t, self.m, self.ok, self.man, hdmi_audio=True), "future")

    def test_malformed_or_unsafe_trial_refused(self):
        self.base()
        good = self.trial()
        bads = [dict(good, extra=1), {k: v for k, v in good.items() if k != "base"}, dict(good, at=True),
                dict(good, expires=float(good["expires"])), dict(good, expires=good["at"] + 24 * 3600 + 1),
                dict(good, expires=good["at"]), dict(good, expires=good["at"] - 10), dict(good, field_validated=True),
                dict(good, promoted=True), dict(good, trial=1), dict(good, hdmi_audio=False), dict(good, kind="x"),
                dict(good, code="AB" * 32), dict(good, base=good["base"][:-1]), dict(good, version=30),
                dict(good, at=str(good["at"])), dict(good, at=True, expires=3600), dict(good, at=0, expires=True),
                [good], "trial"]
        for bad in bads:
            write_json(self.t, bad)
            self.assertEqual(self.tcheck(), "invalid", bad)
            self.assertNotEqual(self.state()["gate"], "trial")
        for raw in (b"", b"{", b"[" * 100000 + b"]" * 100000, b"\xff"):
            with open(self.t, "wb") as f:
                f.write(raw[:4000])
            self.assertIn(self.tcheck(), ("invalid", "unsafe"))
        write_json(self.t, good)
        self.assertEqual(self.tcheck(), "active")
        for mode in (0o664, 0o666, 0o646):
            os.chmod(self.t, mode)
            self.assertEqual(self.tcheck(), "unsafe", oct(mode))
        os.chmod(self.t, 0o644)
        hard = os.path.join(self.d, "hard")
        os.link(self.t, hard)
        self.assertEqual(self.tcheck(), "unsafe")
        os.unlink(hard)
        self.assertEqual(promotion.trial_check(self.t, self.m, (os.geteuid() + 7,), self.man, hdmi_audio=True,
                                               now=T0 + 60), "unsafe")
        os.rename(self.t, hard)
        os.symlink(hard, self.t)
        self.assertEqual(self.tcheck(), "unsafe")
        os.unlink(self.t)
        os.mkfifo(self.t)
        self.assertEqual(self.tcheck(), "unsafe")                            # jamais bloqué

    def test_base_must_remain_byte_identical(self):
        self.base()
        self.trial()
        orig = read(self.m, "rb")
        write_json(self.m, dict(OLD, at=OLD["at"] + 1))                    # même sens, autres octets
        self.assertEqual(self.tcheck(), "base_changed")
        with open(self.m, "wb") as f:
            f.write(orig)
        self.assertEqual(self.tcheck(), "active")
        os.unlink(self.m)
        self.assertEqual(self.tcheck(), "base_changed")
        self.assertEqual(self.state()["gate"], "missing")

    def test_bound_to_exact_version_and_whole_delivery(self):
        self.base()
        self.trial()
        self.assertEqual(self.tcheck(version="0.7.30"), "stale")
        self.assertIn("opentv_pi/hdmi_handoff.py", promotion.REQUIRED)
        for rel in ("opt/opentv/lib/opentv_pi/hdmi_handoff.py", "opt/opentv/lib/opentv_pi/playerd.py",
                    "opt/opentv/share/ui/tv.js", "opt/opentv/README.md"):
            full = os.path.join(self.root, rel)
            orig = read(full, "rb")
            with open(full, "ab") as f:
                f.write(b"\n# changement\n")
            self.assertEqual(self.tcheck(), "stale", rel)
            self.assertEqual(self.tcheck(verify_files=False), "active", rel)   # contrôleur : manifeste root seul
            with open(full, "wb") as f:
                f.write(orig)
            self.assertEqual(self.tcheck(), "active", rel)
        lines = read(self.man).splitlines()
        with open(self.man, "w") as f:                                      # hdmi_handoff.py absent : incomplet
            f.write("\n".join(x for x in lines if not x.endswith("/hdmi_handoff.py")) + "\n")
        self.assertIsNone(promotion.code_digest(self.man, uid_ok=self.ok))
        self.assertEqual(self.tcheck(), "stale")


class TestPromotionHdmiBinding(Fixture):
    def test_new_promotions_record_hdmi_and_legacy_means_false(self):
        legacy = dict(promotion.document(self.man, uid_ok=self.ok))
        del legacy["hdmi_audio"]
        write_json(self.m, legacy)
        chk = lambda h: promotion.check(self.m, self.ok, self.man, hdmi_audio=h)   # noqa: E731
        self.assertEqual((chk(False), chk(True)), ("promoted", "hdmi_mismatch"))
        promotion.write(self.m, manifest=self.man, uid_ok=self.ok, hdmi_audio=True)
        self.assertIs(json.loads(read(self.m))["hdmi_audio"], True)
        self.assertEqual((chk(True), chk(False)), ("promoted", "hdmi_mismatch"))
        promotion.write(self.m, manifest=self.man, uid_ok=self.ok)
        self.assertIs(json.loads(read(self.m))["hdmi_audio"], False)
        for bad in ("yes", 1, None):
            write_json(self.m, dict(legacy, hdmi_audio=bad))
            self.assertEqual(chk(True), "invalid", bad)
        # même livraison, opt-in HDMI ajouté : promotion d'avant = base d'essai authentique
        write_json(self.m, legacy)
        self.trial()
        self.assertEqual(self.state(), {"gate": "trial", "promotion": "hdmi_mismatch", "trial": "active", "owner": "missing"})


class TestSameStateServicePlayerCli(Fixture):
    def setUp(self):
        super().setUp()
        trust_test_user(self)
        self.env = os.path.join(self.d, "opentv.env")
        self.write_env("1")
        self.calls = []
        calls = self.calls

        class PC:
            def __init__(self, path, timeout=3.0):
                pass

            def call(self, req, timeout=None):
                calls.append(req)
                return {"ok": True, "gone": True}
        self.PC = PC

    def write_env(self, hdmi):
        with open(self.env, "w") as f:
            f.write("OPENTV_PLAYBACK_MARKER=%s\nOPENTV_INSTALL_MANIFEST=%s\nOPENTV_PLAYER_SOCKET=%s\n"
                    "OPENTV_SOURCE_FILE=%s\nOPENTV_KIOSK_HDMI_AUDIO=%s\n"
                    % (self.m, self.man, os.path.join(self.d, "p.sock"), os.path.join(self.d, "nope"), hdmi))

    def cli(self, *args, root=True, environ=None):
        buf = io.StringIO()
        env = {k: v for k, v in os.environ.items() if not k.startswith("OPENTV_")}
        env.update(environ or {})
        with mock.patch("os.geteuid", return_value=0 if root else 1000), \
                mock.patch("opentv_pi.playerclient.PlayerClient", self.PC), \
                mock.patch.object(fsutil.os, "fchown", lambda *a: None), mock.patch.dict(os.environ, env, clear=True), \
                contextlib.redirect_stdout(buf):
            code = cli.main(["playback"] + list(args) + ["--env", self.env])
        text = buf.getvalue()
        return code, json.loads(text[text.rindex("{\n"):])

    def player_gate(self):
        """La VRAIE porte passée par `opentv-pi player-daemon` au contrôleur (playerd.serve capturé)."""
        got = {}
        with mock.patch.object(playerd, "serve", lambda *a, **kw: got.update(kw)), \
                mock.patch.object(cli, "_uids", lambda *u: {0}), mock.patch("signal.signal"):
            self.assertEqual(cli.main(["player-daemon", "--env", self.env]), 0)
        return got["gate"]

    def test_cli_trial_lifecycle_promote_demote_and_player_agreement(self):
        code, out = self.cli("trial", "--hours", "4")
        self.assertEqual((code, out["error"]), (1, "no_field_base"))          # aucune vraie base : refus
        self.assertFalse(os.path.lexists(self.t))
        h = self.base()
        gate = self.player_gate()
        self.assertFalse(gate())
        code, out = self.cli("trial", "--hours", "4", root=False)
        self.assertEqual((code, out["error"]), (2, "root_required"))
        for bad in ([], ["--hours", "25"], ["--hours", "0"]):
            code, out = self.cli("trial", *bad)
            self.assertEqual((code, out["error"]), (1, "bad_hours"), bad)
        self.write_env("0")                                                   # opt-in absent du fichier des unités
        code, out = self.cli("trial", "--hours", "4", environ={"OPENTV_KIOSK_HDMI_AUDIO": "1"})
        self.assertEqual((code, out["error"]), (1, "hdmi_opt_in_required"))
        self.write_env("1")
        code, out = self.cli("trial", "--hours", "4")
        self.assertEqual(code, 0, out)
        self.assertEqual((out["gate"], out["trial"], out["promotion"], out["field_validated"]),
                         ("trial", "active", "stale", False))
        self.assertEqual(out["trial_expires_at"] - json.loads(read(self.t))["at"], 4 * 3600)
        self.assertTrue(gate())                                               # contrôleur : même état
        code, out = self.cli("status", root=False)                            # lecture seule, sans root
        self.assertEqual((code, out["gate"], out["field_validated"], out["available"]), (0, "trial", False, False))
        code, out = self.cli("trial", "--hours", "4")
        self.assertEqual(out["error"], "trial_exists")
        # trial-end : essai seul retiré, promotion antérieure intacte, séance d'essai fermée
        code, out = self.cli("trial-end")
        self.assertEqual((code, out["removed"], out["session_closed"], out["gate"]), (0, True, True, "stale"))
        self.assertIn({"op": "close_all", "reason": "trial_ended"}, self.calls)
        self.assertEqual(sha(self.m), h)
        self.assertFalse(gate())
        # promote HDMI sans essai actif : refus, rien n'est écrit
        code, out = self.cli("promote", "--field-validated")
        self.assertEqual((code, out["error"], out["trial"]), (1, "field_trial_required", "missing"))
        self.assertEqual(sha(self.m), h)
        code, out = self.cli("promote")
        self.assertEqual((code, out["error"]), (2, "field_validation_required"))
        self.cli("trial", "--hours", "2")
        code, out = self.cli("promote", "--field-validated")
        self.assertEqual(code, 0, out)
        self.assertEqual((out["promotion"], out["trial"], out["gate"], out["field_validated"]),
                         ("promoted", "missing", "promoted", True))
        self.assertIs(json.loads(read(self.m))["hdmi_audio"], True)
        self.assertFalse(os.path.lexists(self.t))
        self.assertTrue(gate())
        code, out = self.cli("trial", "--hours", "4")
        self.assertEqual(out["error"], "already_promoted")
        # demote retire les deux témoins
        self.base()
        self.cli("trial", "--hours", "4")
        code, out = self.cli("demote")
        self.assertEqual((code, out["removed"], out["trial_removed"], out["gate"]), (0, True, True, "missing"))
        self.assertFalse(os.path.lexists(self.m) or os.path.lexists(self.t))
        self.assertIn({"op": "close_all", "reason": "demoted"}, self.calls)
        self.assertFalse(gate())

    def test_expired_trial_closes_player_gate_and_promote_refused(self):
        self.base()
        self.cli("trial", "--hours", "1")
        gate = self.player_gate()
        self.assertTrue(gate())
        later = json.loads(read(self.t))["expires"]
        with mock.patch.object(promotion.time, "time", return_value=later):
            self.assertFalse(gate())
            code, out = self.cli("status")
            self.assertEqual((out["trial"], out["gate"]), ("expired", "stale"))
            code, out = self.cli("promote", "--field-validated")
            self.assertEqual((code, out["error"], out["trial"]), (1, "field_trial_required", "expired"))

    def test_legacy_promote_without_hdmi_unchanged(self):
        self.write_env("0")
        code, out = self.cli("promote", "--field-validated")
        self.assertEqual((code, out["promotion"], out["gate"]), (0, "promoted", "promoted"))
        self.assertIs(json.loads(read(self.m))["hdmi_audio"], False)
        code, out = self.cli("trial", "--hours", "4")
        self.assertEqual(out["error"], "hdmi_opt_in_required")
        self.write_env("1")                                                   # opt-in ajouté : promotion d'avant fermée
        code, out = self.cli("status")
        self.assertEqual((out["promotion"], out["gate"]), ("hdmi_mismatch", "hdmi_mismatch"))
        self.assertFalse(self.player_gate()())

    def test_service_exposes_watch_during_trial_and_closes_on_expiry(self):
        d = self.d
        a = make_app(self, OPENTV_SOURCE_FILE=write_env(d, OK_ENV), OPENTV_PLAYBACK_MARKER=self.m,
                     OPENTV_PLAYER_SOCKET=os.path.join(d, "none.sock"), OPENTV_INSTALL_MANIFEST=self.man,
                     OPENTV_KIOSK_HDMI_AUDIO="1")
        self.assertTrue(a.playback.ready.wait(5))
        config.save_device(a.cfg, {"name": "Salon"})
        a.reload_device()
        a.playback.source = FakeSource()
        a.playback.client = c = FakeClient()
        self.base()
        a.playback.refresh(force=True)
        self.assertFalse(a.tv_state()["playback"]["available"])
        self.assertEqual(a.playback.gate_status, "stale")
        uid = a.tv_foryou()["rows"][0]["items"][0]["id"]
        self.assertEqual(a.tv_play(uid), (False, "unavailable"))
        self.assertEqual([r for r in c.reqs if r["op"] == "open"], [])
        doc = promotion.trial_write(self.t, self.m, self.man, hours=1, hdmi_audio=True)
        a.playback.refresh(force=True)
        self.assertEqual(a.playback.gate_status, "trial")
        self.assertTrue(a.tv_state()["playback"]["available"])
        self.assertNotIn("trial", json.dumps(a.tv_state()["playback"]))      # UI inchangée : rien de nouveau exposé
        self.assertEqual(a.tv_play(uid), (True, None))
        wait_state(a.playback, ("playing",))
        with mock.patch.object(promotion.time, "time", return_value=doc["expires"]):   # échéance pendant la lecture
            a.playback.refresh(force=True)
            v = wait_state(a.playback, ("closed",))
            self.assertEqual((v["state"], v["reason"]), ("closed", "demoted"))
            self.assertFalse(a.tv_state()["playback"]["available"])
            self.assertEqual(a.tv_play(uid)[0], False)
        self.assertTrue(any(x.get("event") == "playback_gate" and x.get("status") == "trial" for x in a.test_logs))

    def test_playback_machine_accepts_only_open_gates(self):
        self.assertEqual(pbmod.GATE_OPEN, promotion.OPEN)
        for st, ok in (("promoted", True), ("trial", True), ("stale", False), ("hdmi_mismatch", False),
                       ("missing", False), (True, True), (False, False)):
            p = pbmod.Playback(FakeSource(), FakeClient(), poll_s=0.01, gate=lambda st=st: st)
            p.refresh(force=True)
            self.assertEqual(p.view()["available"], ok, st)
            self.assertEqual(p.start("films/101", ITEM)[0], ok, st)


class TestInstallNeverCreatesTrialAndRollback(Root):
    TRIAL = "etc/opentv/playback-field-trial"
    PROMO = "etc/opentv/playback-promoted"

    def test_install_reinstall_uninstall_and_previous_delivery_rollback(self):
        r = self.root()
        self.install(r)
        j = lambda *a: os.path.join(r, *a)   # noqa: E731
        man = j("opt/opentv/MANIFEST.sha256")
        text = read(man)
        self.assertIn("/opt/opentv/lib/opentv_pi/hdmi_handoff.py", text)
        self.assertNotIn("playback-field-trial", text)
        self.assertFalse(os.path.lexists(j(self.TRIAL)) or os.path.lexists(j(self.PROMO)))
        ok = (0, os.geteuid())
        # livraison A promue sur le terrain (sans HDMI), puis livraison B (playerd modifié) installée par-dessus
        write_json(j(self.PROMO), promotion.document(man, uid_ok=ok, root=r))
        base = sha(j(self.PROMO))
        st = lambda: promotion.state(j(self.PROMO), man, True, uid_ok=ok, root=r)   # noqa: E731
        repo = self.root()
        script_b = copy_repo(repo)
        with open(os.path.join(repo, "scripts/pi4/opentv_pi/playerd.py"), "a") as f:
            f.write("\n# livraison B\n")
        out = self.install(r, script=script_b).stdout.decode()
        self.assertNotIn("essai terrain HDMI présent", out)
        self.assertFalse(os.path.lexists(j(self.TRIAL)))                    # jamais créé par l'installation
        self.assertEqual(st(), {"gate": "stale", "promotion": "stale", "trial": "missing", "owner": "missing"})
        promotion.trial_write(j(self.TRIAL), j(self.PROMO), man, hours=4, hdmi_audio=True, uid_ok=ok, root=r)
        self.assertEqual(st()["gate"], "trial")
        tbytes = read(j(self.TRIAL), "rb")
        out = self.install(r, script=script_b).stdout.decode()               # réinstallation identique de B
        self.assertIn("essai terrain HDMI présent", out)
        self.assertEqual(read(j(self.TRIAL), "rb"), tbytes)                  # ni recréé ni prolongé
        self.assertEqual(st()["gate"], "trial")
        # rollback opérateur : trial-end (essai seul), puis réinstallation de A ⇒ promotion d'origine rouverte
        self.assertTrue(promotion.remove(j(self.TRIAL)))
        self.install(r)
        self.assertEqual(sha(j(self.PROMO)), base)
        self.assertEqual(promotion.check(j(self.PROMO), ok, man, root=r), "promoted")
        self.assertEqual(promotion.state(j(self.PROMO), man, False, uid_ok=ok, root=r)["gate"], "promoted")
        # désinstallation (sans --purge) : promotion ET essai retirés
        promotion.trial_write(j(self.TRIAL), j(self.PROMO), man, hours=1, hdmi_audio=True, uid_ok=ok, root=r)
        out = self.uninstall(r).stdout.decode()
        self.assertIn("essai terrain retiré", out)
        self.assertFalse(os.path.lexists(j(self.TRIAL)) or os.path.lexists(j(self.PROMO)))

    def test_muse_units_mask_trial_marker_too(self):
        for u in ("opentv-muse.service", "opentv-muse-pair.service"):
            text = read(os.path.join(PI4, "systemd", u))
            self.assertIn("-/etc/opentv/playback-field-trial", text, u)
        self.assertEqual(config.Config({}).playback_trial, "/etc/opentv/playback-field-trial")
        self.assertEqual(promotion.trial_path(), "/etc/opentv/playback-field-trial")
        # install.sh ne fait que lire l'essai (message) ; seul uninstall.sh le retire
        ins = [x for x in read(INSTALL).splitlines() if "playback-field-trial" in x and not x.lstrip().startswith("#")]
        self.assertTrue(ins and all(x.lstrip().startswith("if [ -e") for x in ins), ins)
        self.assertIn('act rm -f -- "$TRIAL"', read(UNINSTALL))


if __name__ == "__main__":
    unittest.main()
