"""X TV — J'aime / Enregistrer : OK de la télécommande -> activation NATIVE de Chromium, jamais muette ni remplacée.

Chaîne terrain : CEC Select (0x00) -> noyau rc-cec KEY_OK -> remappé KEY_ENTER par cec-bootstrap (OPENTV_CEC_KEYMAP=1)
-> Wayland -> Chromium « Enter ». Chromium n'active un vrai <button> qu'avec Entrée (keypress « \\r » -> clic de
confiance, detail 0) et seulement si la page n'a pas empêché l'action par défaut. x.js laisse ce geste à Chromium
et l'OBSERVE : sans clic natif (touche Select/Accept, keydown ou keypress empêché par la page, veto de recyclage), un
message dit pourquoi et le mode actions ne promet plus « OK Activer » en silence. Jamais de click(), d'événement
forgé, de raccourci X simulé ni d'API.

Bout en bout (Chromium complet réel, extension installée par install.sh, fixture LOCALE anonyme « façon X » : vrai
<button role=button type=button> avec div/svg aria-hidden/compteur imbriqués, gestionnaires délégués à la racine comme
react-native-web, raccourcis globaux de page). Quatre observations distinctes : bouton au focus, destinataire du clic
natif (journal de la page au moment du clic), état AFFICHÉ par la page, message OpenTV. La persistance sur le compte
X n'est PAS observable ici (aucun compte, aucun réseau). Témoin : 0.7.25 (52f2f00) sur la MÊME fixture.
"""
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
E2E = os.path.join(PI4, "tests", "e2e_x_actions.js")
REPO = os.path.dirname(os.path.dirname(PI4))
BASELINE = "52f2f00"   # 0.7.25 : OK sans clic natif muet (anneau et « OK Activer » restent)
STALE = "Le fil a changé : choisis de nouveau le post avec ↑ ↓, puis →."
OK_KEY = "OK n'est pas arrivé comme Entrée : Chromium n'a pas activé le bouton."
OK_PAGE = "OK reçu. Aucun clic natif observé ; vérifie l’état du bouton dans X."
OK_NONE = "OK n'a pas activé le bouton (aucun clic natif vu par OpenTV)."
SAME = ["J’aime non confirmé. Vérifie le cœur avant de réappuyer.", "Enregistrement non confirmé. Vérifie tes signets avant de réappuyer."]
SILENT_REFS = ("52f2f00", "35dba31")   # 0.7.25 et le suivi du clic seul : état inchangé jamais signalé


def act(post, action, via="click"):
    return {"post": post, "href": "/u%s/status/%s" % (post, 200 + int(post[1:])), "action": action, "via": via,
            "trusted": True, "detail": 0, "target": "self"}


class TestOkStatic(unittest.TestCase):
    def test_watch_observes_only(self):
        src = code_only(read(XJS))
        w = src[src.index("function watchOk(e, btn)"):src.index("function quotedMedia(post, node)")]
        for bad in (".click(", "dispatchEvent", "focus(", "preventDefault", "Event(", "sendMessage"):
            self.assertNotIn(bad, w, bad)
        self.assertIn("if (actKind > 1) { return; }", w)   # bouton son : hors suivi
        self.assertIn('if (e.key === "Select" || e.key === "Accept") { toast(MSG_OK_KEY); return; }', w)
        self.assertIn("if (!w.clicked) { stopState(); toast(w.ev.defaultPrevented ? MSG_OK_PAGE : MSG_OK_NONE); }", w)
        # état affiché : lecture seule, borné, même post / permalien / genre, jamais un succès annoncé
        self.assertNotIn("setAttribute", w)
        self.assertEqual(int(re.search(r"const STATE_MS = (\d+);", src).group(1)), 1500)
        js = w[w.index("function judgeState(w)"):]
        self.assertIn("if (stWatch !== w) { return; }", js)
        release = w[w.index("function okReleased(e)"):w.index("function kindState(")]
        self.assertIn("!e.isTrusted", release)
        self.assertIn("(e.code || e.key) !== heldAction.code", release)
        self.assertEqual(src.count("setTimeout(() => judgeState("), 1)
        self.assertIn("setTimeout(() => judgeState(state), STATE_MS)", release)
        self.assertIn("setTimeout(quitActions, OK_HOLD_MS)", w)
        self.assertIn("if (focused !== p || !p.isConnected || focusedKey !== w.key || permalink(p) !== w.key", js)
        self.assertIn("if (kindState(p, w.kind) === w.before) {\n      toast(MSG_X_SAME[w.kind]);", js)
        self.assertIn('window.addEventListener("pagehide", clearOffer, true);', src)
        self.assertIn("function clearOffer() {\n    okWatch = null;\n    stopState();", src)
        ok = src[src.index('if (a === "ok" && acting) {'):src.index("const feed = feedMode();")]
        self.assertIn("} else { watchOk(e, ae); }", ok)
        ck = src[src.index('window.addEventListener("click", (e) => {'):]
        ck = ck[:ck.index("}, true);")]
        self.assertIn("if (okWatch && okWatch.btn === e.target) { okWatch.clicked = true; }", ck)
        self.assertLess(ck.index("e.preventDefault();"), ck.index("quitActions();"))   # veto visible, jamais muet
        self.assertIn("toast(MSG_STALE);", ck)
        self.assertIn('window.addEventListener("keyup", okReleased, true);', src)


@unittest.skipUnless(NODE and os.environ.get("OPENTV_TEST_PLAYWRIGHT") and full_chrome(),
                     "bout en bout : OPENTV_TEST_PLAYWRIGHT + OPENTV_TEST_CHROME_FULL (Chromium complet) + node")
class TestOkEndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = tempfile.mkdtemp(prefix="otvxacts", dir="/tmp")
        p = sh([INSTALL, "--root", cls.root, "--skip-preflight"])
        assert p.returncode == 0, p.stderr.decode()[-2000:]
        cls.ext = os.path.join(cls.root, EXT_DST.lstrip("/"))           # extension telle qu'installée

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.root, True)

    def run_e2e(self, ext, label):
        cfg = {"chrome": full_chrome(), "ext": ext, "ext_id": xcontext.EXTENSION_ID, "label": label}
        p = subprocess.run([NODE, E2E, os.environ["OPENTV_TEST_PLAYWRIGHT"], json.dumps(cfg)], capture_output=True,
                           timeout=240)   # un seul Chromium à la fois
        self.assertEqual(p.returncode, 0, p.stdout.decode()[-3000:] + p.stderr.decode()[-3000:])
        out = json.loads(p.stdout.decode().strip().splitlines()[-1])
        self.assertTrue(out.get("ok"), out)
        return out["r"]

    def ext_with(self, xjs_text):
        d = tempfile.mkdtemp(prefix="otvxactsext", dir="/tmp")
        self.addCleanup(shutil.rmtree, d, True)
        ext = os.path.join(d, "ext")
        shutil.copytree(self.ext, ext)
        with open(os.path.join(ext, "x.js"), "w", encoding="utf-8") as f:
            f.write(xjs_text)
        return ext

    def check(self, r):
        """Contrat attendu ; renvoie la liste des écarts (vide = conforme)."""
        bad = []

        def want(cond, what):
            if not cond:
                bad.append(what)
        for p in ("a1", "a2", "a3", "a4", "a5", "a6"):
            want(r[p + "_sel"]["act"] == p + ":like" and r[p + "_sel"]["act_is_active"], "→ focus natif " + p)
        want(r["a1_sel"]["acts"] == [] and r["a1_sel"]["toast"] == "", "→ seul : aucun clic, aucun message")
        # vrai <button> imbriqué : UN clic natif de confiance (detail 0, cible = le bouton) par OK, post et genre exacts
        want(r["a1_ok"]["acts"] == [act("a1", "like")] and r["a1_ok"]["act"] == "a1:unlike" and
             r["a1_ok"]["act_is_active"] and r["a1_ok"]["toast"] == "", "OK : J'aime natif, état affiché, muet")
        want(r["a1_ok2"]["acts"] == [act("a1", "like"), act("a1", "bookmark")] and r["a1_ok2"]["toast"] == "",
             "OK : Enregistrer natif")
        want(r["a1_ok3"]["acts"][-1:] == [act("a1", "unlike")] and r["a1_ok3"]["toast"] == "", "OK : retrait natif")
        want(all(r[k]["url"] == "/home" and r[k]["open"] == [] and r[k]["hot"] == []
                 for k in ("a1_ok", "a1_ok2", "a1_ok3", "a2_ok", "a4_held")), "jamais d'ouverture ni de raccourci")
        # [role=button] non natif : la page agit elle-même au keyup ; OpenTV n'affirme rien et ne clique pas
        want(r["a2_ok"]["acts"] == [act("a2", "like", "keyup")] and r["a2_ok"]["toast"] == "", "[role=button] : page")
        want(r["a3_ok"]["acts"] == [] and r["a3_ok"]["act"] is None and r["a3_ok"]["toast"] == STALE, "recyclé : rien")
        want(r["a4_held"]["acts"] == [act("a4", "like")] and r["a4_held"]["toast"] == "", "OK tenu : une activation")
        # touche non Entrée : aucune activation, aucune substitution, message (le mode reste)
        want(r["a5_select"]["acts"] == [] and r["a5_select"]["act"] == "a5:like" and r["a5_select"]["toast"] == OK_KEY,
             "Select : dit, jamais remplacé")
        want(r["a5_accept"]["acts"] == [] and r["a5_accept"]["toast"] == OK_KEY, "Accept : dit, jamais remplacé")
        # clic natif détourné vers un autre bouton : veto VISIBLE (anneau retiré, message), puis OK consommé
        want(r["a6_ok"]["acts"] == [] and r["a6_ok"]["act"] is None and r["a6_ok"]["toast"] == STALE,
             "veto du clic : visible")
        want(r["a6_ok2"]["acts"] == [] and r["a6_ok2"]["url"] == "/home", "après veto : rien")
        # page qui empêche l'action par défaut (hypothèse de contrôle) : dit, jamais remplacé
        want(r["x_ok"]["acts"] == [] and r["x_ok"]["keys"] == ["Enter!"] and r["x_ok"]["toast"] == OK_PAGE,
             "keydown empêché : dit")
        want(r["k_ok"]["acts"] == [] and r["k_ok"]["toast"] == OK_NONE, "keypress empêché : dit")
        # état AFFICHÉ après un OK reçu (fenêtre bornée) : constat seulement si même post, même genre, rien changé
        want(all(r[k]["toast"] == "" for k in ("a1_settle", "a2_settle", "a4_settle")), "état changé : muet")
        want(r["x_settle"]["toast"] == OK_PAGE and r["k_settle"]["toast"] == OK_NONE, "sans clic : jamais « OK reçu »")
        want(r["a7_ok"]["acts"] == [act("a7", "like")] and r["a7_ok"]["toast"] == "" and
             r["a7_settle"]["toast"] == SAME[0] and r["a7_settle"]["act"] == "a7:like", "clic natif ignoré : dit")
        want(r["a7_ok_bm"]["acts"] == [act("a7", "bookmark")] and r["a7_settle_bm"]["toast"] == SAME[1],
             "Enregistrer ignoré : dit")
        want(r["a8_ok"]["acts"] == [act("a8", "like", "keyup")] and r["a8_settle"]["toast"] == SAME[0],
             "[role=button] sans effet : dit")
        want(r["a9_settle"]["acts"] == [act("a9", "like")] and r["a9_settle"]["act"] == "a9:unlike" and
             r["a9_settle"]["toast"] == "", "nœud remplacé : muet")
        want(r["a10_ok"]["act"] == "a10:like" and r["a10_settle"]["act"] == "a10:unlike" and
             r["a10_settle"]["toast"] == "", "changement tardif : muet")
        want(r["a11_settle"]["acts"] == [act("a11", "like")] and r["a11_settle"]["toast"] == STALE,
             "post recyclé pendant l'attente : jamais X")
        want(r["a12_settle"]["acts"] == [act("a12", "like"), act("a12", "unlike")] and r["a12_settle"]["toast"] == "",
             "double OK : un clic par appui, muet")
        want(r["a13_settle"]["post"] == "a14" and r["a13_settle"]["acts"] == [act("a13", "like")] and
             r["a13_settle"]["toast"] == "", "post quitté pendant l'attente : jamais X")
        return bad

    def test_ok_native_and_never_silent(self):
        r = self.run_e2e(self.ext, "candidate")
        self.assertEqual(self.check(r), [], json.dumps(r, ensure_ascii=False)[:6000])

    def old_xjs(self, ref):
        if not shutil.which("git") or subprocess.run(["git", "-C", REPO, "cat-file", "-e", ref + "^{commit}"],
                                                     capture_output=True).returncode:
            self.fail("témoin %s absent : comparaison historique impossible" % ref)
        return subprocess.run(["git", "-C", REPO, "show", ref + ":scripts/pi4/x-tv-extension/x.js"],
                              capture_output=True, check=True).stdout.decode("utf-8")

    def test_previous_refs_silent_when_state_unchanged(self):
        """Témoins 0.7.25 et 2e6b1fd : clic natif reçu ou [role=button] sans effet -> aucun mot."""
        for ref in SILENT_REFS:
            with self.subTest(ref=ref):
                r = self.run_e2e(self.ext_with(self.old_xjs(ref)), "silent-" + ref)
                self.assertEqual((r["a7_settle"]["acts"], r["a7_settle"]["toast"]), ([act("a7", "like")], ""))
                self.assertEqual((r["a8_settle"]["acts"], r["a8_settle"]["toast"]), ([act("a8", "like", "keyup")], ""))
                bad = self.check(r)
                for what in ("clic natif ignoré : dit", "Enregistrer ignoré : dit", "[role=button] sans effet : dit"):
                    self.assertIn(what, bad)

    def test_baseline_is_silent_on_same_fixture(self):
        """Témoin 0.7.25 : Entrée active déjà (la voie native n'est pas en cause sur cette fixture), mais tout OK sans
        clic natif laisse l'anneau et « OK Activer » sans un mot — l'état de la photo terrain."""
        r = self.run_e2e(self.ext_with(self.old_xjs(BASELINE)), "baseline")
        self.assertEqual(r["a1_ok"]["acts"], [act("a1", "like")])
        for k, post in (("a5_select", "a5"), ("x_ok", "a1"), ("k_ok", "a1"), ("a6_ok", "a6")):
            self.assertEqual((r[k]["acts"], r[k]["act"], r[k]["toast"]), ([], post + ":like", ""), k)
            self.assertIn("OK Activer", r[k]["help"], k)
        bad = self.check(r)
        for what in ("Select : dit, jamais remplacé", "veto du clic : visible", "keydown empêché : dit",
                     "keypress empêché : dit"):
            self.assertIn(what, bad)

    def test_mutants_detected(self):
        mutants = {
            "no_click_seen": ("if (okWatch && okWatch.btn === e.target) { okWatch.clicked = true; }", "",
                              "OK : J'aime natif, état affiché, muet"),
            "silent_veto": ("      okWatch = null;\n      stopState();\n      quitActions();\n      toast(MSG_STALE);\n      return;\n", "",
                            "veto du clic : visible"),
            "role_button_claim": ('    if (btn.tagName === "BUTTON") {\n', "    {\n", "[role=button] : page"),
            "no_key_check": ('if (e.key === "Select" || e.key === "Accept") { toast(MSG_OK_KEY); return; }', "",
                             "Select : dit, jamais remplacé"),
            "no_same_toast": ("toast(MSG_X_SAME[w.kind]);", "",
                              "clic natif ignoré : dit"),
            "blame_any_post": ("if (focused !== p || !p.isConnected || focusedKey !== w.key || permalink(p) !== w.key || "
                               "dialogOpen() ||\n        actKey !== w.key || actKind !== w.kind || !NAV || !NAV.renderedPost(p)) { return; }", "",
                               "post quitté pendant l'attente : jamais X"),
            "old_watch_judges": ([("    if (stWatch !== w) { return; }\n", ""),
                                  ("    stopState();\n    if (actKind > 1)", "    if (actKind > 1)")],
                                 None, "double OK : un clic par appui, muet"),
            "native_only_state": ("      okWatch = { btn: btn, ev: e, clicked: false };\n    }\n    watchState();",
                                  "      okWatch = { btn: btn, ev: e, clicked: false };\n      watchState();\n    }",
                                  "[role=button] sans effet : dit"),
        }
        src = read(os.path.join(self.ext, "x.js"))
        for name, (old, new, expect) in mutants.items():
            with self.subTest(mutant=name):
                mut = src
                for o, n in (old if isinstance(old, list) else [(old, new)]):
                    self.assertEqual(mut.count(o), 1, (name, o))
                    mut = mut.replace(o, n)
                bad = self.check(self.run_e2e(self.ext_with(mut), "mut-" + name))
                self.assertIn(expect, bad, (name, bad))


if __name__ == "__main__":
    unittest.main()
