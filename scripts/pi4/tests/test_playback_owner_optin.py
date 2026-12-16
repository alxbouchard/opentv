"""Opt-in du propriétaire pour « Regarder » (0.7.35) : décision root SANS échéance, distincte de la promotion terrain
et de l'essai HDMI borné, jamais une validation (field_validated:false).

Témoin /etc/opentv/playback-owner-optin (root 0644, jamais livré ni écrit par install.sh ⇒ OFF par défaut) : vraie
promotion antérieure intacte (empreinte), livraison entière vérifiée, version exacte, même opt-in HDMI ; aucune horloge
lue. Même état pour le service, le contrôleur du lecteur et la CLI. owner-carry : report ciblé après une mise à jour
SEULEMENT si aucun fichier du lecteur n'a changé (sinon player_changed + liste). owner-disable / demote / uninstall le
retirent. Il ne remplace jamais l'essai exigé par `promote --field-validated`.
"""
import contextlib
import hashlib
import io
import json
import os
import shutil
import stat
import tempfile
import time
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
YEARS = 20 * 365 * 86400


def write_json(path, doc, mode=0o644):
    with open(path, "w") as f:
        f.write(json.dumps(doc, sort_keys=True) + "\n")
    os.chmod(path, mode)


def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def remanifest(man, root="/"):
    """Nouvelle livraison simulée : manifeste recalculé (mêmes chemins) d'après les fichiers actuels."""
    out = []
    for line in read(man).splitlines():
        if line.strip():
            p = line.split("  ", 1)[1]
            out.append("%s  %s" % (sha(os.path.join(root, p.lstrip("/"))), p))
    with open(man, "w") as f:
        f.write("\n".join(out) + "\n")
    os.chmod(man, 0o644)


class Fixture(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="otvowner", dir="/tmp")
        self.addCleanup(shutil.rmtree, self.d, True)
        self.m = os.path.join(self.d, "playback-promoted")
        self.t = promotion.trial_path(self.m)
        self.o = promotion.owner_path(self.m)
        self.root = os.path.join(self.d, "root")
        self.man = install_delivery(self.root)
        self.ok = (0, os.geteuid())

    def base(self, doc=OLD):
        write_json(self.m, doc)          # vraie promotion terrain d'une livraison antérieure (caduque ici)
        return sha(self.m)

    def enable(self, hdmi=True, **kw):
        return promotion.owner_write(self.o, self.m, self.man, hdmi_audio=hdmi, uid_ok=self.ok, **kw)

    def carry(self, hdmi=True, **kw):
        return promotion.owner_carry(self.o, self.m, self.man, hdmi_audio=hdmi, uid_ok=self.ok, **kw)

    def ocheck(self, hdmi=True, **kw):
        return promotion.owner_check(self.o, self.m, self.ok, self.man, hdmi_audio=hdmi, **kw)

    def state(self, hdmi=True, now=T0 + 60, **kw):
        return promotion.state(self.m, self.man, hdmi, trial=self.t, now=now, uid_ok=self.ok, **kw)

    def touch(self, rel):
        with open(os.path.join(self.root, rel), "ab") as f:
            f.write(b"\n# livraison suivante\n")


class TestOwnerMarker(Fixture):
    def test_off_by_default_and_opens_distinct_gate(self):
        self.assertEqual(promotion.OWNER_NAME, "playback-owner-optin")
        self.assertEqual(config.Config({}).playback_owner, "/etc/opentv/playback-owner-optin")
        self.assertEqual(promotion.owner_path(), "/etc/opentv/playback-owner-optin")
        h = self.base()
        self.assertEqual(self.state(), {"gate": "stale", "promotion": "stale", "trial": "missing", "owner": "missing"})
        doc, wrote = self.enable()
        self.assertTrue(wrote)
        self.assertEqual(stat.S_IMODE(os.stat(self.o).st_mode), 0o644)
        self.assertEqual(set(doc), promotion.OWNER_KEYS)
        self.assertNotIn("expires", doc)                                        # aucune échéance
        self.assertEqual((doc["owner_opt_in"], doc["promoted"], doc["field_validated"], doc["trial"],
                          doc["hdmi_audio"], doc["base"], doc["version"], doc["carried_from"]),
                         (True, False, False, False, True, h, promotion.VERSION, None))
        self.assertEqual(set(doc["player"]), set(promotion.PLAYER_FILES))
        self.assertNotIn("opentv_pi/__init__.py", promotion.PLAYER_FILES)
        self.assertEqual(self.state(), {"gate": "owner", "promotion": "stale", "trial": "missing", "owner": "active"})
        self.assertEqual(sha(self.m), h)                                        # promotion antérieure intacte
        self.assertFalse(os.path.lexists(self.t))                               # aucun essai créé
        b = read(self.o, "rb")
        self.assertEqual(self.enable(), (doc, False))                           # déjà actif : aucune réécriture
        self.assertEqual(read(self.o, "rb"), b)

    def test_no_clock_is_ever_read(self):
        self.base()
        self.enable(now=T0)
        for t in (0, T0 - YEARS, T0 + YEARS, 2 ** 40):
            with mock.patch.object(promotion.time, "time", return_value=t):
                self.assertEqual(self.ocheck(), "active", t)
                self.assertEqual(promotion.state(self.m, self.man, True, trial=self.t, uid_ok=self.ok)["gate"], "owner")
        with mock.patch.object(promotion.time, "time", side_effect=AssertionError("horloge lue")):
            self.assertEqual(self.ocheck(), "active")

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
            with self.assertRaises(promotion.OwnerRefused) as cm:
                self.enable()
            self.assertEqual(str(cm.exception), "no_field_base", bad)
            self.assertFalse(os.path.lexists(self.o))
        # un essai seul (sans promotion antérieure) n'est jamais une base
        self.base()
        for mode in (0o664, 0o666):
            os.chmod(self.m, mode)
            with self.assertRaises(promotion.OwnerRefused):
                self.enable()
        os.chmod(self.m, 0o644)
        with self.assertRaises(promotion.OwnerRefused) as cm:                 # propriétaire non admis (root seul)
            promotion.owner_write(self.o, self.m, self.man, hdmi_audio=True, uid_ok=(os.geteuid() + 7,))
        self.assertEqual(str(cm.exception), "no_field_base")
        self.assertFalse(os.path.lexists(self.o))

    def test_other_write_refusals(self):
        self.base()
        for hdmi in (None, 1, "1"):
            with self.assertRaises(promotion.OwnerRefused) as cm:
                self.enable(hdmi=hdmi)
            self.assertEqual(str(cm.exception), "bad_hdmi")
        promotion.write(self.m, manifest=self.man, uid_ok=self.ok, hdmi_audio=True)   # déjà promu : inutile
        with self.assertRaises(promotion.OwnerRefused) as cm:
            self.enable()
        self.assertEqual(str(cm.exception), "already_promoted")
        self.base()
        self.touch("opt/opentv/README.md")                                     # fichier livré modifié localement
        with self.assertRaises(promotion.OwnerRefused) as cm:
            self.enable()
        self.assertEqual(str(cm.exception), "delivery_unverified")
        self.assertFalse(os.path.lexists(self.o))

    def test_hdmi_binding_both_ways(self):
        self.base()
        self.enable(hdmi=True)
        self.assertEqual(self.ocheck(hdmi=False), "hdmi_mismatch")
        self.assertEqual(self.state(hdmi=False)["gate"], "stale")
        os.unlink(self.o)
        self.enable(hdmi=False)
        self.assertEqual((self.ocheck(hdmi=False), self.ocheck(hdmi=True)), ("active", "hdmi_mismatch"))

    def test_base_must_remain_byte_identical(self):
        self.base()
        self.enable()
        orig = read(self.m, "rb")
        write_json(self.m, dict(OLD, at=OLD["at"] + 1))                    # même sens, autres octets
        self.assertEqual(self.ocheck(), "base_changed")
        with open(self.m, "wb") as f:
            f.write(orig)
        self.assertEqual(self.ocheck(), "active")
        os.unlink(self.m)
        self.assertEqual(self.ocheck(), "base_changed")
        self.assertEqual(self.state()["gate"], "missing")

    def test_bound_to_exact_version_and_whole_delivery(self):
        self.base()
        self.enable()
        self.assertEqual(self.ocheck(version="0.7.99"), "stale")
        for rel in ("opt/opentv/lib/opentv_pi/hdmi_handoff.py", "opt/opentv/lib/opentv_pi/playerd.py",
                    "opt/opentv/share/ui/tv.js", "opt/opentv/README.md"):
            full = os.path.join(self.root, rel)
            orig = read(full, "rb")
            self.touch(rel)
            self.assertEqual(self.ocheck(), "stale", rel)                       # service et CLI : chaque fichier
            self.assertEqual(self.ocheck(verify_files=False), "active", rel)   # contrôleur : manifeste root seul
            with open(full, "wb") as f:
                f.write(orig)
            self.assertEqual(self.ocheck(), "active", rel)
        lines = read(self.man).splitlines()
        with open(self.man, "w") as f:                                      # playerd.py absent : incomplet
            f.write("\n".join(x for x in lines if not x.endswith("/playerd.py")) + "\n")
        self.assertEqual(self.ocheck(), "stale")
        self.assertEqual(self.ocheck(verify_files=False), "stale")

    def test_malformed_or_unsafe_marker_refused(self):
        self.base()
        good, _ = self.enable()
        pl = dict(good["player"])
        k0 = sorted(pl)[0]
        bads = [dict(good, extra=1), {k: v for k, v in good.items() if k != "base"},
                dict(good, expires=good["at"] + 3600), dict(good, field_validated=True), dict(good, promoted=True),
                dict(good, trial=True), dict(good, owner_opt_in=1), dict(good, hdmi_audio="yes"),
                dict(good, kind="hdmi-field-trial"), dict(good, code="AB" * 32), dict(good, base=good["base"][:-1]),
                dict(good, version=35), dict(good, version=""), dict(good, at=True), dict(good, at=str(good["at"])),
                dict(good, carried_from=7), dict(good, carried_from=""), dict(good, player=[]),
                dict(good, player={k: v for k, v in pl.items() if k != k0}), dict(good, player=dict(pl, extra="0" * 64)),
                dict(good, player=dict(pl, **{k0: "zz"})),
                dict(good, player=dict(pl, **{k0: "0" * 64})),          # même livraison, condensé incohérent
                [good], "owner"]
        for bad in bads:
            write_json(self.o, bad)
            self.assertEqual(self.ocheck(), "invalid", bad if not isinstance(bad, dict) else set(bad) ^ set(good))
            self.assertNotEqual(self.state()["gate"], "owner")
        for raw in (b"", b"{", b"[" * 100000 + b"]" * 100000, b"\xff"):
            with open(self.o, "wb") as f:
                f.write(raw[:16000])
            self.assertIn(self.ocheck(), ("invalid", "unsafe"))
        write_json(self.o, good)
        self.assertEqual(self.ocheck(), "active")
        for mode in (0o664, 0o666, 0o646):
            os.chmod(self.o, mode)
            self.assertEqual(self.ocheck(), "unsafe", oct(mode))
        os.chmod(self.o, 0o644)
        hard = os.path.join(self.d, "hard")
        os.link(self.o, hard)
        self.assertEqual(self.ocheck(), "unsafe")
        os.unlink(hard)
        self.assertEqual(promotion.owner_check(self.o, self.m, (os.geteuid() + 7,), self.man, hdmi_audio=True),
                         "unsafe")
        os.rename(self.o, hard)
        os.symlink(hard, self.o)
        self.assertEqual(self.ocheck(), "unsafe")
        os.unlink(self.o)
        os.mkfifo(self.o)
        self.assertEqual(self.ocheck(), "unsafe")                            # jamais bloqué


class TestIndependentOfTrialAndPromotion(Fixture):
    def test_trial_expiry_leaves_owner_gate_and_neither_touches_the_other(self):
        h = self.base()
        trial = promotion.trial_write(self.t, self.m, self.man, hours=24, hdmi_audio=True, uid_ok=self.ok, now=T0)
        tbytes = read(self.t, "rb")
        self.enable()                                                          # opt-in pendant un essai actif
        self.assertEqual(read(self.t, "rb"), tbytes)                           # essai jamais prolongé ni modifié
        self.assertEqual(self.state(), {"gate": "trial", "promotion": "stale", "trial": "active", "owner": "active"})
        for later in (trial["expires"], trial["expires"] + YEARS):            # échéance hypothétique de l'essai
            self.assertEqual(self.state(now=later),
                             {"gate": "owner", "promotion": "stale", "trial": "expired", "owner": "active"})
        self.assertEqual(read(self.t, "rb"), tbytes)                           # jamais renouvelé
        os.unlink(self.t)                                                      # trial-end : opt-in intact
        self.assertEqual(self.state()["gate"], "owner")
        obytes = read(self.o, "rb")
        promotion.trial_write(self.t, self.m, self.man, hours=2, hdmi_audio=True, uid_ok=self.ok, now=T0)
        self.assertEqual(read(self.o, "rb"), obytes)                           # un nouvel essai reste possible
        self.assertEqual(sha(self.m), h)
        # une vraie promotion ultérieure ouvre « promoted » ; l'opt-in, lié à l'ancienne base, se ferme
        promotion.write(self.m, manifest=self.man, uid_ok=self.ok, hdmi_audio=True)
        self.assertEqual(self.state()["gate"], "promoted")
        self.assertEqual(self.ocheck(), "base_changed")

    def test_gate_open_set_and_playback_machine(self):
        self.assertEqual(promotion.OPEN, ("promoted", "trial", "owner"))
        self.assertEqual(pbmod.GATE_OPEN, promotion.OPEN)
        for st, ok in (("owner", True), ("base_changed", False), ("hdmi_mismatch", False), ("invalid", False)):
            p = pbmod.Playback(FakeSource(), FakeClient(), poll_s=0.01, gate=lambda st=st: st)
            p.refresh(force=True)
            self.assertEqual(p.view()["available"], ok, st)
            self.assertNotIn("owner", json.dumps(p.view()))                    # UI : rien de nouveau exposé


class TestCarry(Fixture):
    def test_source_resolution_change_requires_a_new_owner_decision(self):
        self.base()
        self.enable(version="0.9.2")
        before = read(self.o, "rb")
        changed = ["opentv_pi/playback.py", "opentv_pi/source.py"]
        for module in changed:
            self.touch("opt/opentv/lib/" + module)
        remanifest(self.man)
        with self.assertRaises(promotion.OwnerRefused) as cm:
            self.carry(version="0.9.3")
        self.assertEqual(str(cm.exception), "player_changed")
        self.assertEqual(sorted(cm.exception.changed), changed)
        self.assertEqual(read(self.o, "rb"), before)
        self.assertEqual(self.ocheck(version="0.9.3"), "stale")

    def test_simple_update_carried_player_change_refused(self):
        h = self.base()
        first, _ = self.enable(version="0.7.35")
        self.touch("opt/opentv/README.md")                                     # mise à jour hors lecteur
        remanifest(self.man)
        self.assertEqual(self.ocheck(version="0.7.36"), "stale")              # jamais rouvert tout seul
        doc, wrote = self.carry(version="0.7.36")
        self.assertTrue(wrote)
        self.assertEqual((doc["carried_from"], doc["version"], doc["field_validated"], doc["base"]),
                         ("0.7.35", "0.7.36", False, h))
        self.assertEqual(doc["player"], first["player"])
        self.assertEqual(self.ocheck(version="0.7.36"), "active")
        self.assertEqual(self.carry(version="0.7.36"), (doc, False))          # idempotent
        # mise à jour qui modifie le lecteur : refus, témoin inchangé, porte fermée
        before = read(self.o, "rb")
        self.touch("opt/opentv/lib/opentv_pi/playerd.py")
        self.touch("opt/opentv/share/ui/tv.js")
        remanifest(self.man)
        with self.assertRaises(promotion.OwnerRefused) as cm:
            self.carry(version="0.7.37")
        self.assertEqual((str(cm.exception), cm.exception.changed),
                         ("player_changed", ["opentv_pi/playerd.py", "ui/tv.js"]))
        self.assertEqual(read(self.o, "rb"), before)
        self.assertEqual(self.ocheck(version="0.7.37"), "stale")
        # nouvelle décision explicite seulement
        doc, wrote = self.enable(version="0.7.37")
        self.assertEqual((wrote, doc["carried_from"]), (True, None))

    def test_carry_refusals(self):
        with self.assertRaises(promotion.OwnerRefused) as cm:
            self.carry()
        self.assertEqual(str(cm.exception), "no_owner_opt_in")                # jamais de création par report
        self.assertFalse(os.path.lexists(self.o))
        self.base()
        self.enable(version="0.7.35")
        good = json.loads(read(self.o))
        self.touch("opt/opentv/README.md")
        remanifest(self.man)
        for bad, err in ((dict(good, field_validated=True), "owner_invalid"),):
            write_json(self.o, bad)
            with self.assertRaises(promotion.OwnerRefused) as cm:
                self.carry(version="0.7.36")
            self.assertEqual(str(cm.exception), err)
        os.chmod(self.o, 0o666)
        with self.assertRaises(promotion.OwnerRefused) as cm:
            self.carry(version="0.7.36")
        self.assertEqual(str(cm.exception), "owner_unsafe")
        write_json(self.o, good)
        with self.assertRaises(promotion.OwnerRefused) as cm:                 # configuration HDMI changée
            self.carry(hdmi=False, version="0.7.36")
        self.assertEqual(str(cm.exception), "hdmi_mismatch")
        orig = read(self.m, "rb")
        write_json(self.m, dict(OLD, at=OLD["at"] + 1))                        # autre base terrain
        with self.assertRaises(promotion.OwnerRefused) as cm:
            self.carry(version="0.7.36")
        self.assertEqual(str(cm.exception), "base_changed")
        with open(self.m, "wb") as f:
            f.write(orig)
        self.touch("opt/opentv/share/ui/tv.css")                              # livraison invérifiable
        with self.assertRaises(promotion.OwnerRefused) as cm:
            self.carry(version="0.7.36")
        self.assertEqual(str(cm.exception), "delivery_unverified")
        self.assertEqual(json.loads(read(self.o)), good)


class TestCliServicePlayer(Fixture):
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

    def test_cli_lifecycle_expiry_restart_revocation(self):
        code, out = self.cli("owner-enable", "--accept-unvalidated")
        self.assertEqual((code, out["error"]), (1, "no_field_base"))
        self.assertFalse(os.path.lexists(self.o))
        h = self.base()
        code, out = self.cli("owner-enable", "--accept-unvalidated", root=False)
        self.assertEqual((code, out["error"]), (2, "root_required"))
        code, out = self.cli("owner-enable")
        self.assertEqual((code, out["error"]), (2, "owner_ack_required"))      # décision explicite exigée
        self.assertFalse(os.path.lexists(self.o))
        code, out = self.cli("status", root=False)
        self.assertEqual((out["owner"], out["owner_opt_in"], out["gate"], out["available"]),
                         ("missing", False, "stale", False))
        # essai 1 h (comme au salon), puis opt-in
        self.assertEqual(self.cli("trial", "--hours", "1")[0], 0)
        code, out = self.cli("owner-enable", "--accept-unvalidated")
        self.assertEqual(code, 0, out)
        self.assertEqual((out["gate"], out["owner"], out["owner_opt_in"], out["trial"], out["field_validated"],
                          out["promotion"], out["written"], out["carried_from"]),
                         ("trial", "active", True, "active", False, "stale", True, None))
        gate = self.player_gate()
        self.assertTrue(gate())
        expires = json.loads(read(self.t))["expires"]
        tbytes = read(self.t, "rb")
        for later in (expires, expires + YEARS):                               # échéance hypothétique de l'essai
            with mock.patch.object(promotion.time, "time", return_value=later):
                self.assertTrue(gate())                                        # contrôleur déjà démarré
                self.assertTrue(self.player_gate()())                          # contrôleur redémarré
                code, out = self.cli("status")
                self.assertEqual((out["trial"], out["owner"], out["gate"], out["field_validated"]),
                                 ("expired", "active", "owner", False))
                code, out = self.cli("promote", "--field-validated")         # l'opt-in ne remplace jamais l'essai
                self.assertEqual((code, out["error"]), (1, "field_trial_required"))
        self.assertEqual(read(self.t, "rb"), tbytes)                           # essai jamais renouvelé
        self.assertEqual(sha(self.m), h)
        # trial-end : l'opt-in garde la porte ouverte, aucune séance fermée
        code, out = self.cli("trial-end")
        self.assertEqual((code, out["gate"], out["session_closed"]), (0, "owner", None))
        self.assertEqual(self.calls, [])
        # opentv.env sans opt-in HDMI : opt-in fermé (hdmi_mismatch), jamais réécrit en silence
        self.write_env("0")
        code, out = self.cli("status")
        self.assertEqual((out["owner"], out["gate"]), ("hdmi_mismatch", "stale"))
        self.assertFalse(self.player_gate()())
        self.write_env("1")
        # révocation
        code, out = self.cli("owner-disable", root=False)
        self.assertEqual((code, out["error"]), (2, "root_required"))
        code, out = self.cli("owner-disable")
        self.assertEqual((code, out["removed"], out["session_closed"], out["gate"], out["owner"]),
                         (0, True, True, "stale", "missing"))
        self.assertIn({"op": "close_all", "reason": "owner_disabled"}, self.calls)
        self.assertFalse(gate())
        self.assertEqual(sha(self.m), h)
        code, out = self.cli("owner-disable")
        self.assertEqual((code, out["removed"]), (0, False))
        # demote retire tout (promotion, essai, opt-in)
        self.cli("owner-enable", "--accept-unvalidated")
        self.cli("trial", "--hours", "2")
        code, out = self.cli("demote")
        self.assertEqual((code, out["removed"], out["trial_removed"], out["owner_removed"], out["gate"]),
                         (0, True, True, True, "missing"))
        self.assertFalse(os.path.lexists(self.m) or os.path.lexists(self.t) or os.path.lexists(self.o))
        self.assertFalse(gate())

    def test_cli_carry_after_update(self):
        self.base()
        self.cli("owner-enable", "--accept-unvalidated")
        code, out = self.cli("owner-carry")                                     # déjà actif : rien écrit
        self.assertEqual((code, out["written"], out["gate"]), (0, False, "owner"))
        self.touch("opt/opentv/README.md")
        remanifest(self.man)
        self.assertEqual(self.cli("status")[1]["gate"], "stale")
        code, out = self.cli("owner-carry", root=False)
        self.assertEqual((code, out["error"]), (2, "root_required"))
        code, out = self.cli("owner-carry")
        self.assertEqual((code, out["written"], out["gate"], out["field_validated"]), (0, True, "owner", False))
        self.touch("opt/opentv/lib/opentv_pi/hdmi_handoff.py")
        remanifest(self.man)
        code, out = self.cli("owner-carry")
        self.assertEqual((code, out["error"], out["player_changed"], out["owner"]),
                         (1, "player_changed", ["opentv_pi/hdmi_handoff.py"], "stale"))
        self.assertFalse(self.player_gate()())

    def test_service_keeps_watch_after_trial_expiry_and_restart(self):
        d = self.d
        env = dict(OPENTV_SOURCE_FILE=write_env(d, OK_ENV), OPENTV_PLAYBACK_MARKER=self.m,
                   OPENTV_PLAYER_SOCKET=os.path.join(d, "none.sock"), OPENTV_INSTALL_MANIFEST=self.man,
                   OPENTV_KIOSK_HDMI_AUDIO="1")

        def boot():
            a = make_app(self, **env)
            self.assertTrue(a.playback.ready.wait(5))
            config.save_device(a.cfg, {"name": "Salon"})
            a.reload_device()
            a.playback.source = FakeSource()
            a.playback.client = FakeClient()
            a.playback.refresh(force=True)
            return a, a.tv_foryou()["rows"][0]["items"][0]["id"]
        self.base()
        doc = promotion.trial_write(self.t, self.m, self.man, hours=1, hdmi_audio=True)
        promotion.owner_write(self.o, self.m, self.man, hdmi_audio=True)
        a, uid = boot()
        self.assertEqual(a.playback.gate_status, "trial")
        self.assertEqual(a.tv_play(uid), (True, None))
        wait_state(a.playback, ("playing",))
        with mock.patch.object(promotion.time, "time", return_value=doc["expires"] + 3600):
            a.playback.refresh(force=True)                                     # essai échu pendant la lecture
            self.assertEqual(a.playback.gate_status, "owner")
            self.assertEqual(a.playback.view()["state"], "playing")            # jamais coupée
            self.assertTrue(a.tv_state()["playback"]["available"])
            self.assertNotIn("owner", json.dumps(a.tv_state()["playback"]))
            a.close()
            b, uid = boot()                                                    # redémarrage du service
            self.assertEqual(b.playback.gate_status, "owner")
            self.assertTrue(b.tv_state()["playback"]["available"])
            self.assertEqual(b.tv_play(uid), (True, None))
            wait_state(b.playback, ("playing",))
            promotion.remove(self.o)                                           # révocation pendant la lecture
            b.playback.refresh(force=True)
            v = wait_state(b.playback, ("closed",))
            self.assertEqual((v["state"], v["reason"]), ("closed", "demoted"))
            self.assertFalse(b.tv_state()["playback"]["available"])
            self.assertEqual(b.tv_play(uid)[0], False)
        self.assertTrue(any(x.get("event") == "playback_gate" and x.get("status") == "owner" for x in b.test_logs))


class TestInstallOffByDefaultCarryAndRollback(Root):
    OWNER = "etc/opentv/playback-owner-optin"
    PROMO = "etc/opentv/playback-promoted"

    def test_install_never_writes_owner_and_operator_carry(self):
        r = self.root()
        out = self.install(r).stdout.decode()
        j = lambda *a: os.path.join(r, *a)   # noqa: E731
        man = j("opt/opentv/MANIFEST.sha256")
        self.assertNotIn("playback-owner-optin", read(man))
        self.assertFalse(os.path.lexists(j(self.OWNER)))                      # OFF par défaut
        self.assertNotIn("opt-in du propriétaire présent", out)
        ok = (0, os.geteuid())
        write_json(j(self.PROMO), promotion.document(man, uid_ok=ok, root=r))   # livraison A promue (sans HDMI)
        repo_b = self.root()
        script_b = copy_repo(repo_b)
        with open(os.path.join(repo_b, "scripts/pi4/README.md"), "a") as f:   # B : mise à jour hors lecteur
            f.write("\n<!-- livraison B -->\n")
        self.install(r, script=script_b)
        st = lambda: promotion.state(j(self.PROMO), man, True, uid_ok=ok, root=r)   # noqa: E731
        self.assertEqual(st()["gate"], "stale")
        promotion.owner_write(j(self.OWNER), j(self.PROMO), man, hdmi_audio=True, uid_ok=ok, root=r)
        self.assertEqual(st()["gate"], "owner")
        obytes = read(j(self.OWNER), "rb")
        out = self.install(r, script=script_b).stdout.decode()                # réinstallation identique de B
        self.assertIn("opt-in du propriétaire présent", out)
        self.assertEqual(read(j(self.OWNER), "rb"), obytes)                   # jamais réécrit
        self.assertEqual(st()["gate"], "owner")
        # C = B + README modifié : caduc, puis report ciblé par l'opérateur
        repo_c = self.root()
        script_c = copy_repo(repo_c)
        with open(os.path.join(repo_c, "scripts/pi4/README.md"), "a") as f:
            f.write("\n<!-- livraison C -->\n")
        self.install(r, script=script_c)
        self.assertEqual(read(j(self.OWNER), "rb"), obytes)
        self.assertEqual(st()["owner"], "stale")
        doc, wrote = promotion.owner_carry(j(self.OWNER), j(self.PROMO), man, hdmi_audio=True, uid_ok=ok, root=r)
        self.assertTrue(wrote)
        self.assertEqual(st()["gate"], "owner")
        # D = C + lecteur modifié : report refusé
        carried = read(j(self.OWNER), "rb")
        with open(os.path.join(repo_c, "scripts/pi4/opentv_pi/playerd.py"), "a") as f:
            f.write("\n# livraison D\n")
        self.install(r, script=script_c)
        with self.assertRaises(promotion.OwnerRefused) as cm:
            promotion.owner_carry(j(self.OWNER), j(self.PROMO), man, hdmi_audio=True, uid_ok=ok, root=r)
        self.assertEqual((str(cm.exception), cm.exception.changed), ("player_changed", ["opentv_pi/playerd.py"]))
        self.assertEqual(read(j(self.OWNER), "rb"), carried)
        self.assertEqual(st()["gate"], "stale")
        # rollback : réinstaller C (livraison pour laquelle l'opt-in a été reporté) le rouvre
        shutil.rmtree(repo_c)
        script_c = copy_repo(repo_c)
        with open(os.path.join(repo_c, "scripts/pi4/README.md"), "a") as f:
            f.write("\n<!-- livraison C -->\n")
        self.install(r, script=script_c)
        self.assertEqual(st()["gate"], "owner")
        out = self.uninstall(r).stdout.decode()
        self.assertIn("opt-in du propriétaire retiré", out)
        self.assertFalse(os.path.lexists(j(self.OWNER)) or os.path.lexists(j(self.PROMO)))

    def test_units_mask_owner_marker_and_install_only_reads_it(self):
        for u in ("opentv-muse.service", "opentv-muse-pair.service"):
            text = read(os.path.join(PI4, "systemd", u))
            self.assertIn("-/etc/opentv/playback-owner-optin", text, u)
        ins = [x for x in read(INSTALL).splitlines() if "playback-owner-optin" in x and not x.lstrip().startswith("#")]
        self.assertTrue(ins and all(x.lstrip().startswith("if [ -e") for x in ins), ins)
        self.assertIn('act rm -f -- "$OWNER"', read(UNINSTALL))


if __name__ == "__main__":
    unittest.main()
