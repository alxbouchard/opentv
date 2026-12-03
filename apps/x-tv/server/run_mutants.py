"""Mutants des gardes du serveur de dev : chacun doit faire ÉCHOUER test_devserver (copie isolée, aucun réseau).

Lancer depuis la racine du dépôt : python3 -I apps/x-tv/server/run_mutants.py
"""
import pathlib
import shutil
import subprocess
import sys
import tempfile

APP = pathlib.Path(__file__).resolve().parents[1]  # apps/x-tv
MUTANTS = [
    ("Origin obligatoire", "        if write and origin is None:", "        if False:"),
    ("Origin exacte", "        if origin is not None and origin != \"http://\" + host:", "        if False:"),
    ("Host autorisé", "        if len(hosts) != 1 or hosts[0] not in self.server.allowed_hosts:",
     "        if len(hosts) != 1:"),
    ("Sec-Fetch-Site", "        if site is not None and site != \"same-origin\":", "        if False:"),
    ("Sec-Fetch-Dest", "        if dest is not None and dest != \"empty\":", "        if False:"),
    ("Content-Type JSON", "        if ctype not in (\"application/json\", \"application/json;charset=utf-8\"):",
     "        if False:"),
    ("limite de corps", "MAX_BODY_BYTES = 1024\n", "MAX_BODY_BYTES = 1 << 20\n"),
    ("Transfer-Encoding", "        if self.headers.get(\"Transfer-Encoding\") is not None:", "        if False:"),
    ("clés dupliquées", "    return json.loads(text, object_pairs_hook=_no_dupes, parse_constant=_no_constants)",
     "    return json.loads(text, parse_constant=_no_constants)"),
    ("NaN/Infinity", "    return json.loads(text, object_pairs_hook=_no_dupes, parse_constant=_no_constants)",
     "    return json.loads(text, object_pairs_hook=_no_dupes)"),
    ("capacité avant gateway", "        if not isinstance(body, dict) or not acct.actionable(body.get(\"kind\")):",
     "        if not isinstance(body, dict):"),
    ("capacité annoncée au fil", "        return served and self.capabilities()[kind]",
     "        return self.capabilities()[kind]"),
    ("capacité encore présente", "        return served and self.capabilities()[kind]", "        return served"),
    ("capacités servies remises à zéro", "        with self._lock:\n            self._served = {k: False for k in KINDS}\n"
     "        result = self.gateway.feed()", "        result = self.gateway.feed()"),
    ("401 sans compte (gateway)", "    if isinstance(exc, PermissionError):\n        return 401, \"no_account\"",
     "    if isinstance(exc, PermissionError):\n        return 502, \"feed_unavailable\""),
    ("401 jeton absent/révoqué", "        if exc.code == \"no_credential\" or exc.http_status == 401:",
     "        if False:"),
    ("boucle locale seulement", "    if not ip.is_loopback:\n        raise", "    if False:\n        raise"),
    ("pas de lien symbolique", "        flags = os.O_RDONLY | getattr(os, \"O_NOFOLLOW\", 0) | getattr(os, \"O_CLOEXEC\", 0)",
     "        flags = os.O_RDONLY"),
    ("fichier régulier", "            if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_ASSET_BYTES:",
     "            if st.st_size > MAX_ASSET_BYTES:"),
    ("liste positive", "        if route not in ASSETS:\n            raise _Reject(404, \"not_found\")\n"
     "        return self._asset(*ASSETS[route])",
     "        return self._asset(route.lstrip(\"/\") or \"index.html\", \"text/plain\")"),
    ("garde de facturation du fil", "            if (self.feed_min_interval_s > 0 and self._last_feed is not None",
     "            if (False and self._last_feed is not None"),
    ("limite d'actions", "        if not self.server.action_rate.take():", "        if False:"),
    ("plafond de concurrence", "        if not self.server.slots.acquire(blocking=False):",
     "        if not self.server.slots.acquire(blocking=False) and False:"),
    ("requête refusée sur l'API", "        if \"?\" in self.path:\n            raise _Reject(400, \"query_refused\")",
     "        if False:\n            raise _Reject(400, \"query_refused\")"),
    ("journal muet", "    def log_message(self, format, *args):  # noqa: A002 - API stdlib ; on n'écrit jamais l'entrée brute\n"
     "        return", "    def log_message(self, format, *args):  # noqa: A002 - API stdlib ; on n'écrit jamais l'entrée brute\n"
     "        return super().log_message(format, *args)"),
    ("journal par route", "        if route not in ASSETS and route not in (FEED_PATH, ACTION_PATH):\n            route = \"<autre>\"",
     "        route = path or \"\""),
    ("limite d'en-têtes", "        if len(self.headers) > MAX_HEADERS:", "        if False:"),
]


def main() -> int:
    bad = 0
    for i, (name, old, new) in enumerate(MUTANTS, 1):
        with tempfile.TemporaryDirectory() as d:
            dst = pathlib.Path(d) / "x-tv"
            dst.mkdir()
            for part in ("gateway.py", "server", "provider", "web"):
                src = APP / part
                if src.is_dir():
                    shutil.copytree(src, dst / part, symlinks=True,
                                    ignore=shutil.ignore_patterns("__pycache__", "node_modules"))
                else:
                    shutil.copy2(src, dst / part)
            f = dst / "server" / "devserver.py"
            txt = f.read_text()
            if txt.count(old) != 1:
                print(f"M{i} {name}: motif introuvable/ambigu ({txt.count(old)})")
                bad += 1
                continue
            f.write_text(txt.replace(old, new))
            try:
                r = subprocess.run([sys.executable, "-I", "-m", "unittest", "discover", "-s", ".", "-t", "."],
                                   cwd=dst / "server", capture_output=True, text=True, timeout=120)
                killed = r.returncode != 0
            except subprocess.TimeoutExpired:
                killed = True
            print(f"M{i:02d} {name}: {'tué' if killed else 'SURVIVANT'}", flush=True)
            bad += 0 if killed else 1
    print("mutants survivants/invalides:", bad, "/", len(MUTANTS))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
