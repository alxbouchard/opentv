"""X TV — message PROPRE de X (role=status / role=alert, en bas au centre) contre le bandeau d'aide OpenTV.

Constat de fixture (505f4f3, 0.7.26) : la bande opaque pleine largeur (z-index max, pointer-events:none) recouvre un
message de page posé en bas au centre : 0 % visible à bottom:0, 28,8 % à bottom:24 (pixels de la VRAIE capture).
elementFromPoint répond « message » même quand il est caché : la bande ne participe pas au test de point, seuls les
pixels prouvent la visibilité. Le message OpenTV (en haut) ne croise jamais un message du bas.

Correctif de PRÉSENTATION seulement : tant qu'un message de page rendu (≥ 24×16, visible, hors posts et hors OpenTV)
croise la bande, la bande s'efface (visibility, même boîte : bottomLimit et défilement inchangés), puis revient.
Géométrie seulement, jamais le texte du message ; aucun nouveau message OpenTV, aucune relance ; J'aime / Enregistrer /
OK inchangés. Cela peut RÉVÉLER le retour natif de X ; cela ne corrige NI ne prouve l'action sur le compte.
HYPOTHÈSE non mesurée sur le vrai X : géométrie et rôle du message (fixture anonyme, aucun réseau, aucun compte).
"""
import json
import os
import shutil
import subprocess
import tempfile
import unittest

from tests._common import PI4
from tests.test_x_tv import EXT, EXT_DST, INSTALL, NODE, code_only, full_chrome, read, sh
from opentv_pi import xcontext

XJS = os.path.join(EXT, "x.js")
XCSS = os.path.join(EXT, "x.css")
E2E = os.path.join(PI4, "tests", "e2e_x_popup.js")
REPO = os.path.dirname(os.path.dirname(PI4))
BASELINE = "505f4f3"   # 0.7.26 : bande toujours au-dessus du message de page
SAME = "J’aime non confirmé. Vérifie le cœur avant de réappuyer."
LISTENERS = ('  document.addEventListener("animationend", yieldHelp, true);\n'
             '  document.addEventListener("transitionend", yieldHelp, true);\n')
SIZE = "r.width >= 24 && r.height >= 16 && "


class TestPopupStatic(unittest.TestCase):
    def test_yield_is_presentation_only(self):
        src = code_only(read(XJS))
        y = src[src.index("function yieldHelp()"):src.index("function bottomLimit()")]
        for bad in ("textContent", "innerText", "innerHTML", "aria-label", "getAttribute", "toast(", ".click(",
                    "dispatchEvent", "focus(", "scrollBy", "setTimeout", "sendMessage", "preventDefault"):
            self.assertNotIn(bad, y, bad)
        self.assertIn('help.classList.toggle("otvx-help-yield", hit);', y)
        self.assertIn(SIZE, y)
        self.assertIn(LISTENERS, read(XJS))
        self.assertIn("    yieldHelp();\n  }\n  const observer", src)
        css = read(XCSS)
        self.assertIn("html.otvx-tv .otvx-help.otvx-help-yield {\n  visibility: hidden !important;\n}", css)


@unittest.skipUnless(NODE and os.environ.get("OPENTV_TEST_PLAYWRIGHT") and full_chrome(),
                     "bout en bout : OPENTV_TEST_PLAYWRIGHT + OPENTV_TEST_CHROME_FULL (Chromium complet) + node")
class TestPopupEndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = tempfile.mkdtemp(prefix="otvxpop", dir="/tmp")
        p = sh([INSTALL, "--root", cls.root, "--skip-preflight"])
        assert p.returncode == 0, p.stderr.decode()[-2000:]
        cls.ext = os.path.join(cls.root, EXT_DST.lstrip("/"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.root, True)

    def run_e2e(self, ext, label):
        cfg = {"chrome": full_chrome(), "ext": ext, "ext_id": xcontext.EXTENSION_ID, "label": label}
        p = subprocess.run([NODE, E2E, os.environ["OPENTV_TEST_PLAYWRIGHT"], json.dumps(cfg)], capture_output=True,
                           timeout=240)
        self.assertEqual(p.returncode, 0, p.stdout.decode()[-3000:] + p.stderr.decode()[-3000:])
        out = json.loads(p.stdout.decode().strip().splitlines()[-1])
        self.assertTrue(out.get("ok"), out)
        return out["r"]

    def ext_with(self, files):
        d = tempfile.mkdtemp(prefix="otvxpopext", dir="/tmp")
        self.addCleanup(shutil.rmtree, d, True)
        ext = os.path.join(d, "ext")
        shutil.copytree(self.ext, ext)
        for name, text in files.items():
            with open(os.path.join(ext, name), "w", encoding="utf-8") as f:
                f.write(text)
        return ext

    def check(self, r):
        bad = []

        def want(cond, what):
            if not cond:
                bad.append(what)
        full = r["top"]["during"]["pop_mark"]["frac"]          # message loin de la bande : référence non masquée
        want(full > 0.9, "référence top visible")
        for pop in r:
            s = r[pop]
            want(s["before"]["help_vis"] == "visible" and s["before"]["help_yellow_total"] > 500, "aide avant " + pop)
            want(s["after"]["help_vis"] == "visible" and s["after"]["help_yellow_total"] > 500 and
                 s["after"]["help"] == s["before"]["help"], "aide rétablie, même boîte " + pop)
            want(s["during"]["help"] == s["before"]["help"], "même boîte pendant " + pop)
            want([(a["post"], a["action"], a["trusted"]) for a in s["during"]["acts"]] == [("p1", "like", True)],
                 "un seul clic natif " + pop)
            want(s["during"]["act"] == ("like" if pop == "noop" else "unlike"), "état affiché " + pop)
        for pop in ("status", "alert", "anim", "css", "noop"):
            g = r[pop]["during"]
            want(g["inter_help"] > 0 and g["pop_mark"]["frac"] >= full - 0.005, "message de X visible " + pop)
            want(g["help_vis"] == "hidden", "bande effacée " + pop)
        want(r["noop"]["during2"]["toast_text"] == SAME and r["noop"]["during2"]["pop_mark"]["frac"] >= full - 0.005,
             "constat OpenTV inchangé, message de X visible")
        for pop in ("none", "top", "above", "sr"):          # loin de la bande, ou absent : aide intacte
            g = r[pop]["during"]
            want(g["help_vis"] == "visible" and g["help_yellow_total"] > 500, "aide intacte " + pop)
        return bad

    def test_page_message_wins_over_help_band(self):
        self.assertEqual(self.check(self.run_e2e(self.ext, "candidat")), [])

    def test_baseline_masks_page_message(self):
        files = {n: subprocess.check_output(["git", "-C", REPO, "show", "%s:scripts/pi4/x-tv-extension/%s" % (BASELINE, n)])
                 .decode() for n in ("x.js", "x.css")}
        r = self.run_e2e(self.ext_with(files), "temoin")
        self.assertEqual(r["status"]["during"]["pop_mark"]["frac"], 0)
        self.assertLess(r["alert"]["during"]["pop_mark"]["frac"], 0.3)
        self.assertEqual(r["status"]["during"]["efp"], ["pop"] * 5)   # le test de point ne voit pas la bande
        self.assertIn("message de X visible status", self.check(r))

    def test_mutants_fail(self):
        src = read(XJS)
        for mut, need in ((src.replace(LISTENERS, ""), "message de X visible css"),
                          (src.replace(SIZE, ""), "aide intacte sr")):
            self.assertNotEqual(mut, src)
            self.assertIn(need, self.check(self.run_e2e(self.ext_with({"x.js": mut}), "mutant")))


if __name__ == "__main__":
    unittest.main()
