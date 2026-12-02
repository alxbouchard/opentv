"""X TV 0.7.14 — fil X à la TV : largeur réelle 1080p, médias et vidéos de X intacts, J'aime / Enregistrer (signet)
du post choisi à la télécommande, par le VRAI geste de Chromium.

- statique : x.css ne masque jamais un [role=group] hors de la rangée d'actions (lecteur, commandes vidéo, galeries) ni
  ne restyle un média ; x.js n'appelle jamais click(), dispatchEvent, submit, play() ni une API ; seuls focus() et
  blur() touchent aux boutons ; aucune mémoire d'état du compte ; vidéos de test exactes (sha256) ;
- bout en bout (Chromium complet réel, extension installée par install.sh, fixtures LOCALES anonymes, aucun compte) :
  témoin AVANT (extension 0.7.13 du commit de base) puis APRÈS : géométrie de la colonne, du post et des lignes de
  texte, médias sans déformation, vidéos H.264 (MSE et progressive) et VP9 à l'écran (pixel de la capture + image
  décodée), commandes vidéo visibles, aucune lecture lancée ; → / ← / ↑ ↓ / OK, répétitions, DOM réutilisé, posts
  cités, bouton absent, post long, ouverture, retour, partage, fenêtre modale et connexion ; mutants des gardes.
Genre de l'action (« kinds ») : J'aime retiré ou muté sur place -> jamais Enregistrer à sa place (restauration par
genre, jamais par rang), OK périmé consommé sans ouvrir le post, bascule J'aime/Aimé du même genre conservée, J'aime
seul dans un [role=group] imbriqué -> Enregistrer voisin atteignable ; témoin d9500d1 (0.7.23) qui reproduit les deux
défauts sur la MÊME fixture et mutants. Rangée SCINDÉE (aucun groupe commun) : repli strict, deux vrais <button> propres,
visibles, de genres distincts, chacun dans un groupe propre (harnais Node des VRAIES fonctions + fixture Chromium). Un « Aimé » affiché est l'état du DOM de X, jamais une preuve de persistance.
Limite : la fixture imite la chaîne react-native-web de X ; le DOM réel de x.com n'a pas été mesuré (refus du
navigateur sans tête) et la session X réelle sur la Pi (Wayland/HDMI, CEC) n'est PAS couverte ici.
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
from opentv_pi import VERSION, xcontext

XJS = os.path.join(EXT, "x.js")
XCSS = os.path.join(EXT, "x.css")
E2E = os.path.join(PI4, "tests", "e2e_x_feed.js")
ACTIONS_HARNESS = os.path.join(PI4, "tests", "x_feed_actions_harness.js")
VIDEO_DIR = os.path.join(PI4, "tests", "fixtures", "x-video")
# vidéos synthétiques anonymes (640×360, 3 s, première image rouge ; métadonnées : encodeur seulement)
VIDEO_SHA = {"h264_prog.mp4": "4ded146a108249fea98cc40b108b1015cccd17948845601c9aed75938e1886c2",
             "h264_frag.mp4": "4316ff13c03bb6d5099a1eed2d8e1e72f6385047494aee3d60442d902313feb0",
             "vp9.webm": "afeacd6b84980456989fff9b762e24c341a4dc0befc1d99e69cb172f5771da42"}
BASELINE = "746cd87"   # 0.7.13 déployée : témoin « avant »
KINDS_BASELINE = "d9500d1"   # 0.7.23 : restauration par rang, rangée = groupe le plus interne (défauts audités)
REPO = os.path.dirname(os.path.dirname(PI4))
ACTION_LINE = 'const ACTION_TESTIDS = ["like", "unlike", "bookmark", "removeBookmark"];'
# 0.7.15 : les SEULS masquages du fil dans un post : contrôles identifiés un par un, jamais un conteneur
COL = 'html.otvx-tv [data-testid="primaryColumn"] '
HIDDEN_CONTROLS = (
    COL + 'article :is(button, [role="button"]):is([data-testid="reply"], [data-testid="retweet"], '
    '[data-testid="unretweet"])',
    COL + 'article a[href*="/status/"][href$="/analytics"]',
    COL + 'article article :is(button, [role="button"]):is([data-testid="like"], [data-testid="unlike"], '
    '[data-testid="bookmark"], [data-testid="removeBookmark"])',
)
# revue de 2f4c74d : TOUS les autres masquages (display:none), indépendamment du mot « article » — interface de la PAGE
# seulement (jamais un ancêtre du fil), chacun exclu de l'intérieur d'un post par :not(article *) ; plus le message
# de l'extension caché. AUCUNE enveloppe générique (placementTracking retiré, sans heuristique de remplacement).
PAGE_CHROME = tuple("html.otvx-tv " + s + ":not(article *)" for s in (
    'header[role="banner"]', '[data-testid="sidebarColumn"]', '[data-testid="DMDrawer"]',
    '[data-testid="GrokDrawer"]', '[data-testid="BottomBar"]', '[data-testid="sheetDialog"] ~ [data-testid="mask"]',
    '[data-testid="primaryColumn"] [data-testid="toolBar"]',
    '[data-testid="primaryColumn"] [data-testid="tweetTextarea_0_label"]'))
OWN_UI_HIDDEN = ("html.otvx-tv .otvx-toast[hidden]",)
OWN_UI_YIELD = "html.otvx-tv .otvx-help.otvx-help-yield"   # test_x_popup : même boîte, jamais une interface de X
ALL_HIDDEN = PAGE_CHROME + HIDDEN_CONTROLS + OWN_UI_HIDDEN
# enveloppes et ancêtres possibles d'un média ou du fil : jamais nommés par un masquage, nulle part
NEVER_HIDDEN_TOKENS = ("placementTracking", "cellInnerDiv", "tweetPhoto", "videoPlayer", "videoComponent", "card.",
                       "role=\"group\"", "role=\"link\"", "role=\"region\"", ":has(", "main", "section", "div", "span",
                       "[aria-label", "[class", "[style", "data-otvx")
STALE = "Le fil a changé : choisis de nouveau le post avec ↑ ↓, puis →."
NOACT = "Ce post n'a pas de bouton J'aime ou Enregistrer visible."
NOKEY = "Reviens une fois à l'accueil OpenTV (touche Accueil), puis réessaie."


def no_comments(js):
    return code_only(re.sub(r"/\*.*?\*/", "", js, flags=re.S))


def split_top(sel):
    """Sélecteurs d'une règle, séparés aux virgules de PREMIER niveau (jamais dans :is/:has/:not)."""
    out, depth, cur = [], 0, ""
    for ch in sel:
        depth += ch == "("
        depth -= ch == ")"
        if ch == "," and depth == 0:
            out.append(cur.strip())
            cur = ""
        else:
            cur += ch
    out.append(cur.strip())
    return [s for s in out if s]


def css_rules(css):
    body = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    return [(split_top(m.group(1)), m.group(2)) for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", body)]


class TestFeedStatic(unittest.TestCase):
    def test_video_fixtures_exact(self):
        self.assertEqual(sorted(os.listdir(VIDEO_DIR)), sorted(VIDEO_SHA))
        for name, sha in VIDEO_SHA.items():
            with open(os.path.join(VIDEO_DIR, name), "rb") as f:
                self.assertEqual(hashlib.sha256(f.read()).hexdigest(), sha, name)

    def test_css_never_hides_media_or_generic_groups(self):
        """0.7.15 : dans un post, seuls des contrôles identifiés PAR EUX-MÊMES sont masqués (Répondre, Republier,
        statistiques ; boutons d'un post cité) : aucun [role=group], aucune enveloppe ni élément sans marqueur visé,
        aucun data-otvx-bar. Aucun média restylé (ni object-fit ni hauteur). Revue de 2f4c74d : la liste exacte couvre
        TOUS les display:none (avec ou sans « article ») ; aucune enveloppe générique (placementTracking…)."""
        rules = css_rules(read(XCSS))
        self.assertTrue(rules)
        hides = []
        for sels, body in rules:
            for s in sels:
                self.assertTrue(s.startswith("html.otvx-tv"), s)   # inerte hors du fil
                self.assertNotIn("data-otvx-bar", s)
                self.assertNotIn("placementTracking", s)
                if re.search(r"display\s*:\s*none", body):
                    hides.append(s)
                    self.assertNotIn('role="group"', s)
                    self.assertNotIn(":has(", s)
                    for tok in NEVER_HIDDEN_TOKENS:
                        self.assertNotIn(tok, s.replace('[data-testid="primaryColumn"] ', ""), (tok, s))
                elif 'role="group"' in s:   # autre règle : seulement les vrais boutons d'action (icônes, taille)
                    self.assertRegex(s, r'\[role="group"\] (:is\()?\[data-testid="(like|unlike|bookmark|removeBookmark)"\]')
                for media in ("video", "videoPlayer", "videoComponent", "tweetPhoto", "img", "card"):
                    self.assertNotRegex(s, r"\b%s\b" % media, s)   # aucun média ciblé, nulle part
                if s == OWN_UI_YIELD:   # seule exception : la bande d'aide OpenTV elle-même, sous un message de X
                    self.assertEqual(body.strip(), "visibility: hidden !important;")
                    continue
                for kw in ("visibility", "opacity: 0", "height: 0", "max-height", "clip", "content-visibility"):
                    self.assertNotIn(kw, body.replace("visibility: visible", ""), (kw, s))   # aucun autre masquage
        self.assertEqual(tuple(hides), ALL_HIDDEN)                   # liste EXACTE de tous les masquages
        for s in PAGE_CHROME:                                         # interface de page : jamais dans un post
            self.assertTrue(s.endswith(":not(article *)"), s)
            self.assertEqual(s.count("article"), 1, s)
        css = read(XCSS)
        for bad in ("object-fit", "max-height", "autoplay", "@import", "url("):
            self.assertNotIn(bad, re.sub(r"/\*.*?\*/", "", css, flags=re.S), bad)
        for f in ("x.js", "nav.js", "xentry.js", "background.js"):
            src = no_comments(read(os.path.join(EXT, f)))
            for bad in (".play(", "autoplay", ".pause(", "currentTime", "setVolume"):
                self.assertNotIn(bad, src, (f, bad))                   # aucune lecture forcée ni arrêtée
            self.assertEqual(re.findall(r"\.volume\s*=(?!=)", src), [], f)   # volume jamais écrit
            # son : UNE seule écriture de « muted », dans toggleSound (OK humain vérifié, test_x_sound) ; ailleurs aucune
            muted_w = re.findall(r"\.muted\s*=(?!=)", src)
            if f == "x.js":
                self.assertEqual(muted_w, [".muted ="], f)
                ts = src[src.index("function toggleSound()"):src.index("function soundKey(a)")]
                self.assertIn("v.muted = !v.muted;", ts)
            else:
                self.assertNotIn(".muted", src, f)

    def test_xjs_actions_are_focus_only_and_native(self):
        """x.js : identifiants des VRAIS boutons sur UNE ligne exacte ; seuls focus() et blur() les touchent ; OK sur un
        bouton : rien ici (Chromium active), sinon bloqué (répétition, bouton qui n'est plus celui du post choisi)."""
        raw = read(XJS)
        src = no_comments(raw)
        self.assertEqual(src.count(ACTION_LINE), 1)
        rest = src.replace(ACTION_LINE, "")
        for bad in (".click(", "dispatchEvent", "requestSubmit", ".submit(", "KeyboardEvent", "MouseEvent",
                    "PointerEvent", "new Event(", "fetch(", "XMLHttpRequest", "WebSocket", "localStorage",
                    "sessionStorage", "chrome.storage", "indexedDB", "document.cookie", "innerHTML", "eval(",
                    "retweet", "reply", "tweetButton", "\"like\"", "'like'", "unlike", "bookmark"):
            self.assertNotIn(bad, rest, bad)
        self.assertEqual(src.count("sendMessage("), 1)                    # partage seulement (←)
        self.assertEqual(src.count(".focus("), 1)                        # focusAction : focus natif seulement
        self.assertIn("btn.focus({ preventScroll: true });", src)
        ok = src[src.index('if (a === "ok" && acting) {'):src.index('const feed = feedMode();')]
        self.assertLess(src.index(ok), src.index('if (!feed || dialogOpen()'))
        self.assertIn("if (e.repeat || !actionValid(ae) || dialogOpen()) {", ok)
        calls = set(re.findall(r"([A-Za-z_.]+)\(", ok))
        self.assertEqual(calls, {"actionValid", "leaveButton", "toast", "dialogOpen", "watchOk",
                                 "e.preventDefault", "e.stopImmediatePropagation", "NAV.markHandled"}, calls)
        av = src[src.index("function actionValid(node)"):src.index("function permalink(post)")]
        for need in ("node === actEl", "actEl.isConnected", "ownerPost(actEl) === focused", "actKey !== null",
                     "permalink(focused) === actKey", "actions(focused).indexOf(actEl) >= 0"):
            self.assertIn(need, av)
        lf = src[src.index('} else if (a === "left") {'):src.index("} else {   //")]
        self.assertIn("leftGuardUntil = performance.now() + LEFT_GUARD_MS;", lf)
        self.assertIn("else if (!e.repeat && performance.now() >= leftGuardUntil) { shareFocused(); }", lf)
        self.assertEqual(int(re.search(r"const LEFT_GUARD_MS = (\d+);", src).group(1)), 700)
        # rangée d'actions : jamais un groupe qui contient un média ; boutons du post lui-même seulement
        self.assertIn("return rowOf(post);", src)   # 0.7.15 : rangée la plus interne de CE post, même mixte
        self.assertIn("ownerPost(b) === post && usable(b)", src)
        self.assertIn("if (!e.isTrusted) { return; }", src)
        # genre, jamais rang : restauration et OK vérifiés sur le data-testid COURANT ; OK périmé jamais une ouverture
        self.assertNotIn("actIdx", src)
        self.assertIn("actKind >= 0 && kindOf(actEl) === actKind", av)
        ra = src[src.index("function restoreAct()"):src.index("function enterActions()")]
        self.assertIn("filter((b) => kindOf(b) === actKind)", ra)
        self.assertIn("if (same.length !== 1) { return false; }", ra)
        op = src[src.index("function open()"):src.index("function extract(post)")]
        self.assertLess(op.index("if (staleOk) { toast(MSG_STALE); return true; }"), op.index("location.assign(p);"))
        self.assertIn("staleOk = true;", src[src.index("function quitActions()"):src.index("function restoreAct()")])
        # rangée scindée : repli seulement sans groupe commun, deux vrais boutons propres visibles de genres distincts
        sp = src[src.index("function nativeAction(b)"):src.index("function actions(post)")]
        for need in ('b.tagName === "BUTTON" && (b.type === "button" || !b.form)', "own(post, ACTION_SEL).filter(usable)",
                     "bs.length !== 2 || kindOf(bs[0]) === kindOf(bs[1])",
                     "nativeAction(b) && groups.some((g) => g.contains(b))",
                     "if (groups.some((g) => bs.every((b) => g.contains(b)))) { return []; }"):
            self.assertIn(need, sp)
        ac = src[src.index("function actions(post)"):src.index("function actionButton(node)")]
        self.assertIn(": splitRow(post);", ac)
        self.assertEqual(src.count("splitRow("), 2)                       # définition + repli de actions() seulement

    def test_help_and_docs_french(self):
        src = read(XJS)
        for need in ("J'aime / Enregistrer", "Partager à Hermit ou Muse", "Bouton suivant", "Revenir au post",
                     "Aimé · OK retire", "Enregistré · OK retire"):
            self.assertTrue(need in src or need in read(XCSS), need)
        readme = read(os.path.join(PI4, "README.md"))
        for need in ("0.7.14", "0.7.15", "J'aime", "Enregistrer", "→", "Aimé · OK retire"):
            self.assertIn(need, readme)
        self.assertEqual(VERSION, "0.7.28")
        self.assertEqual(json.loads(read(os.path.join(EXT, "manifest.json")))["version"], VERSION)


# sélection attendue (actions(post) = boutons atteignables par →, dans l'ordre du DOM)
HARNESS_ACTIONS = {
    "flat": ["like", "bm"], "nested": ["like", "bm"], "media_flat": ["like", "bm"],
    "split": ["like", "bm"], "split_states": ["bm", "like"], "split_quoted": ["like", "bm"],
    "split_quoted_only": ["like"], "split_quoted_in_group": ["like"], "split_same_kind": [], "split_three": [], "split_ungrouped_third": [],
    "split_div": [], "split_link": [], "split_submit": [], "split_notype": ["like", "bm"],
    "split_hidden_third": ["like", "bm"], "split_hidden_pair": ["like"], "split_disabled": ["like"],
    "split_inert": ["like"], "ungrouped_pair": [], "detached": [],
}


@unittest.skipUnless(NODE, "node absent")
class TestFeedActionsHarness(unittest.TestCase):
    """Sans navigateur : les VRAIES fonctions de sélection de x.js sur un DOM factice. Ne prouve ni l'activation native
    ni la géométrie (voir TestFeedEndToEnd, mode « kinds »)."""

    def run_harness(self, xjs):
        p = subprocess.run([NODE, ACTIONS_HARNESS, xjs], capture_output=True, timeout=30)
        self.assertEqual(p.returncode, 0, p.stderr.decode()[-2000:])
        return json.loads(p.stdout.decode().strip().splitlines()[-1])

    def test_selection_variants(self):
        r = self.run_harness(XJS)
        self.assertEqual({k: v["actions"] for k, v in r.items() if "actions" in v}, HARNESS_ACTIONS)
        for k in ("split", "split_states", "split_quoted", "split_notype", "split_hidden_third"):
            self.assertFalse(r[k]["row"], k)                              # repli seulement sans groupe commun
            self.assertEqual(r[k]["split"], r[k]["actions"], k)
        for k in ("flat", "nested", "media_flat", "split_quoted_only", "split_quoted_in_group", "split_hidden_pair"):
            self.assertTrue(r[k]["row"], k)
            self.assertEqual(r[k]["split"], [], k)                        # rowOf seul décide
        self.assertEqual(r["common_direct"]["split"], [])
        self.assertNotIn("qlike", json.dumps(r))
        self.assertNotIn("qbm", json.dumps(r))                            # jamais un bouton de post cité

    def test_baseline_d9500d1_negative_control(self):
        if not shutil.which("git") or subprocess.run(["git", "-C", REPO, "cat-file", "-e", KINDS_BASELINE + "^{commit}"],
                                                     capture_output=True).returncode:
            self.skipTest("historique git %s absent" % KINDS_BASELINE)
        d = tempfile.mkdtemp(prefix="otvxharness", dir="/tmp")
        self.addCleanup(shutil.rmtree, d, True)
        old = os.path.join(d, "x.js")
        with open(old, "wb") as f:
            f.write(subprocess.run(["git", "-C", REPO, "show", KINDS_BASELINE + ":scripts/pi4/x-tv-extension/x.js"],
                                   capture_output=True, check=True).stdout)
        r = self.run_harness(old)
        self.assertEqual(r["nested"]["actions"], ["like"])                # Enregistrer imbriqué inatteignable
        self.assertEqual(r["split"]["actions"], ["like"])                 # Enregistrer scindé inatteignable
        self.assertIsNone(r["split"]["split"])

    def test_mutants_detected(self):
        mutants = {
            "split_off": (": splitRow(post);", ": [];", "split"),
            "split_kinds": (" || kindOf(bs[0]) === kindOf(bs[1])", "", "split_same_kind"),
            "split_count": ("bs.length !== 2 ||", "bs.length < 2 ||", "split_three"),
            "split_native": ("nativeAction(b) && groups", "groups", "split_div"),
            "split_link": ('b.tagName === "BUTTON" && (', '(b.tagName === "BUTTON" || b.tagName === "A") && (',
                           "split_link"),
            "split_form": ('(b.type === "button" || !b.form)', "true", "split_submit"),
            "split_grouped": (" && groups.some((g) => g.contains(b))", "", "ungrouped_pair"),
            "split_common": ("if (groups.some((g) => bs.every((b) => g.contains(b)))) { return []; }", "",
                             "common_direct"),
            "split_usable": ("own(post, ACTION_SEL).filter(usable)", "own(post, ACTION_SEL)", "split_hidden_third"),
            "split_owner": ("own(post, ACTION_SEL).filter(usable)",
                            "Array.from(post.querySelectorAll(ACTION_SEL)).filter(usable)", "split_quoted_in_group"),
            "innermost_any": ("all.filter((g) => bs.every((b) => g.contains(b)))", "all.filter((g) => bs.some((b) => g.contains(b)))", "nested"),
            # mutant « media_exclusion » de test_x_media : le repli scindé ne doit JAMAIS le masquer (groupe mixte)
            "media_exclusion": ("return rowOf(post);   //", "return own(post, '[role=\"group\"]').find((g) => "
                                "g.querySelector(ACTION_SEL) && !g.querySelector('video')) || null;   //", "media_flat"),
        }
        base = self.run_harness(XJS)
        for name, (old, new, variant) in mutants.items():
            with self.subTest(mutant=name):
                d = tempfile.mkdtemp(prefix="otvxhmut", dir="/tmp")
                self.addCleanup(shutil.rmtree, d, True)
                src = read(XJS)
                self.assertEqual(src.count(old), 1, name)
                path = os.path.join(d, "x.js")
                with open(path, "w", encoding="utf-8") as f:
                    f.write(src.replace(old, new))
                r = self.run_harness(path)
                self.assertNotEqual(r[variant], base[variant], (name, r[variant]))


@unittest.skipUnless(NODE and os.environ.get("OPENTV_TEST_PLAYWRIGHT") and full_chrome(),
                     "bout en bout : OPENTV_TEST_PLAYWRIGHT + OPENTV_TEST_CHROME_FULL (Chromium complet) + node")
class TestFeedEndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = tempfile.mkdtemp(prefix="otvxfeed", dir="/tmp")
        p = sh([INSTALL, "--root", cls.root, "--skip-preflight"])
        assert p.returncode == 0, p.stderr.decode()[-2000:]
        cls.ext = os.path.join(cls.root, EXT_DST.lstrip("/"))           # extension telle qu'installée
        cls.shots = os.environ.get("OPENTV_TEST_SHOTS") or tempfile.mkdtemp(prefix="otvxfeedshots", dir="/tmp")
        os.makedirs(cls.shots, exist_ok=True)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.root, True)

    def run_e2e(self, ext, mode, label, shots=True):
        cfg = {"chrome": full_chrome(), "ext": ext, "ext_id": xcontext.EXTENSION_ID, "mode": mode, "label": label,
               "shots": self.shots if shots else "", "video_dir": VIDEO_DIR}
        p = subprocess.run([NODE, E2E, os.environ["OPENTV_TEST_PLAYWRIGHT"], json.dumps(cfg)], capture_output=True,
                           timeout=240)   # un seul Chromium à la fois
        self.assertEqual(p.returncode, 0, p.stdout.decode()[-3000:] + p.stderr.decode()[-3000:])
        return json.loads(p.stdout.decode().strip().splitlines()[-1])

    def assert_red(self, px, what):
        self.assertTrue(px and px[0] >= 200 and px[1] <= 90 and px[2] <= 60, (what, px))

    def test_before_baseline_reproduces_field_photo(self):
        """Témoin : l'extension 0.7.13 sur la MÊME fixture reproduit la photo terrain (post ≈ 1/3 de l'écran, bouts de
        lignes, aucune action) et masque la vidéo enveloppée d'un [role=group] et toutes les commandes vidéo."""
        if not shutil.which("git") or subprocess.run(["git", "-C", REPO, "cat-file", "-e", BASELINE + "^{commit}"],
                                                     capture_output=True).returncode:
            self.skipTest("historique git %s absent" % BASELINE)
        d = tempfile.mkdtemp(prefix="otvxold", dir="/tmp")
        self.addCleanup(shutil.rmtree, d, True)
        arc = subprocess.run(["git", "-C", REPO, "archive", BASELINE, "scripts/pi4/x-tv-extension"],
                             capture_output=True, check=True).stdout
        subprocess.run(["tar", "-x", "-C", d], input=arc, check=True)
        r = self.run_e2e(os.path.join(d, "scripts", "pi4", "x-tv-extension"), "geom", "before")
        g = r["geom"]
        self.assertLessEqual(g["p1"][2], 640, g["p1"])                    # ≈ 1/3 de 1920
        self.assertLessEqual(g["lines"]["chars_per_line"], 40, g["lines"])
        self.assertFalse(g["videos"]["p3"]["visible"])                    # vidéo masquée avec son [role=group]
        self.assertEqual(g["videos"]["p3"]["wrap_display"], "none")
        for v in g["videos"].values():
            self.assertFalse(v["play_visible"], v)                       # commandes vidéo masquées
        self.assertFalse(g["actions"]["like"] or g["actions"]["bookmark"], g["actions"])

    def test_after_geometry_text_media_video(self):
        r = self.run_e2e(self.ext, "geom", "after")
        g = r["geom"]
        self.assertEqual(g["vw"], 1920)
        col = g["col"]
        self.assertEqual((col[0], col[2]), (240, 1440), col)              # marges sûres 240 px, centrée
        self.assertEqual(col[0], 1920 - col[0] - col[2])
        self.assertEqual((g["p1"][0], g["p1"][2]), (240, 1440), g["p1"])  # post = colonne entière
        self.assertEqual(r["geom_plain"], [240, 1440])                    # sans le plafond supposé : identique
        ln = g["lines"]
        self.assertEqual(ln["font"], "32px")
        self.assertGreaterEqual(ln["width"], 1250, ln)
        self.assertTrue(80 <= ln["chars_per_line"] <= 110, ln)           # lignes pleines, jamais des bouts
        ph = g["photo"]["box"]
        self.assertAlmostEqual(ph[2] / ph[3], 16 / 9, delta=0.02)         # photo sans déformation
        self.assertEqual(g["photo"]["bg"], ph)
        for vid, v in g["videos"].items():
            self.assertTrue(v["visible"], (vid, v))
            self.assertEqual((v["vw"], v["vh"]), (640, 360), (vid, v))
            self.assertGreaterEqual(v["ready"], 2, (vid, v))
            self.assertIsNone(v["err"], (vid, v))
            self.assertAlmostEqual(v["rect"][2] / v["rect"][3], 16 / 9, delta=0.02)
            self.assertLessEqual(v["rect"][3], 1080 - 96 - 80, (vid, v))  # tient dans l'écran
            for k in ("controls_visible", "play_visible", "mute_visible", "seek_visible"):
                self.assertTrue(v[k], (vid, k, v))                       # vraies commandes vidéo intactes
            self.assertEqual((v["paused"], v["t"], v["autoplay"]), (True, 0, False), (vid, v))   # rien lancé
            self.assertNotEqual(v["wrap_display"], "none")
            sh_ = r["video_shots"][vid]
            self.assertTrue(sh_["vis"]["hit_video"], (vid, sh_))          # rien ne la recouvre (aide comprise)
            self.assert_red(sh_["point"]["screen"], (vid, "capture"))     # première image à l'ÉCRAN
            self.assert_red(sh_["point"]["frame"], (vid, "image décodée"))
        a = g["actions"]
        # 0.7.15 : Partager (aucun marqueur propre) reste natif ; rangée citée jamais masquée en bloc
        self.assertEqual(a, {"like": True, "bookmark": True, "reply": False, "retweet": False, "share": True,
                             "views": False, "unlike_p2": True, "remove_p2": True, "quote_like": False,
                             "quote_reply": False, "quote_bookmark": False, "quote_bar": True})
        self.assertEqual(g["sidebar"], "none")
        self.assertGreater(g["lanes"], 0)
        self.assertIn("J'aime / Enregistrer", g["help"]["text"])

    def check_full(self, r):
        """Contrat télécommande ; renvoie la liste des écarts (vide = conforme) pour les mutants."""
        s = r["s"]
        bad = []

        def want(cond, what):
            if not cond:
                bad.append(what)
        want(s["initial"]["post"] is None and s["initial"]["acts"] == [], "initial")
        want(s["down1"]["post"] == "p1" and s["down1"]["act"] is None, "↓ post")
        for k, b in (("right1", "p1-like"), ("right2", "p1-bookmark"), ("right3", "p1-like")):
            want(s[k]["act"] == b and s[k]["act_is_active"] and s[k]["acting"], k)
            want(not s[k]["act_under_help"] and s[k]["act_in_view"], k + " visible hors aide")
        want(s["right1"]["label"] == '"J\'aime"' and s["right2"]["label"] == '"Enregistrer"', "libellés")
        want(s["right1"]["ring"] == "solid 6px rgb(255, 255, 255)" and s["right1"]["post_outline"] == "dashed",
             "focus distinct")
        want(s["synthetic"]["act"] == "p1-like" and s["focus_only_acts"] == 0, "focus seul / synthétiques : rien")
        want(s["ok1"]["acts"] == [{"post": "p1", "action": "like", "trusted": True}], "OK = UNE activation native")
        want(s["ok1"]["act_testid"] == "unlike" and s["ok1"]["label"] == '"Aimé · OK retire"', "état activé")
        want(len(s["ok_held"]["acts"]) == 2, "OK tenu : une activation par appui (%d)" % len(s["ok_held"]["acts"]))
        want(len(s["ok2"]["acts"]) == 3 and s["ok2"]["acts"][-1]["action"] == "like", "retrait")
        want(all(x["trusted"] for x in s["ok2"]["acts"]), "activations fiables seulement")
        want(s["left_exit"]["act"] is None and s["left_exit"]["active"] == "BODY" and s["left_exit"]["toast"] == "",
             "← sort sans partager")
        want(s["left_quick"]["toast"] == "", "← tenu / immédiat : aucun partage")
        want(s["left_share"]["toast"] == NOKEY, "← plus tard : partage")
        want(s["down_from_act"]["post"] == "p2" and s["down_from_act"]["act"] is None, "↓ depuis actions")
        want(s["p2_right"]["label"] == '"Aimé · OK retire"' and s["p2_right2"]["label"] == '"Enregistré · OK retire"',
             "état déjà activé lisible")
        want(s["p2_ok"]["act_testid"] == "bookmark" and s["p2_ok"]["act_is_active"] and s["p2_new_node"],
             "nœud remplacé : focus remis")
        want(s["p2_ok"]["acts"][-1] == {"post": "p2", "action": "removeBookmark", "trusted": True}, "retrait signet")
        # fenêtre de remplacement (focus retombé sur la page AVANT le refresh) : ← et OK immédiats sans effet
        want(s["race_left_kf"] == ["Enter:p2-removeBookmark", "ArrowLeft:BODY"], "fenêtre ← exercée")
        want(s["race_left_acts"] == 1 and s["race_left"]["toast"] == "" and s["race_left"]["url"] == "/home" and
             s["race_left_after"]["toast"] == "" and s["race_left_after"]["act"] is None,
             "remplacement + ← immédiat : aucun partage")
        want(s["race_ok_kf"] == ["Enter:p2-unlike", "Enter:BODY"], "fenêtre OK exercée")
        want(s["race_ok_acts"] == 1 and s["race_ok"]["url"] == "/home" and s["race_ok_after"]["url"] == "/home" and
             len(s["race_ok_after"]["acts"]) == len(s["race_ok"]["acts"]),
             "remplacement + OK immédiat : ni ouverture ni activation")
        want(s["cancel_left"]["toast"] == "" and s["cancel_left"]["act"] is None and s["p7_act"] == "p7-like",
             "refresh annulé + ← : aucun partage")
        want(s["cancel_up"]["post"] == "p6", "navigation normale après annulation")
        p3, p3r = s["p3"], s["p3_right"]
        want(p3["post"] == "p3" and p3["post_rect"][1] == 96 and p3["post_rect"][3] > 1080, "post long : début visible")
        want(p3r["act"] == "p3-like" and p3r["act_in_view"] and not p3r["act_under_help"], "post long : bouton amené")
        want(s["p3_up"]["act"] is None and s["p3_up"]["post"] == "p3", "↑ : quitte actions, lit le post long")
        want(s["p4_seq"] == ["p4-like", "p4-bookmark", "p4-like", "p4-bookmark"], "post cité jamais visé")
        # p5 (J'aime seul + UNE vidéo propre) : → J'aime, puis « Son » de sa vidéo (aucun bouton au focus)
        want(s["p5_seq"] == ["p5-like", None], "bouton absent")
        want(s["p6"]["post"] == "p6" and s["p6_right"]["act"] is None and s["p6_right"]["toast"] == NOACT, "aucune action")
        want(s["reuse_site_keys"] == 0 and s["reuse_acts_delta"] == 0 and s["reuse_ok"]["toast"] == STALE and s["reuse_ok"]["act"] is None,
             "DOM réutilisé : OK bloqué")
        want(s["open"]["url"] == "/zoe/status/99" and s["back"]["url"] == "/home", "ouvrir / retour")
        want(all(v["paused"] and v["t"] == 0 for v in s["videos_after"]), "vidéos jamais lancées")
        want(r["dialog"] == {"active": "notnow", "act": False, "post": False, "feed_help": False,
                             "dlg_display": "block", "acts": 0}, "fenêtre modale")
        want(r["login"] == {"tv": False, "lanes": 0, "act": False, "help": False, "sidebar": "block"}, "connexion")
        return bad

    def test_remote_like_bookmark_native_activation(self):
        r = self.run_e2e(self.ext, "full", "after")
        self.assertEqual(self.check_full(r), [], json.dumps(r["s"], ensure_ascii=False)[:4000])

    def check_kinds(self, r):
        """Genre de l'action et rangée imbriquée ; renvoie la liste des écarts (vide = conforme)."""
        k = r["k"]
        bad = []

        def want(cond, what):
            if not cond:
                bad.append(what)
        for p in ("k1", "k2", "k3", "k4", "k5"):
            want(k[p + "_sel"]["act"] == p + "-like" and k[p + "_sel"]["act_is_active"], "sélection " + p)
        want(k["k1_refresh"]["act"] is None and k["k1_acts"] == [] and k["k1_ok1"]["toast"] == STALE,
             "J'aime retiré (refresh) : OK n'active pas Enregistrer")
        want(k["k2_acts"] == [] and k["k2_ok1"]["act"] is None and k["k2_ok1"]["toast"] == STALE,
             "J'aime retiré (OK) : rien")
        want(k["k3_acts"] == [] and k["k3_ok1"]["act"] is None and k["k3_ok1"]["toast"] == STALE,
             "mutation sur place (avant) : bloqué")
        want(k["k4_ok1_acts"] == [] and k["k4_acts"] == [], "mutation sur place (clic) : veto")
        want(k["k4_refresh"]["act"] is None and not k["k4_refresh"]["acting"] and k["k4_refresh"]["toast"] == STALE,
             "mutation sur place : refresh quitte")
        want(all(k[x]["url"] == "/kinds" for x in ("k1_ok1", "k1_ok2", "k2_ok2", "k3_ok2", "k4_ok2")),
             "OK périmé : aucun post ouvert")
        want(k["k5_acts"] == [{"post": "k5", "action": "like", "trusted": True},
                              {"post": "k5", "action": "unlike", "trusted": True}] and
             k["k5_ok1"]["act_testid"] == "unlike" and k["k5_ok1"]["act_is_active"], "bascule du même genre")
        want(k["k6_seq"] == ["k6-like", "k6-bookmark", "k6-like", "k6-bookmark"] and
             k["k6_acts"] == [{"post": "k6", "action": "bookmark", "trusted": True}],
             "groupe imbriqué : Enregistrer atteignable")
        want(k["k7_seq"] == ["k7-like", "k7-bookmark", "k7-like"] and
             k["k7_ok1"]["act_testid"] == "unlike" and k["k7_ok1"]["act_is_active"] and
             k["k7_acts"] == [{"post": "k7", "action": "like", "trusted": True},
                              {"post": "k7", "action": "unlike", "trusted": True}], "groupes disjoints : atteignables")
        want(k["k8_seq"] == ["k8-like", "k8-bookmark", "k8-like"] and k["k8_acts"] == [],
             "scindé : jamais le post cité")
        # k13 : mutation sur place SANS aucun OK (ni keydown ni veto de clic) : le refresh différé seul invalide
        want(k["k13_sel"]["act"] == "k13-like" and k["k13_sel"]["act_is_active"] and k["k13_sel"]["act_testid"] == "like",
             "sélection k13")
        r13 = k["k13_refresh"]
        want(k["k13_refresh_keys"] == [] and r13["acts"] == k["k13_sel"]["acts"] and r13["act"] is None and
             not r13["acting"] and r13["active"] != "k13-like" and r13["toast"] == STALE,
             "mutation sur place sans OK : refresh invalide avant OK")
        want(k["k13_ok1_acts"] == [] and k["k13_ok1"]["url"] == "/kinds" and k["k13_ok1"]["act"] is None and
             k["k13_ok1"]["toast"] == STALE, "mutation sur place sans OK : OK suivant consommé")
        want(k["k13_resel"]["act"] == "k13-like" and k["k13_resel"]["act_testid"] == "bookmark" and
             k["k13_resel"]["act_is_active"] and k["k13_resel"]["toast"] == "" and
             k["k13_acts"] == [{"post": "k13", "action": "bookmark", "trusted": True}] and
             k["k13_ok2"]["url"] == "/kinds", "resélection explicite : Enregistrer choisi puis activé")
        for p, what in (("k9", "scindé ambigu : rien"), ("k12", "scindé ambigu : rien"),
                        ("k10", "scindé non natif : rien"), ("k11", "scindé non natif : rien")):
            want(k[p]["act"] is None and k[p]["active"] == "BODY" and k[p]["toast"] == NOACT and
                 k[p + "_acts"] == [], what)
        return bad

    def test_kinds_action_genre_and_nested_row(self):
        r = self.run_e2e(self.ext, "kinds", "kinds", shots=False)
        self.assertEqual(self.check_kinds(r), [], json.dumps(r["k"], ensure_ascii=False)[:4000])

    def test_kinds_baseline_reproduces_flaws(self):
        """Témoin : x.js de d9500d1 sur la MÊME fixture active Enregistrer à la place du J'aime retiré/muté et ne
        peut pas atteindre l'Enregistrer voisin d'un J'aime imbriqué."""
        if not shutil.which("git") or subprocess.run(["git", "-C", REPO, "cat-file", "-e", KINDS_BASELINE + "^{commit}"],
                                                     capture_output=True).returncode:
            self.skipTest("historique git %s absent" % KINDS_BASELINE)
        d = tempfile.mkdtemp(prefix="otvxkinds", dir="/tmp")
        self.addCleanup(shutil.rmtree, d, True)
        ext = os.path.join(d, "ext")
        shutil.copytree(self.ext, ext)
        old = subprocess.run(["git", "-C", REPO, "show", KINDS_BASELINE + ":scripts/pi4/x-tv-extension/x.js"],
                             capture_output=True, check=True).stdout
        with open(os.path.join(ext, "x.js"), "wb") as f:
            f.write(old)
        r = self.run_e2e(ext, "kinds", "kinds-base", shots=False)
        k = r["k"]
        self.assertEqual(k["k1_refresh"]["act"], "k1-bookmark")                     # rang 0 -> Enregistrer
        self.assertEqual(k["k1_acts"][0], {"post": "k1", "action": "bookmark", "trusted": True})
        self.assertEqual(k["k2_acts"], [{"post": "k2", "action": "bookmark", "trusted": True}])
        self.assertEqual(k["k3_acts"][0], {"post": "k3", "action": "bookmark", "trusted": True})
        self.assertEqual(k["k4_ok1_acts"], [{"post": "k4", "action": "bookmark", "trusted": True}])
        self.assertEqual(k["k6_seq"], ["k6-like"] * 4)                             # Enregistrer inatteignable
        bad = self.check_kinds(r)
        for what in ("J'aime retiré (refresh) : OK n'active pas Enregistrer", "J'aime retiré (OK) : rien",
                     "mutation sur place (avant) : bloqué", "mutation sur place (clic) : veto",
                     "groupe imbriqué : Enregistrer atteignable", "groupes disjoints : atteignables",
                     "scindé ambigu : rien"):
            self.assertIn(what, bad)
        self.assertEqual(k["k7_seq"], ["k7-like"] * 3)                             # Enregistrer scindé inatteignable

    def test_kinds_mutants_detected(self):
        """Chaque garde de genre / rangée / OK périmé est porteuse."""
        mutants = {
            "rank_restore": ("const same = actions(focused).filter((b) => kindOf(b) === actKind);",
                             "const same = actions(focused).slice(0, 1);",
                             "J'aime retiré (refresh) : OK n'active pas Enregistrer"),
            "valid_kind": ("actKind >= 0 && kindOf(actEl) === actKind && ", "", "mutation sur place (clic) : veto"),
            "refresh_kind": (" || kindOf(actEl) !== actKind)) {", ")) {",
                             "mutation sur place sans OK : refresh invalide avant OK"),   # k4 : déjà quitté par le veto
            "stale_open": ("if (staleOk) { toast(MSG_STALE); return true; }", "", "OK périmé : aucun post ouvert"),
            "innermost_any": ("all.filter((g) => bs.every((b) => g.contains(b)))", "all.filter((g) => bs.some((b) => g.contains(b)))",
                              "groupe imbriqué : Enregistrer atteignable"),
            "split_off": (": splitRow(post);", ": [];", "groupes disjoints : atteignables"),
            "split_kinds": (" || kindOf(bs[0]) === kindOf(bs[1])", "", "scindé ambigu : rien"),
            "split_native": ("nativeAction(b) && groups", "groups", "scindé non natif : rien"),
        }
        for name, (old, new, expect) in mutants.items():
            with self.subTest(mutant=name):
                d = tempfile.mkdtemp(prefix="otvxmut", dir="/tmp")
                self.addCleanup(shutil.rmtree, d, True)
                ext = os.path.join(d, "ext")
                shutil.copytree(self.ext, ext)
                src = read(os.path.join(ext, "x.js"))
                self.assertEqual(src.count(old), 1, name)
                with open(os.path.join(ext, "x.js"), "w", encoding="utf-8") as f:
                    f.write(src.replace(old, new))
                bad = self.check_kinds(self.run_e2e(ext, "kinds", "mut-" + name, shots=False))
                self.assertIn(expect, bad, (name, bad))

    def test_mutants_detected(self):
        """Chaque garde est porteuse : la retirer fait échouer le contrat de bout en bout."""
        mutants = {
            "repeat": ("if (e.repeat || !actionValid(ae) || dialogOpen()) {", "if (!actionValid(ae) || dialogOpen()) {",
                       "OK tenu : une activation par appui"),
            "reuse": ("if (e.repeat || !actionValid(ae) || dialogOpen()) {", "if (e.repeat || dialogOpen()) {", "DOM réutilisé : OK bloqué"),
            "left_guard": ("performance.now() >= leftGuardUntil", "true", "← tenu / immédiat : aucun partage"),
            "race": ("if (actEl && ae !== actEl && !actionButton(ae)) {", "if (false) {",
                     "remplacement + ← immédiat : aucun partage"),
            "cancel_guard": ("if (!(keep && restoreAct())) { quitActions(); }",
                             "if (!(keep && restoreAct())) { exitActions(); }", "refresh annulé + ← : aucun partage"),
        }
        for name, (old, new, expect) in mutants.items():
            with self.subTest(mutant=name):
                d = tempfile.mkdtemp(prefix="otvxmut", dir="/tmp")
                self.addCleanup(shutil.rmtree, d, True)
                ext = os.path.join(d, "ext")
                shutil.copytree(self.ext, ext)
                src = read(os.path.join(ext, "x.js"))
                self.assertEqual(src.count(old), 1, name)
                with open(os.path.join(ext, "x.js"), "w", encoding="utf-8") as f:
                    f.write(src.replace(old, new))
                bad = self.check_full(self.run_e2e(ext, "full", "mut-" + name, shots=False))
                self.assertTrue(any(b.startswith(expect) for b in bad), (name, bad))


if __name__ == "__main__":
    unittest.main()
