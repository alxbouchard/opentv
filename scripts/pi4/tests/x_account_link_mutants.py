"""Mutants du raccord compte X de la tuile X : chaque garde doit faire échouer tests.test_x_account_link.

    python3 scripts/pi4/tests/x_account_link_mutants.py            # gardes du service (sans navigateur)
    python3 scripts/pi4/tests/x_account_link_mutants.py --browser  # + mutants de la page (Chromium, sous le verrou)
    python3 scripts/pi4/tests/x_account_link_mutants.py --tailnet  # + chaîne réseau tailscale_ipv4 (IPv4 FICTIVES
                                                                   #   attribuées à lo : conteneur Linux seulement)

Chaque mutant est appliqué à une COPIE jetable du dépôt (sans .git), jamais au dépôt. Une copie NON mutée passe
d'abord (témoin) : sinon les résultats ne sont pas interprétables.
"""
import os
import shutil
import subprocess
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
PI4 = "scripts/pi4/"
ACC = "apps/x-tv/account/x_account/"
SERVICE = [
    (PI4 + "opentv_pi/xaccount.py", "vue : liste fermée de clés",
     "    acc = {k: acc[k] for k in ACCOUNT_KEYS if isinstance(acc, dict) and k in acc}\n", "    acc = dict(acc)\n"),
    (PI4 + "opentv_pi/xaccount.py", "vue : URL d'autorisation officielle seulement",
     "not url.startswith(AUTHORIZE_PREFIX) or ", ""),
    (PI4 + "opentv_pi/xaccount.py", "POST compte : corps exactement {}", '    if raw != b"{}":', "    if False:"),
    (PI4 + "opentv_pi/xaccount.py", "une opération de compte à la fois", "bridge.account_op.acquire(blocking=False)",
     "bridge.account_op.acquire(blocking=True)"),
    (PI4 + "opentv_pi/xaccount.py", "POST compte : portes Origin/clé", "    err = _api_gates(handler, app, True)\n"
     "    if err:\n        return err\n    raw = handler.read_body(ACCOUNT_BODY_MAX)",
     "    raw = handler.read_body(ACCOUNT_BODY_MAX)"),
    (PI4 + "opentv_pi/xaccountlink.py", "transport injecté (sinon réseau réel)",
     'real = transport if transport is not None else m["UrllibTransport"]()', 'real = m["UrllibTransport"]()'),
    (PI4 + "opentv_pi/xaccountlink.py", "drapeaux exigés au démarrage", "if require_flags and not (", "if False and not ("),
    (PI4 + "opentv_pi/xaccountlink.py", "refus du fil : code conservé",
     "            raise xaccount.Refused(e.code) from None", "            raise xaccount.AuthRequired() from None"),
    (ACC + "callback.py", "tailscale : source exacte du téléphone",
     "            return peer_allowed(client_address[0], self.peer)", "            return True"),
    (ACC + "callback.py", "tailscale : pas de repli sur les sources privées",
     "        if self.peer is not None:\n            return peer_allowed", "        if False:\n            return peer_allowed"),
    (ACC + "callback.py", "tailscale : couple d'adresses distinctes", "    if local == remote:", "    if False:"),
    (ACC + "callback.py", "tailscale : IPv4 du tailnet seulement", "    if (ip not in TAILNET_V4 or ", "    if (False or "),
    (ACC + "callback.py", "tailscale : couple transmis au serveur", "self.settings, self.rate, self.peer)",
     "self.settings, self.rate)"),
    (ACC + "assembly.py", "tailscale : configuration partielle refusée",
     'cfg.get("callback_mode") != TAILSCALE_IPV4 or "callback_peer_ipv4" not in cfg', "False"),
    (ACC + "assembly.py", "tailscale : écoute hybride refusée au chargement",
     '        tailscale_pair(cfg.get("callback_bind"), cfg["callback_peer_ipv4"])\n', ""),
    (PI4 + "opentv_pi/xaccountlink.py", "tailscale : la fabrique transmet la source",
     'peer_ipv4=c["callback_peer_ipv4"])', "peer_ipv4=None)"),
    (ACC + "tv.py", "402 = crédits", "    if status == 402 or problem in _CREDIT_PROBLEMS:", "    if False:"),
    (ACC + "tv.py", "budget fermé : aucun refresh avant", "        why = self._budget_refusal()\n        if why:\n"
     "            raise FeedRefused(why)", "        why = None"),
]
BROWSER = [
    (PI4 + "ui/x-account/account.mjs", "confirmation : Annuler au focus",
     "    buttons: [{ id: 'back', label: 'Annuler' }, { id: 'confirm', label: 'Déconnecter', danger: true }],\n",
     "    buttons: [{ id: 'back', label: 'Annuler' }, { id: 'confirm', label: 'Déconnecter', danger: true }],\n"
     "    focus: 1,\n"),
    (PI4 + "ui/x-account/account.mjs", "Annuler appelle vraiment le service",
     "      await post(ACCOUNT + '/cancel');\n    } else if (id === 'confirm')", "    } else if (id === 'confirm')"),
    (PI4 + "ui/x-account/account.mjs", "budget à zéro : fil jamais demandé",
     "  if (!v.api || v.api.enabled !== true) { showConnectedBlocked(v, 'api_disabled'); return; }\n", ""),
    (PI4 + "ui/x-account/account.mjs", "QR = l'URL du service, intacte", "  const qr = drawQR(url, 600);",
     "  const qr = drawQR(url + '&x=1', 600);"),
]


def copy(d):
    dst = os.path.join(d, "repo")
    shutil.copytree(REPO, dst, ignore=shutil.ignore_patterns(".git", "__pycache__", "node_modules"))
    return dst


FAST = ["tests.test_x_account_link." + c for c in ("TestFactory", "TestAccountFlow", "TestRoutesGates", "TestCli",
                                                  "TestTailscaleFactory")]
# Callback (prédicats, chargeur, filtre avant la poignée TLS) : banc du compte, lancé depuis apps/x-tv/account.
ACCOUNT_FAST = ["tests.test_callback_tailscale." + c for c in ("Predicates", "Loader", "BeforeHandshake",
                                                                "AbsentAddress")]
# Chaîne réseau du mode tailscale_ipv4 (`--tailnet`) : conteneur Linux avec les IPv4 fictives attribuées à lo.
TAILNET = ["tests.test_x_account_link.TestTailscaleFactoryNetwork"]
ACCOUNT_TAILNET = ["tests.test_callback_tailscale.TailnetEndToEnd"]


def _unittest(cwd, targets):
    try:
        r = subprocess.run([sys.executable, "-m", "unittest", *targets], cwd=cwd, capture_output=True, text=True,
                           timeout=600)
    except subprocess.TimeoutExpired:
        return False, "délai"
    tail = (r.stderr or "").strip().splitlines()
    return r.returncode == 0 and "skipped" not in (tail[-1] if tail else ""), tail[-1] if tail else ""


def run(dst, browser):
    if browser:
        return _unittest(os.path.join(dst, "scripts", "pi4"), ["tests.test_x_account_link.TestXAccountLinkBrowser"])
    tailnet = "--tailnet" in sys.argv
    for cwd, targets in ((os.path.join(dst, "scripts", "pi4"), FAST + (TAILNET if tailnet else [])),
                         (os.path.join(dst, "apps", "x-tv", "account"), ACCOUNT_FAST + (ACCOUNT_TAILNET if tailnet
                                                                                         else []))):
        ok, last = _unittest(cwd, targets)
        if not ok:
            return ok, last
    return True, last


def main():
    browser = "--browser" in sys.argv
    plan = SERVICE + (BROWSER if browser else [])
    with tempfile.TemporaryDirectory(prefix="otvxlm") as d:
        dst = copy(d)
        for b in ((False, True) if browser else (False,)):
            ok, last = run(dst, b)
            if not ok:   # un test sauté (navigateur absent) compte aussi comme échec du témoin
                print("témoin non muté en ÉCHEC (%s) : résultats non interprétables" % last)
                return 2
    print("témoin non muté : OK", flush=True)
    bad = 0
    for i, (path, label, old, new) in enumerate(plan, 1):
        with tempfile.TemporaryDirectory(prefix="otvxlm") as d:
            dst = copy(d)
            f = os.path.join(dst, path)
            with open(f, encoding="utf-8") as h:
                txt = h.read()
            if txt.count(old) != 1:
                print("M%02d %s : motif introuvable/ambigu (%d)" % (i, label, txt.count(old)))
                bad += 1
                continue
            with open(f, "w", encoding="utf-8") as h:
                h.write(txt.replace(old, new))
            ok, last = run(dst, path.endswith(".mjs"))
            print("M%02d %s : %s" % (i, label, "SURVIVANT" if ok else "tué (%s)" % last), flush=True)
            bad += 1 if ok else 0
    print("mutants survivants/invalides :", bad)
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
