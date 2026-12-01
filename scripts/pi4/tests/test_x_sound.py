"""X TV — son des vidéos à la télécommande Samsung (flèches + OK seulement, aucun clavier physique).

Constat (Alex) : le bouton son du lecteur de X affiche « muet » par défaut ; il n'était pas atteignable au D-pad
(→ circulait entre J'aime et Enregistrer seulement), donc aucune vidéo n'avait de son à la TV.
Correctif (x.js) : sur le post choisi (↑ ↓), → J'aime, → Enregistrer, → VRAI bouton son/muet du lecteur X de
l'UNIQUE <video> propre et visible du post (libellé exact, focus NATIF) ; OK = activation native de Chromium, revérifiée
comme J'aime (même post/permalien, même genre, jamais répétée) : l'icône et l'état du lecteur de X restent cohérents.
REPLI seulement sans ce bouton : « Son » bascule le « muted » de cette vidéo sur OK humain vérifié.
Jamais play(), volume, autoplay, clic forgé, API ni action de compte ; jamais un post cité ni une autre vidéo.
0.7.26 (exigence explicite d'Alex, remplace l'activation post par post) : xsound.js active AUTOMATIQUEMENT le son de
la vidéo du post courant (test_x_autosound) ; ce banc vérifie désormais que le bouton natif et le repli restent un
choix MANUEL respecté (OK coupe, OK remet), et ses lectures passent par CDP sans geste (page.evaluate de Playwright
donne une activation utilisateur qui fausserait la politique de lecture automatique).

- statique : fixture audio exacte (sha256), une seule écriture « muted » (repli), gardes présentes ;
- bout en bout (Chromium complet réel, extension installée par install.sh, politique de lecture automatique PAR
  DÉFAUT, fixtures LOCALES anonymes, aucun compte) : vidéos muettes au départ, vraie piste audio mesurée
  (AnalyserNode de la fixture), focus seul sans son, OK -> son de CETTE vidéo seulement, OK -> re-coupe ; post cité,
  deux vidéos, post recyclé, bouton remplacé par X, repli ; témoin 6eab164 (aucun son possible) ; mutants des gardes.
Limites : le DOM réel du lecteur de X (libellé exact du bouton, <button> ou role=button) n'est PAS mesuré ; la
sortie HDMI de la Pi n'est PAS couverte ici.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest

from tests._common import PI4
from tests.test_x_tv import EXT, EXT_DST, INSTALL, NODE, code_only, full_chrome, read, sh
from opentv_pi import xcontext

XJS = os.path.join(EXT, "x.js")
XCSS = os.path.join(EXT, "x.css")
E2E = os.path.join(PI4, "tests", "e2e_x_sound.js")
SOUND_DIR = os.path.join(PI4, "tests", "fixtures", "x-sound")
# H.264 640×360 + AAC mono 48 kHz, sinus 440 Hz (-6 dB), 4 s, image verte unie ; métadonnées retirées (bitexact)
SOUND_SHA = {"sound.mp4": "2b413e16a865aa3730c493d1ab27b9f3723dd7a685a51ec3ab6d49bd04343dab"}
BASELINE = "6eab164"   # avant le correctif : → J'aime / Enregistrer seulement
REPO = os.path.dirname(os.path.dirname(PI4))
STALE = "Le fil a changé : choisis de nouveau le post avec ↑ ↓, puis →."
PICK_MUTED = "Vidéo choisie : son coupé. OK active le son."
SND_ON = "Son activé pour cette vidéo seulement."
SND_PAUSED = "Son activé ; la vidéo est en pause (OpenTV ne la lance pas)."
SND_OFF = "Son coupé pour cette vidéo."
RING = "solid 8px rgb(29, 155, 240)"
ACT_RING = "solid 6px rgb(255, 255, 255)"
SILENT, AUDIBLE = 0.001, 0.01


def no_comments(js):
    return code_only(re.sub(r"/\*.*?\*/", "", js, flags=re.S))


class TestSoundStatic(unittest.TestCase):
    def test_audio_fixture_exact(self):
        self.assertEqual(sorted(os.listdir(SOUND_DIR)), sorted(SOUND_SHA))
        for name, sha in SOUND_SHA.items():
            with open(os.path.join(SOUND_DIR, name), "rb") as f:
                self.assertEqual(hashlib.sha256(f.read()).hexdigest(), sha, name)

    def test_sound_is_one_guarded_muted_toggle(self):
        src = no_comments(read(XJS))
        self.assertEqual(re.findall(r"\.muted\s*=(?!=)", src), [".muted ="])
        ts = src[src.index("function toggleSound()"):src.index("function soundKey(a)")]
        self.assertIn("v.muted = !v.muted;", ts)
        for bad in (".play(", ".pause(", "autoplay", "currentTime", "setVolume", ".click(", "dispatchEvent",
                    "playbackRate", "srcObject", "AudioContext"):
            self.assertNotIn(bad, src, bad)
        self.assertEqual(re.findall(r"\.volume\s*=(?!=)", src), [])
        # cible : vidéo propre, unique, visible, hors post cité ; validité revérifiée au OK et à chaque refresh
        tg = src[src.index("function soundTarget(post)"):src.index("function soundValid()")]
        for need in ('own(post, "video")', "!quotedMedia(post, v)", "return vs.length === 1 ? vs[0] : null;"):
            self.assertIn(need, tg)
        nm = src[src.index("function nativeMute(post)"):src.index("function clearActMarks(keep)")]
        for need in ("const v = soundTarget(post);", "v.closest('[data-testid=\"videoPlayer\"]')",
                     "ownerPost(b) === post && MUTE_RE.test(muteLabel(b)) && usable(b)",
                     "return ms.length === 1 ? ms[0] : null;"):
            self.assertIn(need, nm)
        self.assertIn("const MUTE_RE = /^(mute|unmute|couper le son|activer le son|réactiver le son)$/i;", src)
        # bouton natif = genre 2 des actions : OK passe par actionValid (même chemin que J'aime), jamais un clic forgé
        self.assertIn("return list.slice(0, ACTIONS_MAX - 1).concat(m ? [m] : []);", src)
        sv = src[src.index("function soundValid()"):src.index("function enterSound(v)")]
        for need in ("sndEl.isConnected", "focusedKey === sndKey && permalink(focused) === sndKey",
                     "soundTarget(focused) === sndEl", "NAV.renderedPost(focused)", "!dialogOpen()"):
            self.assertIn(need, sv)
        sk = src[src.index("function soundKey(a)"):src.index("function permalink(post)")]
        self.assertLess(sk.index("if (!soundValid()) { quitActions(); toast(MSG_STALE); return; }"),
                        sk.index("toggleSound();"))
        ok = src[src.index("if (sndEl) {"):src.index("if (editable(ae)) {   // saisie")]
        self.assertIn("if (!e.repeat) { soundKey(a); }", ok)
        self.assertIn("if (!e.isTrusted) { return; }", src)
        self.assertLess(src.index("if (!e.isTrusted) { return; }"), src.index("if (sndEl) {"))
        self.assertIn("} else if (sndEl && !soundValid()) {", src)
        css = re.sub(r"/\*.*?\*/", "", read(XCSS), flags=re.S)
        self.assertIn("html.otvx-tv [data-otvx-snd] {", css)

    def test_help_mentions_sound(self):
        src = read(XJS)
        for need in ("J'aime / Enregistrer / Son", "Activer le son", "Couper le son", PICK_MUTED, SND_PAUSED):
            self.assertIn(need, src)


@unittest.skipUnless(NODE and os.environ.get("OPENTV_TEST_PLAYWRIGHT") and full_chrome(),
                     "bout en bout : OPENTV_TEST_PLAYWRIGHT + OPENTV_TEST_CHROME_FULL (Chromium complet) + node")
class TestSoundEndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = tempfile.mkdtemp(prefix="otvxsound", dir="/tmp")
        p = sh([INSTALL, "--root", cls.root, "--skip-preflight"])
        assert p.returncode == 0, p.stderr.decode()[-2000:]
        cls.ext = os.path.join(cls.root, EXT_DST.lstrip("/"))
        cls.shots = os.environ.get("OPENTV_TEST_SHOTS") or tempfile.mkdtemp(prefix="otvxsoundshots", dir="/tmp")
        os.makedirs(cls.shots, exist_ok=True)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.root, True)

    def run_e2e(self, ext, label, shots=True):
        cfg = {"chrome": full_chrome(), "ext": ext, "ext_id": xcontext.EXTENSION_ID, "label": label,
               "shots": self.shots if shots else "", "video_dir": SOUND_DIR}
        p = subprocess.run([NODE, E2E, os.environ["OPENTV_TEST_PLAYWRIGHT"], json.dumps(cfg)], capture_output=True,
                           timeout=240)
        self.assertEqual(p.returncode, 0, p.stdout.decode()[-3000:] + p.stderr.decode()[-3000:])
        return json.loads(p.stdout.decode().strip().splitlines()[-1])

    def ext_with(self, label, xjs_src=None, xcss_src=None, manifest=None):
        d = tempfile.mkdtemp(prefix="otvxsnd" + label, dir="/tmp")
        self.addCleanup(shutil.rmtree, d, True)
        ext = os.path.join(d, "ext")
        shutil.copytree(self.ext, ext)
        if manifest is not None:   # extension témoin complète : son manifeste, sans xsound.js (son automatique 0.7.26)
            os.remove(os.path.join(ext, "xsound.js"))
        for name, data in (("x.js", xjs_src), ("x.css", xcss_src), ("manifest.json", manifest)):
            if data is not None:
                with open(os.path.join(ext, name), "wb") as f:
                    f.write(data if isinstance(data, bytes) else data.encode("utf-8"))
        return ext

    def check_sound(self, r):
        """Contrat son ; renvoie la liste des écarts (vide = conforme)."""
        s = r["s"]
        bad = []

        def want(cond, what):
            if not cond:
                bad.append(what)
        v = lambda st, i: st["vids"].get(i, {})
        others = lambda st, keep: all(x["muted"] and x["ev"] == 0 for i, x in st["vids"].items() if i not in keep)
        xm = lambda st, vid: [a for a in st["acts"] if a["action"] == "xmute:" + vid]
        want(s["initial"]["post"] is None and v(s["initial"], "a1").get("paused") is False and
             all(x["muted"] for x in s["initial"]["vids"].values()), "fixture : vidéos muettes au départ")
        want("→ J'aime / Enregistrer / Son" in s["sel_a1"]["help"] and s["sel_a1"]["post"] == "a1" and
             s["r1"]["act"] == "a1-like" and s["r1"]["act_is_active"] and s["r2"]["act"] == "a1-bookmark" and
             s["r3"]["act"] == "a1-mute" and s["r3"]["act_is_active"] and s["r3"]["snd"] is None and
             s["r3"]["help"].startswith("→ Bouton suivant · OK Activer le son") and s["r3"]["ring"] == ACT_RING,
             "découverte : vrai bouton son de X")
        # 0.7.26 (exigence d'Alex) : son AUTOMATIQUE de la vidéo du post courant (xsound.js) ; OK sur le bouton son
        # natif = choix manuel (coupe), respecté pour ce post. Ce banc garde un bouton dont le libellé NE suit PAS l'état
        # (cas défavorable non mesuré sur le vrai X) ; e2e_x_autosound couvre un libellé synchronisé.
        want(s["rms_initial"] <= SILENT and s["rms_before"] >= AUDIBLE and v(s["r3"], "a1").get("muted") is False and
             v(s["r3"], "a1").get("ev") == 1 and s["r3"]["acts"] == [], "sélection : son automatique, aucun clic")
        want(v(s["synthetic"], "a1").get("muted") is False and v(s["synthetic"], "a1").get("ev") == 1 and
             s["synthetic"]["acts"] == [], "touches synthétiques : rien")
        a1 = v(s["ok1"], "a1")
        want(s["ok1"]["acts"] == [{"post": "a1", "action": "xmute:a1", "trusted": True}] and a1.get("muted") is True
             and a1.get("paused") is False and a1.get("volume") == 1 and a1.get("ev") == 2 and others(s["ok1"], {"a1"})
             and s["ok1"]["url"] == "/home" and s["ok1"]["act_label"] == "Activer le son" and s["ok1"]["act_is_active"]
             and "OK Activer le son" in s["ok1"]["help"], "OK coupe le son de a1 seulement (choix manuel)")
        want(s["rms_after"] <= SILENT, "choix manuel : silence rendu")
        want(len(xm(s["ok_held"], "a1")) == 2 and v(s["ok_held"], "a1").get("muted") is False and
             s["rms_held"] >= AUDIBLE, "OK tenu : une activation, son remis")
        want(len(xm(s["ok2"], "a1")) == 3 and v(s["ok2"], "a1").get("muted") is True, "OK de nouveau : recoupé, reste muet")
        want(s["right_back"]["act"] == "a1-like" and s["right_back"]["act_is_active"] and
             s["right_cycle"] == ["a1-bookmark", "a1-mute"], "→ depuis le bouton son")
        want(s["left_exit"]["act"] is None and s["left_exit"]["toast"] == "" and s["left_quick"]["toast"] == "",
             "← sans partage")
        a2, a2s = v(s["a2_ok"], "a2"), v(s["sel_a2"], "a2")
        want(a2s.get("muted") is False and a2s.get("paused") is True and a2s.get("t") == 0 and
             v(s["sel_a2"], "a1").get("muted") is True and
             s["a2_seq"] == ["a2-like", "a2-mute"] and a2.get("muted") is True and a2.get("paused") is True and
             a2.get("t") == 0 and xm(s["a2_ok"], "a2") == [{"post": "a2", "action": "xmute:a2", "trusted": True}],
             "pause respectée")
        want(s["a3_seq"] == ["a3-like", "a3-bookmark", "a3-like"] and s["a4_seq"] == ["a4-like", "a4-bookmark", "a4-like"]
             and s["a5_seq"] == ["a5-like", "a5-bookmark", "a5-like"] and
             all("/ Son" not in s["sel_" + i]["help"] for i in ("a3", "a4", "a5")) and
             all(v(s["final"], i).get("muted") and v(s["final"], i).get("ev") == 0 for i in ("q3", "q4", "a5x", "a5y")),
             "post cité / ambigu")
        want(s["a6_right"]["act"] == "a6-mute" and s["a6_right"]["act_is_active"], "vidéo sans J'aime : bouton son")
        want(s["a6_refresh"]["act"] is None and s["a6_refresh"]["toast"] == STALE and
             all(v(s[k], "a6").get("muted") and xm(s[k], "a6") == [] and s[k]["url"] == "/home"
                 for k in ("a6_ok1", "a6_ok2")), "recyclé (refresh)")
        want(s["a7_seq"] == ["a7-like", "a7-mute"] and s["a7_ok1"]["toast"] == STALE and s["a7_ok1"]["act"] is None and
             all(v(s[k], "a7").get("muted") and xm(s[k], "a7") == [] and s[k]["url"] == "/home"
                 for k in ("a7_ok1", "a7_ok2")), "recyclé (OK)")
        want(s["a8_seq"] == ["a8-like", "a8-mute"] and v(s["a8_ok1"], "a8").get("muted") is True and
             s["a8_ok1"]["act_is_active"] and s["a8_ok1"]["act_new_node"] and s["a8_ok1"]["act_label"] == "Activer le son"
             and v(s["a8_ok2"], "a8").get("muted") is False and len(xm(s["a8_ok2"], "a8")) == 2,
             "bouton remplacé : focus remis, son remis")
        want(s["a9_seq"] == ["a9-like", "a9"] and s["a9_ok1"]["snd"] == "a9" and s["a9_ok1"]["ring"] == RING and
             v(s["a9_ok1"], "a9").get("muted") is True and v(s["a9_ok1"], "a9").get("paused") is True and
             s["a9_ok1"]["toast"] == SND_OFF and "OK Activer le son" in s["a9_ok1"]["help"],
             "repli sans bouton natif")
        want(v(s["a9_held"], "a9").get("ev") == 3 and v(s["a9_held"], "a9").get("muted") is False and
             s["a9_held"]["toast"] == SND_PAUSED and v(s["a9_ok2"], "a9").get("ev") == 4 and
             v(s["a9_ok2"], "a9").get("muted") is True, "repli : OK tenu = une bascule")
        want(v(s["a9_stale"], "a9").get("ev") == 4 and v(s["a9_stale"], "a9").get("muted") is True and
             s["a9_stale"]["toast"] == STALE and s["a9_stale"]["snd"] is None, "repli : recyclé (OK)")
        want(s["like_sel"]["act"] == "a1-like" and
             [a for a in s["like_ok"]["acts"] if a["action"] in ("like", "unlike")] ==
             [{"post": "a1", "action": "like", "trusted": True}] and v(s["like_ok"], "a1").get("ev") == 4 and
             v(s["like_ok"], "a1").get("muted") is True, "J'aime natif ; a1 reste muet (choix manuel)")
        want(all(x["paused"] and x["t"] == 0 for i, x in s["final"]["vids"].items() if i != "a1"), "aucune lecture lancée")
        want(all(a["trusted"] for a in s["final"]["acts"]), "activations de confiance seulement")
        want(s["open"]["reached"], "OK sur le post : ouvre")
        return bad

    def test_sound_remote_contract(self):
        r = self.run_e2e(self.ext, "after")
        self.assertEqual(self.check_sound(r), [], json.dumps(r["s"], ensure_ascii=False)[:5000])

    def test_baseline_never_unmutes(self):
        """Témoin : extension de 6eab164 (manifeste, x.js, x.css ; sans xsound.js) sur la MÊME fixture — → revient à
        J'aime, aucun son possible (symptôme terrain)."""
        if not shutil.which("git") or subprocess.run(["git", "-C", REPO, "cat-file", "-e", BASELINE + "^{commit}"],
                                                     capture_output=True).returncode:
            self.skipTest("historique git %s absent" % BASELINE)
        old = lambda f: subprocess.run(["git", "-C", REPO, "show", BASELINE + ":scripts/pi4/x-tv-extension/" + f],
                                       capture_output=True, check=True).stdout
        r = self.run_e2e(self.ext_with("base", old("x.js"), old("x.css"), old("manifest.json")), "base", shots=False)
        s = r["s"]
        self.assertEqual((s["r3"]["act"], s["r3"]["snd"]), ("a1-like", None))
        self.assertLessEqual(s["rms_after"], SILENT)
        self.assertTrue(all(x["muted"] for x in s["ok1"]["vids"].values()))
        bad = self.check_sound(r)
        for what in ("découverte : vrai bouton son de X", "sélection : son automatique, aucun clic",
                     "OK coupe le son de a1 seulement (choix manuel)", "repli sans bouton natif"):
            self.assertIn(what, bad)

    def test_mutants_detected(self):
        mutants = {
            "repeat": ([("if (e.repeat || !actionValid(ae) || dialogOpen()) {", "if (!actionValid(ae) || dialogOpen()) {")],
                       "OK tenu : une activation, son remis"),
            # garde au keydown ET veto du clic natif retirés ensemble (le veto seul bloque déjà : défense en profondeur)
            "valid_ok": ([("if (e.repeat || !actionValid(ae) || dialogOpen()) {", "if (e.repeat || dialogOpen()) {"),
                          ("if (e.target !== document.activeElement || !actionValid(e.target) || dialogOpen()) {",
                           "if (e.target !== document.activeElement || dialogOpen()) {")], "recyclé (OK)"),
            "no_native": ([("concat(m ? [m] : [])", "concat([])")], "découverte : vrai bouton son de X"),
            "restore_kind": ([("if (same.length !== 1) { return false; }", "if (same.length !== 1 || actKind === 2) { return false; }")],
                             "bouton remplacé : focus remis, son remis"),
            "quoted": ([("&& !quotedMedia(post, v) &&", "&&")], "post cité / ambigu"),
            "unique": ([("return vs.length === 1 ? vs[0] : null;", "return vs[0] || null;")], "post cité / ambigu"),
            "fb_repeat": ([("if (!e.repeat) { soundKey(a); }", "soundKey(a);")], "repli : OK tenu = une bascule"),
            "fb_valid": ([("if (!soundValid()) { quitActions(); toast(MSG_STALE); return; }", "")], "repli : recyclé (OK)"),
        }
        src0 = read(XJS)
        for name, (subs, expect) in mutants.items():
            with self.subTest(mutant=name):
                src = src0
                for old, new in subs:
                    self.assertEqual(src.count(old), 1, (name, old))
                    src = src.replace(old, new)
                bad = self.check_sound(self.run_e2e(self.ext_with(name, src), "mut-" + name, shots=False))
                self.assertIn(expect, bad, (name, bad))


if __name__ == "__main__":
    unittest.main()
