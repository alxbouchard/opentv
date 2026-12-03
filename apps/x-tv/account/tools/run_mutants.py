"""Mutants des gardes du compte X : chacun doit faire ÉCHOUER tests/test_account.py (copie isolée, boucle locale).

Lancer depuis la racine du dépôt : python3 -I apps/x-tv/account/tools/run_mutants.py
"""
import pathlib
import shutil
import subprocess
import sys
import tempfile

APP = pathlib.Path(__file__).resolve().parents[2]   # apps/x-tv
MUTANTS = [
    ("x_account/oauth.py", "S256 annoncé", '("code_challenge_method", "S256")', '("code_challenge_method", "plain")'),
    ("x_account/oauth.py", "défi = SHA-256", "    return b64url(hashlib.sha256(verifier.encode(\"ascii\")).digest())",
     "    return verifier"),
    ("x_account/oauth.py", "comparaison du state", " or not hmac.compare_digest(st, p.state):", ":"),
    ("x_account/oauth.py", "usage unique", "            self._pending = None                      # usage unique",
     "            pass"),
    ("x_account/oauth.py", "expiration au callback", "            if self._mono() >= p.deadline:\n                outcome = EXPIRED",
     "            if False:\n                outcome = EXPIRED"),
    ("x_account/oauth.py", "scopes accordés vérifiés", "        if not SCOPES_FEED <= tokens.scopes:\n            self._revoke_all",
     "        if False:\n            self._revoke_all"),
    ("x_account/oauth.py", "invalid_grant => reconnexion", "            if resp.status in (400, 401):", "            if False:"),
    ("x_account/oauth.py", "refresh borné", "self._last_refresh_attempt is not None and mono - self._last_refresh_attempt",
     "False and mono - self._last_refresh_attempt"),
    ("x_account/oauth.py", "fermeture après callback", "                self._reason = outcome\n        self._maybe_close()\n        return outcome",
     "                self._reason = outcome\n        return outcome"),
    ("x_account/oauth.py", "suppression locale avant révocation", "                self.store.clear()                   # local d'abord",
     "                pass"),
    ("x_account/oauth.py", "client confidentiel => Basic", "        if s.confidential:", "        if False:"),
    ("x_account/oauth.py", "expiration du jeton en mémoire", "        if t is None or self._wall() >= t.expires_at - 5:",
     "        if t is None:"),
    ("x_account/callback.py", "chemin exact", "        if path != srv.path_exact:", "        if not path.startswith(srv.path_exact):"),
    ("x_account/callback.py", "Host exact", "        if len(hosts) != 1 or hosts[0] != srv.host_exact:", "        if len(hosts) != 1:"),
    ("x_account/callback.py", "clés uniques", "            if k in params or k not in ALLOWED_KEYS", "            if k not in ALLOWED_KEYS"),
    ("x_account/callback.py", "clés connues", "            if k in params or k not in ALLOWED_KEYS", "            if k in params"),
    ("x_account/callback.py", "TLS obligatoire", "        return self.ctx.wrap_socket(sock, server_side=True, do_handshake_on_connect=False), addr",
     "        return sock, addr"),
    ("x_account/callback.py", "GET seulement", "    do_POST = do_PUT", "    do_POST = lambda self: self.do_GET()\n    _x = do_PUT"),
    ("x_account/budget.py", "liste positive API", "        if not endpoint_allowed(req, API_ENDPOINTS):", "        if False:"),
    ("x_account/budget.py", "plafond quotidien", "            if used is None or used >= limit:", "            if used is None:"),
    ("x_account/budget.py", "autorisation explicite", "j.get(\"api_enabled\") is not True", "j.get(\"api_enabled\") is None"),
    ("x_account/budget.py", "pas de Bearer vers OAuth", "(auth is not None and not auth.startswith(\"Basic \"))", "False"),
    ("x_account/securefile.py", "hors dépôt", "    if root is not None:\n        raise InsecurePath(\"emplacement",
     "    if False:\n        raise InsecurePath(\"emplacement"),
    ("x_account/securefile.py", "fichier 0600", "        if st.st_mode & 0o077:\n            raise InsecurePath(\"fichier : accès",
     "        if False:\n            raise InsecurePath(\"fichier : accès"),
    ("x_account/securefile.py", "répertoire 0700", "    if st.st_mode & 0o077:\n        raise InsecurePath(\"répertoire",
     "    if False:\n        raise InsecurePath(\"répertoire"),
    ("x_account/securefile.py", "écriture 0600", "            os.fchmod(fd, 0o600)", "            os.fchmod(fd, 0o644)"),
    ("x_account/config.py", "redirect https", "    if u.scheme != \"https\":", "    if u.scheme not in (\"https\", \"http\"):"),
    ("x_account/config.py", "scopes bornés", "        if not self.scopes <= allowed:", "        if False:"),
    ("host.py", "API non autorisée => 403 sans requête", "        if not b[\"enabled\"]:\n            raise _Reject(403",
     "        if False:\n            raise _Reject(403"),
    ("host.py", "budget avant action", "            if not self.server.host_ctx.action_ready():", "            if False:"),
    ("host.py", "corps {} exact", "        if body != {}:", "        if False:"),
]


def run(dst) -> bool:
    try:
        r = subprocess.run([sys.executable, "-I", "-m", "unittest", "discover", "-s", "tests", "-t", "."],
                           cwd=dst / "account", capture_output=True, text=True, timeout=120)
        return r.returncode == 0
    except subprocess.TimeoutExpired:
        return False


def copy(d) -> pathlib.Path:
    dst = pathlib.Path(d) / "x-tv"
    shutil.copytree(APP, dst, ignore=shutil.ignore_patterns("__pycache__", "media-tests", "audio", "node_modules"))
    return dst


def main() -> int:
    with tempfile.TemporaryDirectory() as d:          # témoin : la copie non mutée doit passer
        if not run(copy(d)):
            print("témoin non muté en ÉCHEC : résultats des mutants non interprétables")
            return 2
    print("témoin non muté : OK", flush=True)
    bad = 0
    for i, (fname, label, old, new) in enumerate(MUTANTS, 1):
        with tempfile.TemporaryDirectory() as d:
            dst = copy(d)
            f = dst / "account" / fname
            txt = f.read_text()
            if txt.count(old) != 1:
                print(f"M{i:02d} {label}: motif introuvable/ambigu ({txt.count(old)})")
                bad += 1
                continue
            f.write_text(txt.replace(old, new))
            killed = not run(dst)
            print(f"M{i:02d} {label}: {'tué' if killed else 'SURVIVANT'}", flush=True)
            bad += 0 if killed else 1
    print("mutants survivants/invalides:", bad)
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
