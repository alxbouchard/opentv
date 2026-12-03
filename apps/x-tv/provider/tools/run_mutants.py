"""Mutants des gardes de l'adaptateur : chaque mutant doit faire ÉCHOUER la suite (copie isolée, aucun réseau)."""
import pathlib
import shutil
import subprocess
import sys
import tempfile

SRC = pathlib.Path(sys.argv[1])
MUTANTS = [
    ("provider.py", "        if post_id not in self._known_posts:\n            return", "        if False:\n            return"),
    ("provider.py", "        if seen is desired:\n            return self._result(STATUS_CONFIRMED",
     "        if True:\n            return self._result(STATUS_CONFIRMED"),
    ("provider.py", "        if window is None:\n            return self._result(STATUS_ACCEPTED, \"not_independently_verified\", sent=True, value=desired)",
     "        if window is None:\n            return self._result(STATUS_CONFIRMED, \"not_independently_verified\", sent=True, value=desired)"),
    ("provider.py", "        except TransportError:\n            return self._result(STATUS_UNKNOWN, \"transport_error_after_send_attempt\", sent=True)",
     "        except TransportError:\n            resp = self._send(cred, \"POST\", base, body={\"tweet_id\": post_id}) if desired else self._send(cred, \"DELETE\", f\"{base}/{post_id}\")"),
    ("provider.py", "scoped(SCOPES[(\"write\", KIND_LIKE)], cfg.like_write_entitled and cfg.enable_like_write,",
     "scoped(SCOPES[(\"write\", KIND_LIKE)], cfg.enable_like_write,"),
    ("provider.py", "        return False if self.complete else None", "        return False"),
    ("provider.py", "        if self._identity and self._identity[0] == fp:", "        if self._identity:"),
    ("provider.py", "        if u.scheme != \"https\" or u.hostname not in _VIDEO_HOSTS", "        if u.hostname not in _VIDEO_HOSTS"),
    ("provider.py", "            raise ProviderError(\"feed_http_error\", resp.status, _problem_type(resp))", "            return []"),
    ("provider.py", "        if claimed is not desired:\n            return", "        if False:\n            return"),
    ("provider.py", "        if 400 <= resp.status < 500:", "        if 400 <= resp.status < 600:"),
    ("provider.py", "        if not self._busy.acquire(blocking=False):", "        if not self._busy.acquire(blocking=True):"),
    ("provider.py", "            if not nxt:\n                return _StateWindow(ids, True)", "            if True:\n                return _StateWindow(ids, True)"),
    ("transport.py", "urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())",
     "urllib.request.build_opener(_NoRedirect())"),
    ("transport.py", "    return (u.scheme == \"https\" and u.hostname == API_HOST and port in (None, 443)",
     "    return (u.scheme == \"https\" and port in (None, 443)"),
    ("transport.py", "        return None  # urllib lève", "        return super().redirect_request(req, fp, code, msg, headers, newurl)  # urllib lève"),
    ("transport.py", "        shown = tuple((k, \"<masqué>\" if k.lower() == \"authorization\" else v)",
     "        shown = tuple((k, v if k.lower() == \"authorization\" else v)"),
]
bad = 0
for i, (fname, old, new) in enumerate(MUTANTS, 1):
    with tempfile.TemporaryDirectory() as d:
        dst = pathlib.Path(d) / "provider"
        shutil.copytree(SRC, dst, ignore=shutil.ignore_patterns("__pycache__"))
        f = dst / "x_official" / fname
        txt = f.read_text()
        if txt.count(old) != 1:
            print(f"M{i}: motif introuvable/ambigu ({txt.count(old)})")
            bad += 1
            continue
        f.write_text(txt.replace(old, new))
        try:
            r = subprocess.run([sys.executable, "-I", "-m", "unittest", "discover", "-s", "tests", "-t", "."],
                               cwd=dst, capture_output=True, text=True, timeout=30)
            killed = r.returncode != 0
        except subprocess.TimeoutExpired:
            killed = True  # interblocage = garde « busy » supprimée
        print(f"M{i} {fname}: {'tué' if killed else 'SURVIVANT'}")
        bad += 0 if killed else 1
print("mutants survivants/invalides:", bad)
sys.exit(1 if bad else 0)
