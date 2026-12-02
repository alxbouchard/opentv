"""X TV — présentation « Fil salon » (0.7.28) sur la vraie page de X : repère, cadre vert, aide du prochain geste.

Bout en bout (Chromium complet réel, extension installée par install.sh, fixture LOCALE anonyme de e2e_x_actions.js,
thèmes sombre ET clair) : sur un post natif synthétique avec l'aide rendue, `.otvx-help::before` vaut « Fil salon » ;
le post choisi porte un contour rgb(193, 239, 133) (style calculé ET pixel peint de la capture) ; → met le focus
natif sur le VRAI bouton J'aime / Enregistrer du post, mêmes nœuds avant/après → et OK ; aucune action de page avant
OK ; l'aide nomme le prochain geste (Aimer / Retirer le J’aime / Enregistrer / Retirer le signet) d'après le
data-testid AFFICHÉ par la page, actualisé après OK (attente bornée), y compris quand la page change seule ou
remplace le bouton, et jamais inventé quand la page ne change rien. Aucune persistance de compte n'est observable
ici (aucun compte, aucun réseau, aucune Pi).

Témoins : 3bc7f23 (x.css/x.js sans Fil salon) et un mutant x.js dont l'aide suit le genre mémorisé au lieu du
data-testid courant, sur la MÊME fixture. Un seul Chromium à la fois (verrou externe de l'appelant).
"""
import json
import os
import shutil
import subprocess
import tempfile
import unittest

from tests._common import PI4
from tests.test_x_tv import EXT, EXT_DST, INSTALL, NODE, full_chrome, read, sh
from opentv_pi import xcontext

E2E = os.path.join(PI4, "tests", "e2e_x_salon.js")
REPO = os.path.dirname(os.path.dirname(PI4))
GREEN = "rgb(193, 239, 133)"
HINTS = {"like": "OK Aimer", "unlike": "OK Retirer le J’aime", "bookmark": "OK Enregistrer",
         "removeBookmark": "OK Retirer le signet"}


def act(post, action):
    return {"post": post, "href": "/u%s/status/%s" % (post, 200 + int(post[1:])), "action": action, "via": "click",
            "trusted": True, "detail": 0, "target": "self"}


def green(p, rgb=(193, 239, 133), tol=4):
    return all(abs(a - b) <= tol for a, b in zip(p, rgb))


def ring_solid(px):
    return bool(px) and all(green(p) for p in px)


def ring_dashed(px):   # traits verts ET creux sur la même colonne : pointillé réellement peint
    return bool(px) and any(green(p) for p in px) and not all(green(p) for p in px)


class TestSalonStatic(unittest.TestCase):
    def test_e2e_reuses_action_fixture(self):
        src = read(E2E)
        self.assertIn('path.join(__dirname, "e2e_x_actions.js")', src)
        for bad in (".click(", "dispatchEvent", "x.com/i/api", "fetch("):
            self.assertNotIn(bad, src, bad)
        fx = read(os.path.join(PI4, "tests", "e2e_x_actions.js"))
        self.assertEqual(fx.count("const STYLE = "), 1)
        self.assertEqual(fx.count("\n(async () => {"), 1)


@unittest.skipUnless(NODE and os.environ.get("OPENTV_TEST_PLAYWRIGHT") and full_chrome(),
                     "bout en bout : OPENTV_TEST_PLAYWRIGHT + OPENTV_TEST_CHROME_FULL (Chromium complet) + node")
class TestSalonEndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = tempfile.mkdtemp(prefix="otvxsalon", dir="/tmp")
        p = sh([INSTALL, "--root", cls.root, "--skip-preflight"])
        assert p.returncode == 0, p.stderr.decode()[-2000:]
        cls.ext = os.path.join(cls.root, EXT_DST.lstrip("/"))           # extension telle qu'installée

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.root, True)

    def run_e2e(self, ext, label):
        cfg = {"chrome": full_chrome(), "ext": ext, "ext_id": xcontext.EXTENSION_ID, "label": label}
        p = subprocess.run([NODE, E2E, os.environ["OPENTV_TEST_PLAYWRIGHT"], json.dumps(cfg)], capture_output=True,
                           timeout=300)
        self.assertEqual(p.returncode, 0, p.stdout.decode()[-3000:] + p.stderr.decode()[-3000:])
        out = json.loads(p.stdout.decode().strip().splitlines()[-1])
        self.assertTrue(out.get("ok"), out)
        return out["themes"]

    def ext_with(self, files):
        d = tempfile.mkdtemp(prefix="otvxsalonext", dir="/tmp")
        self.addCleanup(shutil.rmtree, d, True)
        ext = os.path.join(d, "ext")
        shutil.copytree(self.ext, ext)
        for name, text in files.items():
            with open(os.path.join(ext, name), "w", encoding="utf-8") as f:
                f.write(text)
        return ext

    def check(self, themes):
        """Contrat attendu ; renvoie la liste des écarts « thème: quoi » (vide = conforme)."""
        bad = []
        for theme, bg in (("dark", "rgb(0, 0, 0)"), ("light", "rgb(255, 255, 255)")):
            r = themes[theme]

            def want(cond, what):
                if not cond:
                    bad.append(theme + ": " + what)
            want(r["body_bg"] == bg, "fond du thème")
            # repère « Fil salon » : sur l'aide rendue, en mode post et en mode actions ; s'efface avec la bande
            for k in ("post", "sel_like", "ok_like", "a14_flip"):
                b = r[k]["before"]
                want(r[k]["help"] != "" and b and b["content"] == '"Fil salon"' and b["vis"] == "visible",
                     "Fil salon " + k)
            want(r["post"]["before"]["color"] == GREEN, "Fil salon vert")
            want(r["yield_on"]["help_yield"] and r["yield_on"]["before"]["vis"] == "hidden" and
                 r["yield_off"]["before"]["vis"] == "visible", "Fil salon s'efface avec la bande")
            # cadre du post choisi : style calculé ET pixel peint
            o = r["post"]["outline"]
            want(r["post"]["post"] == "a1" and o and o["color"] == GREEN and o["style"] == "solid", "contour vert")
            want(ring_solid(r["post_ring"]), "pixel du contour vert")
            o2 = r["sel_like"]["outline"]
            want(r["sel_like"]["acting"] and o2["color"] == GREEN and o2["style"] == "dashed", "contour actions vert")
            want(ring_dashed(r["sel_like_ring"]), "pixel du contour actions vert")
            # → : focus natif sur le VRAI bouton, mêmes nœuds, aucune action de page avant OK
            for k in ("sel_like", "sel_bm"):
                s = r[k]
                want(s["like_same"] and s["bm_same"], "mêmes nœuds natifs " + k)
            s = r["sel_like"]
            want(s["active_is_like"] and s["mark_is_like"] and s["active"] == "a1:like", "focus J'aime après →")
            want(s["acts"] == [] and s["open"] == [] and s["hot"] == [], "aucune action avant OK (J'aime)")
            want(HINTS["like"] in s["help"] and s["like_after"] == '"J\'aime"', "aide OK Aimer")
            # OK : un clic natif sur ce nœud, état AFFICHÉ par la page, aide actualisée dans le délai
            s = r["ok_like"]
            want(s["waited_ms"] >= 0, "aide actualisée après OK J'aime (≤ 2,5 s)")
            want(s["acts"] == [act("a1", "like")] and s["like_same"] and s["active_is_like"] and
                 s["like_tid"] == "unlike" and s["like_label"] == "262 J'aime. Aimé" and
                 s["like_after"] == '"Aimé · OK retire"', "J'aime : même nœud, état de la page")
            s = r["sel_bm"]
            want(s["active_is_bm"] and s["mark_is_bm"] and s["acts"] == [act("a1", "like")] and
                 HINTS["bookmark"] in s["help"] and s["bm_after"] == '"Enregistrer"', "focus Enregistrer, rien avant OK")
            s = r["ok_bm"]
            want(s["waited_ms"] >= 0 and s["acts"] == [act("a1", "like"), act("a1", "bookmark")] and s["bm_same"] and
                 s["active_is_bm"] and s["bm_tid"] == "removeBookmark", "aide actualisée après OK Enregistrer")
            s = r["sel_like2"]
            want(s["active_is_like"] and HINTS["unlike"] in s["help"] and len(s["acts"]) == 2, "→ revient sur Aimé")
            for k in ("ok_like", "ok_bm", "sel_like2"):
                want(r[k]["url"] == "/home" and r[k]["open"] == [] and r[k]["hot"] == [], "jamais d'ouverture " + k)
            # page qui ne change rien : l'aide reste « OK Aimer » sur toute la fenêtre échantillonnée
            want(all(x["acts"] == [act("a7", "like")] and x["like_tid"] == "like" and x["like_same"] and HINTS["like"] in x["help"]
                     and HINTS["unlike"] not in x["help"] for x in r["a7_after"]), "état inchangé : aide inchangée")
            # bouton remplacé par la page : focus sur le remplaçant, aide d'après lui
            want(r["a9_ok"]["waited_ms"] >= 0 and r["a9_ok"]["active_is_new"] and r["a9_ok"]["mark"] == "a9:unlike",
                 "remplaçant : focus et aide")
            # la page change seule l'état affiché (aucune touche) : l'aide suit, sans aucune action
            want(r["a14_sel"]["active_is_like"] and HINTS["like"] in r["a14_sel"]["help"], "a14 →")
            want(r["a14_flip"]["waited_ms"] >= 0 and r["a14_flip"]["acts"] == [] and r["a14_flip"]["like_same"],
                 "aide suit la page (Aimé)")
            want(r["a14_unflip"]["waited_ms"] >= 0 and r["a14_unflip"]["acts"] == [], "aide suit la page (J'aime)")
        return bad

    def test_salon_presentation_light_and_dark(self):
        t = self.run_e2e(self.ext, "candidate")
        self.assertEqual(self.check(t), [], json.dumps(t, ensure_ascii=False)[:8000])

    def git_show(self, ref, rel):
        if not shutil.which("git") or subprocess.run(["git", "-C", REPO, "cat-file", "-e", ref + "^{commit}"],
                                                     capture_output=True).returncode:
            self.fail("témoin %s absent : comparaison historique impossible" % ref)
        return subprocess.run(["git", "-C", REPO, "show", ref + ":scripts/pi4/x-tv-extension/" + rel],
                              capture_output=True, check=True).stdout.decode("utf-8")

    def test_previous_presentation_detected(self):
        """Témoin : x.css/x.js de 3bc7f23 (0.7.27, avant Fil salon), même fixture : écarts attendus, rien de plus
        sur les nœuds natifs, le focus et l'absence d'action avant OK."""
        bad = self.check(self.run_e2e(self.ext_with({rel: self.git_show("3bc7f23", rel) for rel in ("x.css", "x.js")}),
                                      "baseline"))
        for theme in ("dark", "light"):
            for what in ("Fil salon post", "contour vert", "pixel du contour vert", "aide OK Aimer",
                         "aide actualisée après OK J'aime (≤ 2,5 s)", "aide suit la page (Aimé)"):
                self.assertIn(theme + ": " + what, bad)
            for what in ("mêmes nœuds natifs sel_like", "focus J'aime après →", "aucune action avant OK (J'aime)"):
                self.assertNotIn(theme + ": " + what, bad)

    def test_hint_from_remembered_kind_detected(self):
        """Mutant : l'aide suit le genre mémorisé au → (actKind) au lieu du data-testid affiché par la page."""
        src = read(os.path.join(self.ext, "x.js"))
        old = '"act:" + ACTION_TESTIDS.indexOf(actEl.getAttribute("data-testid"))'
        self.assertEqual(src.count(old), 1)
        bad = self.check(self.run_e2e(self.ext_with({"x.js": src.replace(old, '"act:" + (actKind << 1)')}), "mut"))
        for theme in ("dark", "light"):
            for what in ("aide actualisée après OK J'aime (≤ 2,5 s)", "aide suit la page (Aimé)"):
                self.assertIn(theme + ": " + what, bad)
            self.assertNotIn(theme + ": contour vert", bad)


if __name__ == "__main__":
    unittest.main()
