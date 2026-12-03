"""X TV — son AUTOMATIQUE de la vidéo courante (xsound.js), sans OK par post.

Exigence d'Alex (remplace l'activation post par post de 0.7.25) : en parcourant le fil à la télécommande, la vidéo du
post courant a le son ; une seule à la fois. Module autonome xsound.js (x.js inchangé) : vidéo propre, unique, visible
du post sélectionné ; seule écriture = « muted » ; vidéo précédente re-coupée à chaque transition ; choix manuel
respecté pour le post ; refus : post recyclé, vidéo citée, ambiguë, hors écran, fenêtre modale, page masquée.
Politique de lecture automatique de Chromium NON contournée : son seulement après un geste réel du document.

- statique : écritures exactes, aucune lecture/pause/volume/clic/API, filtres identiques à x.js, manifeste ;
- Node : le VRAI bloc <gate> sur une table de faits + mutants de chaque garde ;
- bout en bout (Chromium complet réel, politique PAR DÉFAUT, fixtures locales anonymes, vraie piste audio mesurée) :
  vidéos consécutives, transitions sans double son, choix manuel, focus horizontal tenu, pause préparée, arrivées
  immédiate/tardive, nœud remplacé, cité/ambigu, recyclé, modale, hors écran, lecteur qui re-coupe, touches
  synthétiques ; témoin 52f2f00 (0.7.25, aucun son automatique) ; mutants.
Limites : le vrai lecteur de X (re-coupe éventuelle, libellé de son bouton) n'est PAS mesuré ; sortie HDMI non couverte.
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest

from tests._common import PI4
from tests.test_x_tv import EXT, EXT_DST, INSTALL, KIOSK, NODE, POLICY, code_only, full_chrome, read, sh
from opentv_pi import xcontext

XSJS = os.path.join(EXT, "xsound.js")
XJS = os.path.join(EXT, "x.js")
HARNESS = os.path.join(PI4, "tests", "x_autosound_harness.js")
E2E = os.path.join(PI4, "tests", "e2e_x_autosound.js")
SOUND_DIR = os.path.join(PI4, "tests", "fixtures", "x-sound")
BASELINE = "52f2f00"   # 0.7.25 installée : son post par post (→ … OK) seulement
REPO = os.path.dirname(os.path.dirname(PI4))
SILENT, AUDIBLE = 0.001, 0.01
MANIFEST_ENTRY = {"matches": ["https://x.com/*", "https://twitter.com/*"], "js": ["xsound.js"],
                  "run_at": "document_idle", "all_frames": False}


def no_comments(js):
    return code_only(re.sub(r"/\*.*?\*/", "", js, flags=re.S))


def fn_body(src, name):
    i = src.index("function " + name)
    line = src[i:src.index("\n", i)]
    if line.count("{") and line.count("{") == line.count("}"):   # fonction d'une ligne
        return line
    return src[i:src.index("\n  }\n", i) + 4]


class TestAutoSoundStatic(unittest.TestCase):
    def test_only_muted_writes_no_playback_no_action(self):
        src = no_comments(read(XSJS))
        # f.muted : champ du relevé de faits (lecture) ; puis les SEULES écritures sur des vidéos
        self.assertEqual(re.findall(r"([\w.]+)\.muted\s*=(?!=)\s*([^;,]+)[;,]", src),
                         [("f", "v.muted"), ("c.el", "true"), ("o", "true"), ("v", "false"), ("v", "true")])
        for bad in (".play(", ".pause(", "autoplay", "currentTime", "setVolume", "playbackRate", "srcObject",
                    "AudioContext", ".click(", "dispatchEvent", "KeyboardEvent", "MouseEvent", "new Event(",
                    "fetch(", "XMLHttpRequest", "sendMessage", "chrome.", "localStorage", "sessionStorage",
                    "indexedDB", "document.cookie", "innerHTML", "setAttribute", "removeAttribute", "classList.add",
                    "focus(", "scrollBy", "scrollTo", "location.assign", "eval(", "new Function", "requestSubmit"):
            self.assertNotIn(bad, src, bad)
        self.assertEqual(re.findall(r"\.volume\s*=(?!=)", src), [])
        # l'unique « son actif » : faits relus et décision positive juste avant ; geste réel exigé (politique Chromium)
        ev = fn_body(src, "evaluate()")
        self.assertLess(ev.index("if (d.unmute && decide(facts()).unmute) {"), ev.index("v.muted = false;"))
        self.assertIn("if (wasPlaying && v.paused) { cur.on = false; v.muted = true; remember(cur.key); }", ev)
        self.assertLess(ev.index("release(); }"), ev.index("v.muted = false;"))   # précédente re-coupée d'abord
        self.assertIn("activated: !!navigator.userActivation && navigator.userActivation.hasBeenActive", src)
        self.assertIn('if (!f.activated) { return { why: "policy", track: true, unmute: false }; }', src)
        for t in ("keyup", "pointerup"):
            self.assertIn('window.addEventListener("%s", (e) => { if (e.isTrusted) { schedule(); } }, true);' % t, src)

    def test_same_target_rules_as_xjs(self):
        xs, x = no_comments(read(XSJS)), no_comments(read(XJS))
        for name in ("quotedMedia(post, node)", "permalink(post)", "ownerPost(el)", "topLevel(p)", "own(post, sel)"):
            a, b = fn_body(xs, name), fn_body(x, name)
            norm = lambda s: re.sub(r"\s+", " ", re.sub(r"//[^\n]*", "", s.split("{", 1)[1]))
            self.assertEqual(norm(a), norm(b), name)
        ov, st = fn_body(xs, "ownVideos(post)"), fn_body(x, "soundTarget(post)")
        for need in ('own(post, "video").filter((v) => shown(v) && !v.closest("[hidden], [inert]") &&',
                     "v.checkVisibility({ visibilityProperty: true })", "!quotedMedia(post, v)"):
            self.assertIn(need, ov)
            self.assertIn(need, st)
        for const in ("const POST_SEL = 'article[data-testid=\"tweet\"]';",
                      "const COLUMN_SEL = '[data-testid=\"primaryColumn\"]';",
                      "const PERMALINK_RE = /^\\/[A-Za-z0-9_]{1,15}\\/status\\/[0-9]{1,25}$/;"):
            self.assertIn(const, xs)
            self.assertIn(const, x)
        self.assertIn("if (window.top !== window) { return; }", xs)

    def test_manifest_install_and_standard_autoplay_policy(self):
        m = json.loads(read(os.path.join(EXT, "manifest.json")))
        self.assertEqual([c for c in m["content_scripts"] if "xsound.js" in c["js"]], [MANIFEST_ENTRY])
        self.assertEqual(m["permissions"], ["storage"])
        self.assertIn(" xsound.js ", read(os.path.join(PI4, "install.sh")))
        # politique de lecture automatique STANDARD au kiosque : aucun drapeau ni réglage qui l'assouplirait
        self.assertNotIn("autoplay", code_only(read(KIOSK), "#").lower())
        self.assertNotIn("autoplay", read(POLICY).lower())
        self.assertNotIn("autoplay", read(os.path.join(EXT, "manifest.json")).lower())


@unittest.skipUnless(NODE, "node absent")
class TestAutoSoundGate(unittest.TestCase):
    def run_gate(self, src):
        d = tempfile.mkdtemp(prefix="otvxasgate")
        self.addCleanup(shutil.rmtree, d, True)
        p = os.path.join(d, "xsound.js")
        with open(p, "w", encoding="utf-8") as f:
            f.write(src)
        r = subprocess.run([NODE, HARNESS, p], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout.strip().splitlines()[-1])

    def test_gate_table(self):
        res = self.run_gate(read(XSJS))
        self.assertGreaterEqual(len(res), 20)
        self.assertEqual([k for k, ok in res.items() if not ok], [])

    def test_gate_mutants_detected(self):
        src0 = read(XSJS)
        mutants = {
            "page": ("if (!f.feed || f.dialog || f.hidden) {", "if (!f.feed) {", "dialog"),
            "hidden": ("if (!f.feed || f.dialog || f.hidden) {", "if (!f.feed || f.dialog) {", "hidden"),
            "ambiguous_post": ("if (f.selected > 1) {", "if (false) {", "two_selected"),
            "recycled": ("if (!f.key || f.key !== f.selKey) {", "if (!f.key) {", "recycled"),
            "unique": ("if (f.videos !== 1) {\n      return", "if (f.videos < 1) {\n      return", "two_videos"),
            "offscreen": ("if (!(f.tracked ? f.visible > 0 : f.visible >= VISIBLE_MIN)) {", "if (!(f.visible > 0)) {",
                          "offscreen_new"),
            "hysteresis": ("if (!(f.tracked ? f.visible > 0 : f.visible >= VISIBLE_MIN)) {",
                           "if (!(f.visible >= VISIBLE_MIN)) {", "tracked_partly_visible"),
            "override": ('if (f.override) { return { why: "override", track: true, unmute: false }; }', "", "override"),
            "background": ('if (f.foreign) { return { why: "background", track: true, unmute: false }; }', "",
                           "background"),
            "policy": ('if (!f.activated) { return { why: "policy", track: true, unmute: false }; }', "",
                       "no_activation"),
            "audible": ('if (!f.muted) { return { why: "audible", track: true, unmute: false }; }', "",
                        "already_audible"),
        }
        for name, (old, new, case) in mutants.items():
            with self.subTest(mutant=name):
                self.assertEqual(src0.count(old), 1, name)
                res = self.run_gate(src0.replace(old, new))
                self.assertFalse(res[case], (name, res))


class _AutoSoundBench(unittest.TestCase):
    """Extension installée en racine de test (aucun cas ici) ; partagé par les classes bout en bout."""
    @classmethod
    def setUpClass(cls):
        cls.root = tempfile.mkdtemp(prefix="otvxautosnd", dir="/tmp")
        p = sh([INSTALL, "--root", cls.root, "--skip-preflight"])
        assert p.returncode == 0, p.stderr.decode()[-2000:]
        cls.ext = os.path.join(cls.root, EXT_DST.lstrip("/"))
        cls.shots = os.environ.get("OPENTV_TEST_SHOTS") or tempfile.mkdtemp(prefix="otvxautosndshots", dir="/tmp")
        os.makedirs(cls.shots, exist_ok=True)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.root, True)

    def ext_with(self, label, files):
        d = tempfile.mkdtemp(prefix="otvxas" + label, dir="/tmp")
        self.addCleanup(shutil.rmtree, d, True)
        ext = os.path.join(d, "ext")
        shutil.copytree(self.ext, ext)
        for name, data in files.items():
            with open(os.path.join(ext, name), "wb") as f:
                f.write(data if isinstance(data, bytes) else data.encode("utf-8"))
        return ext


@unittest.skipUnless(NODE and os.environ.get("OPENTV_TEST_PLAYWRIGHT") and full_chrome(),
                     "bout en bout : OPENTV_TEST_PLAYWRIGHT + OPENTV_TEST_CHROME_FULL (Chromium complet) + node")
class TestAutoSoundEndToEnd(_AutoSoundBench):
    def run_e2e(self, ext, label, shots=True):
        cfg = {"chrome": full_chrome(), "ext": ext, "ext_id": xcontext.EXTENSION_ID, "label": label,
               "shots": self.shots if shots else "", "video_dir": SOUND_DIR}
        p = subprocess.run([NODE, E2E, os.environ["OPENTV_TEST_PLAYWRIGHT"], json.dumps(cfg)], capture_output=True,
                           timeout=300)
        self.assertEqual(p.returncode, 0, p.stdout.decode()[-3000:] + p.stderr.decode()[-3000:])
        return json.loads(p.stdout.decode().strip().splitlines()[-1])

    def check(self, r):
        """Contrat du son automatique ; renvoie la liste des écarts (vide = conforme)."""
        s = r["s"]
        bad = []

        def want(cond, what):
            if not cond:
                bad.append(what)
        v = lambda st, i: st["vids"].get(i, {})
        on = lambda st, i: v(st, i).get("muted") is False and v(st, i).get("paused") is False
        off = lambda st, i: v(st, i).get("muted") is True
        evs = lambda st, i: [e for e in st["vol"] if e["id"] == i]
        ini = s["initial"]
        want(s["b1_started"] and ini["activated"] is False and ini["post"] is None and ini["audible"] == 0 and
             all(x["muted"] for x in ini["vids"].values()) and v(ini, "b1").get("paused") is False and
             evs(ini, "b1") == [], "sans geste : muet, lecture intacte")
        nos = s["ok_nosel"]
        want(nos["post"] is None and nos["activated"] and on(nos, "b1") and nos["audible"] == 1 and nos["acts"] == [] and
             nos["url"] == "/home" and s["rms_ok_nosel"]["b1"] >= AUDIBLE, "premier visible : son au premier geste")
        want(s["sel_b1"]["post"] == "b1" and s["sel_b1"]["activated"] and on(s["sel_b1"], "b1") and
             len(evs(s["sel_b1"], "b1")) == len(evs(nos, "b1")) and s["rms_b1"]["b1"] >= AUDIBLE, "b1 : son au premier ↓")
        b2 = s["sel_b2"]
        order = [(e["id"], e["muted"]) for e in b2["vol"]]
        want(b2["post"] == "b2" and off(b2, "b1") and on(b2, "b2") and s["rms_b1b2"]["b1"] <= SILENT and
             s["rms_b1b2"]["b2"] >= AUDIBLE and s["max_aud_b1b2"] <= 1 and ("b1", True) in order and
             ("b2", False) in order and order.index(("b1", True)) < order.index(("b2", False)),
             "consécutives : précédente re-coupée d'abord")
        want(s["b2_seq"] == ["b2-like", "b2-bookmark", "b2-mute"] and s["b2_label_before"] == "Couper le son" and
             s["b2_ok"]["acts"] == [{"post": "b2", "action": "xmute:b2", "trusted": True}] and off(s["b2_ok"], "b2") and
             off(s["b2_after"], "b2") and len(evs(s["b2_after"], "b2")) == len(evs(s["b2_ok"], "b2")) and
             s["rms_b2_muted"]["b2"] <= SILENT, "choix manuel respecté, sans lutte")
        want(on(s["sel_b3"], "b3") and s["b3_held"]["act"] == "b3-like" and on(s["b3_held"], "b3") and
             len(evs(s["b3_held"], "b3")) == len(evs(s["sel_b3"], "b3")) and s["rms_b3_held"]["b3"] >= AUDIBLE,
             "focus horizontal tenu")
        want(s["back_b2"]["post"] == "b2" and off(s["back_b2"], "b2") and off(s["back_b2"], "b3") and
             s["back_b2"]["audible"] == 0, "choix manuel persistant pour le post")
        want(s["b2_label_manual"] == "Activer le son" and on(s["b2_unmute"], "b2") and
             s["b2_unmute"]["acts"][1:] == [{"post": "b2", "action": "xmute:b2", "trusted": True}] and
             off(s["sel_b3b"], "b2") and on(s["sel_b3b"], "b3") and s["max_aud_b2b3"] <= 1,
             "son remis à la main puis re-coupé")
        want(off(s["b2_mute_again"], "b2") and on(s["b2_unmute2"], "b2") and
             s["b2_unmute2"]["acts"][1:] == [{"post": "b2", "action": "xmute:b2", "trusted": True}] * 3,
             "recoupé à la main après un son remis : reste muet")
        b4 = v(s["sel_b4"], "b4")
        want(b4.get("muted") is False and b4.get("paused") is True and b4.get("t") == 0 and off(s["sel_b4"], "b3"),
             "pause préparée, jamais lancée")
        want(s["sel_b5_now"]["post"] == "b5" and on(s["b5"], "b5") and off(s["b5"], "b4") and
             s["rms_b5"]["b5"] >= AUDIBLE and s["rms_b5"]["b4"] <= SILENT, "arrivée immédiate")
        want(on(s["b5_swap"], "b5n") and (s["b5_swap"]["old"] or {}).get("muted") is True, "nœud vidéo remplacé")
        want(s["c5_before"]["post"] == "c5" and s["c5_before"]["audible"] == 0 and on(s["c5_after"], "c5") and
             s["rms_c5"]["c5"] >= AUDIBLE, "arrivée tardive")
        want(s["sel_b6"]["post"] == "b6" and off(s["sel_b6"], "q6") and v(s["sel_b6"], "q6").get("paused") is False and
             s["sel_b6"]["audible"] == 0 and s["sel_b7"]["post"] == "b7" and off(s["sel_b7"], "b7x") and
             off(s["sel_b7"], "b7y") and s["sel_b7"]["audible"] == 0, "cité / ambigu")
        want(on(s["sel_b8"], "b8") and off(s["b8_recycled"], "b8") and off(s["b8_later"], "b8") and
             s["b8_reselect"]["post"] == "b8" and on(s["b8_reselect"], "b8"), "recyclé")
        want(on(s["sel_b9"], "b9") and off(s["b9_dialog"], "b9") and on(s["b9_back"], "b9"), "fenêtre modale")
        want(off(s["b9_off"], "b9") and s["b9_off"]["audible"] == 0 and on(s["b9_on"], "b9"), "hors écran")
        want(s["sel_b10"]["post"] == "b10" and off(s["final"], "b10") and len(evs(s["final"], "b10")) <= 2,
             "lecteur qui re-coupe : aucune lutte")
        mp = lambda st: {i: (x["muted"], x["paused"]) for i, x in st["vids"].items()}
        want(mp(s["synthetic"]) == mp(s["sel_b10"]) and s["synthetic"]["post"] == "b10" and
             len(s["synthetic"]["vol"]) == len(s["sel_b10"]["vol"]), "touches synthétiques : rien")
        want(s["max_audible"] <= 1, "jamais deux sons")
        fin = s["final"]
        want(v(fin, "b4").get("paused") is True and v(fin, "b4").get("t") == 0 and
             all(x["paused"] is False for i, x in fin["vids"].items() if i != "b4") and fin["url"] == "/home" and
             all(a["trusted"] and a["action"] == "xmute:b2" for a in fin["acts"]) and len(fin["acts"]) == 4 and
             fin["audible"] == 0, "aucune lecture lancée ni arrêtée, aucune action de compte")
        return bad

    def test_autosound_contract(self):
        r = self.run_e2e(self.ext, "after")
        self.assertEqual(self.check(r), [], json.dumps(r["s"], ensure_ascii=False)[:6000])

    def test_baseline_has_no_autosound(self):
        """Témoin : extension de 52f2f00 (0.7.25 installée, sans xsound.js) sur la MÊME fixture : aucun son au ↓."""
        if not shutil.which("git") or subprocess.run(["git", "-C", REPO, "cat-file", "-e", BASELINE + "^{commit}"],
                                                     capture_output=True).returncode:
            self.skipTest("historique git %s absent" % BASELINE)
        old = lambda f: subprocess.run(["git", "-C", REPO, "show", BASELINE + ":scripts/pi4/x-tv-extension/" + f],
                                       capture_output=True, check=True).stdout
        ext = self.ext_with("base", {f: old(f) for f in ("manifest.json", "x.js", "x.css", "nav.js")})
        os.remove(os.path.join(ext, "xsound.js"))
        bad = self.check(self.run_e2e(ext, "base", shots=False))
        for what in ("premier visible : son au premier geste", "b1 : son au premier ↓",
                     "consécutives : précédente re-coupée d'abord", "arrivée tardive"):
            self.assertIn(what, bad)
        self.assertNotIn("sans geste : muet, lecture intacte", bad)
        self.assertNotIn("jamais deux sons", bad)

    def test_mutants_detected(self):
        mutants = {
            # re-coupe à la transition ET filet « vidéo gérée audible ailleurs » retirés ensemble (défense en profondeur)
            "no_release": ([("if (cur && (!d.track || cur.el !== f.video || cur.key !== f.key)) { release(); }",
                             "if (cur && (!d.track || cur.el !== f.video || cur.key !== f.key)) { cur = null; }"),
                            ("if (managed.has(o) && o !== keep && audible(o)) { o.muted = true; }", "")],
                           "consécutives : précédente re-coupée d'abord"),
            "no_override": ([("if (cur.el.muted && cur.on) { cur.on = false; remember(cur.key); }",
                              "if (cur.el.muted && cur.on) { cur.on = false; }")],
                            "choix manuel respecté, sans lutte"),
            # suivi par AUTEUR de l'écriture (défaut corrigé) au lieu de la transition actif -> coupé
            "author_only": ([("if (!cur) { cur = { el: f.video, key: f.key, on: !f.video.muted }; }",
                              "if (!cur) { cur = { el: f.video, key: f.key, on: false }; }"),
                             ("else if (!cur.el.muted && !cur.on) { cur.on = true; overrides.delete(cur.key); "
                              "managed.add(cur.el); }",
                              "else if (!cur.el.muted && !cur.on) { overrides.delete(cur.key); managed.add(cur.el); }")],
                            "recoupé à la main après un son remis : reste muet"),
            # politique de Chromium : sans geste, activer le son d'une vidéo lancée muette la met en PAUSE
            "no_policy": ([('if (!f.activated) { return { why: "policy", track: true, unmute: false }; }', "")],
                          "sans geste : muet, lecture intacte"),
            "no_recycle": ([("f.selKey = selKeys.get(post);", "f.selKey = f.key;")], "recyclé"),
        }
        src0 = read(XSJS)
        for name, (subs, expect) in mutants.items():
            with self.subTest(mutant=name):
                src = src0
                for old, new in subs:
                    self.assertEqual(src.count(old), 1, (name, old))
                    src = src.replace(old, new)
                r = self.run_e2e(self.ext_with(name, {"xsound.js": src}), "mut-" + name, shots=False)
                bad = self.check(r)
                self.assertIn(expect, bad, (name, bad))
                if name == "no_policy":   # constat Chromium : sans geste, la lecture de b1 est refusée ou arrêtée
                    b1 = r["s"]["initial"]["vids"]["b1"]
                    print("\n[no_policy] b1 sans geste :", json.dumps(b1), "démarrée :", r["s"]["b1_started"])
                    self.assertTrue(b1["paused"], b1)


@unittest.skipUnless(NODE and os.environ.get("OPENTV_TEST_PLAYWRIGHT") and full_chrome(),
                     "bout en bout : OPENTV_TEST_PLAYWRIGHT + OPENTV_TEST_CHROME_FULL (Chromium complet) + node")
class TestAutoSoundTallVideo(_AutoSoundBench):
    """Vidéo PORTRAIT plus haute que l'écran (cadre 9:16 proportionnel à la largeur de la colonne élargie, hypothèse
    du banc média) : 0.7.28 (51c6057) exige la moitié de la VIDÉO à l'écran, impossible au-delà de 2160 px -> le post
    choisi joue sans son, même en défilant dedans. Contraste unique : témoin installé négatif, candidat positif.
    Limite : la géométrie réelle des vidéos verticales de X dans la colonne élargie n'est pas mesurée ici."""
    TALL_E2E = os.path.join(PI4, "tests", "e2e_x_autosound_tall.js")
    INSTALLED = "51c60578bfb1d61f67a597dad87287af730c67be"   # 0.7.28

    def run_tall(self, ext, label):
        cfg = {"chrome": full_chrome(), "ext": ext, "ext_id": xcontext.EXTENSION_ID, "label": label,
               "video_dir": SOUND_DIR}
        p = subprocess.run([NODE, self.TALL_E2E, os.environ["OPENTV_TEST_PLAYWRIGHT"], json.dumps(cfg)],
                           capture_output=True, timeout=300)
        self.assertEqual(p.returncode, 0, p.stdout.decode()[-3000:] + p.stderr.decode()[-3000:])
        return json.loads(p.stdout.decode().strip().splitlines()[-1])

    def check_tall(self, r):
        bad = []

        def want(cond, what):
            if not cond:
                bad.append(what)
        on = lambda st, i: st["vids"][i]["muted"] is False and st["vids"][i]["paused"] is False
        off = lambda st, i: st["vids"][i]["muted"] is True
        ini, steps = r["initial"], r["steps"]
        want(ini["activated"] is False and ini["audible"] == 0 and
             all(v["muted"] and not v["paused"] and not v["err"] for v in ini["vids"].values()),
             "sans geste : tout muet, tout joue")
        want(ini["vids"]["p"]["height"] > 2 * 1080 and ini["vids"]["q"]["height"] > 2 * 1080,
             "précondition : vidéos portrait plus de deux fois plus hautes que l'écran")
        by = lambda pid: [s for s in steps if s["post"] == pid]
        a, p, q, z = by("a"), by("p"), by("q"), by("z")
        want(len(a) == 1 and on(a[0], "a") and a[0]["rms"]["a"] >= AUDIBLE, "court a : son au premier ↓")
        want(bool(p) and off(p[0], "a") and a and a[0]["rms"]["a"] >= AUDIBLE and p[0]["rms"]["a"] <= SILENT,
             "a re-coupé en passant à p")
        want(bool(p) and all(on(s, "p") and s["rms"]["p"] >= AUDIBLE for s in p),
             "portrait p : son dès le choix et en lisant")
        want(bool(q) and q[0]["vids"]["q"]["screen"] < 0.5 and off(q[0], "q") and q[0]["rms"]["q"] <= SILENT and
             off(q[0], "p"), "portrait q : moins de la moitié de l'écran au choix -> muet (garde hors écran)")
        later = [s for s in q[1:] if s["vids"]["q"]["screen"] >= 0.5]
        want(bool(later) and all(on(s, "q") and s["rms"]["q"] >= AUDIBLE for s in later),
             "portrait q : son une fois la moitié de l'écran couverte")
        want(len(z) == 1 and z[0]["audible"] == 0 and all(v["muted"] for v in z[0]["vids"].values()),
             "fin du fil : tout muet")
        want(r["max_audible"] <= 1 and all(s["audible"] <= 1 for s in steps), "jamais deux sons")
        want(all(not v["paused"] for s in steps for v in s["vids"].values()), "aucune lecture arrêtée ni lancée")
        return bad

    def test_tall_portrait_video_gets_sound(self):
        r = self.run_tall(self.ext, "tall-after")
        self.assertEqual(self.check_tall(r), [], json.dumps(r, ensure_ascii=False)[:6000])

    def test_installed_0728_tall_portrait_stays_silent(self):
        """Témoin négatif : xsound.js de 0.7.28 (51c6057) sur la MÊME fixture."""
        if not shutil.which("git") or subprocess.run(["git", "-C", REPO, "cat-file", "-e", self.INSTALLED + "^{commit}"],
                                                     capture_output=True).returncode:
            self.skipTest("historique git %s absent" % self.INSTALLED)
        old = subprocess.run(["git", "-C", REPO, "show", self.INSTALLED + ":scripts/pi4/x-tv-extension/xsound.js"],
                             capture_output=True, check=True).stdout
        bad = self.check_tall(self.run_tall(self.ext_with("tall0728", {"xsound.js": old}), "tall-0728"))
        self.assertIn("portrait p : son dès le choix et en lisant", bad)
        self.assertIn("portrait q : son une fois la moitié de l'écran couverte", bad)
        for ok in ("sans geste : tout muet, tout joue", "précondition : vidéos portrait plus de deux fois plus hautes que "
                   "l'écran", "court a : son au premier ↓", "a re-coupé en passant à p", "jamais deux sons",
                   "portrait q : moins de la moitié de l'écran au choix -> muet (garde hors écran)",
                   "aucune lecture arrêtée ni lancée"):
            self.assertNotIn(ok, bad)


if __name__ == "__main__":
    unittest.main()
