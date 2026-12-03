"""Serveur de DÉVELOPPEMENT du nouveau client X TV (stdlib seulement, boucle locale uniquement).

Sert la liste POSITIVE des fichiers de ../web/ et deux routes :
  GET  /api/x/feed   -> 200 {"posts": [...], "capabilities": {"like": bool, "bookmark": bool}} | 401 sans fil
  POST /api/x/action -> JSON {"postId", "kind", "desired"} -> {"status"[, "value"]}

Chaîne : HTTP -> gardes (Host, Origin, Sec-Fetch-*, JSON strict, limites) -> AccountGateway (../gateway.py)
-> XOfficialProvider (../provider/x_official) -> transport injecté.

Par défaut AUCUN compte : pas de fournisseur, pas de transport, aucune requête sortante, aucune facturation ; le fil
répond 401. Ce module ne lit aucun secret, n'instancie jamais `UrllibTransport` et ne journalise ni corps, ni
en-têtes, ni identifiants de publication, ni jeton. Le seul point d'injection d'un compte est `build_server(provider=)`
(tests : faux transport en mémoire).
"""
from __future__ import annotations

import argparse
import ipaddress
import json
import os
import pathlib
import socket
import stat
import sys
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable, Dict, Optional

_HERE = pathlib.Path(__file__).resolve().parent
_APP = _HERE.parent                      # apps/x-tv
for _p in (str(_APP), str(_APP / "provider")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from gateway import AccountGateway                       # noqa: E402  (signature inchangée)
from x_official import ProviderError                     # noqa: E402

WEB_ROOT = _APP / "web"

# Liste POSITIVE : chemin d'URL -> (fichier dans web/, type MIME). Rien d'autre n'est jamais lu.
ASSETS: Dict[str, tuple] = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/main.mjs": ("main.mjs", "text/javascript; charset=utf-8"),
    "/app.mjs": ("app.mjs", "text/javascript; charset=utf-8"),
    "/model.mjs": ("model.mjs", "text/javascript; charset=utf-8"),
    "/nav.mjs": ("nav.mjs", "text/javascript; charset=utf-8"),
    "/data.mjs": ("data.mjs", "text/javascript; charset=utf-8"),
    "/media.mjs": ("media.mjs", "text/javascript; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
}
FEED_PATH = "/api/x/feed"
ACTION_PATH = "/api/x/action"
KINDS = ("like", "bookmark")

MAX_ASSET_BYTES = 1024 * 1024
MAX_BODY_BYTES = 1024
MAX_TARGET_LEN = 2048
MAX_HEADERS = 48
SOCKET_TIMEOUT_S = 10.0
MAX_CONCURRENT = 8

CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
       "media-src 'self' https://video.twimg.com; img-src 'self' data:; base-uri 'none'; form-action 'none'; "
       "frame-ancestors 'none'")
_COMMON_HEADERS = (
    ("X-Content-Type-Options", "nosniff"),
    ("Referrer-Policy", "no-referrer"),
    ("X-Frame-Options", "DENY"),
    ("Cross-Origin-Resource-Policy", "same-origin"),
    ("Cross-Origin-Opener-Policy", "same-origin"),
    ("Content-Security-Policy", CSP),
)


class _Reject(Exception):
    def __init__(self, code: int, error: str, body: Optional[dict] = None):
        super().__init__(error)
        self.code, self.error, self.body = code, error, body


def _no_dupes(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise ValueError("duplicate key")
        out[k] = v
    return out


def _no_constants(_name):
    raise ValueError("non-JSON constant")


def parse_action_body(raw: bytes):
    """JSON strict : UTF-8, objet unique, clés non dupliquées, ni NaN ni Infinity. Lève ValueError sinon."""
    text = raw.decode("utf-8")  # UnicodeDecodeError est un ValueError
    return json.loads(text, object_pairs_hook=_no_dupes, parse_constant=_no_constants)


def loopback_literal(host: str) -> ipaddress._BaseAddress:
    """Seule une adresse IP littérale de boucle locale est acceptée (jamais un nom, jamais 0.0.0.0/LAN)."""
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        raise ValueError("adresse d'écoute : IP littérale de boucle locale exigée") from None
    if not ip.is_loopback:
        raise ValueError("adresse d'écoute hors boucle locale refusée")
    return ip


class _RateWindow:
    def __init__(self, limit: int, window_s: float, clock: Callable[[], float]):
        self.limit, self.window_s, self.clock = limit, window_s, clock
        self.hits: deque = deque()
        self.lock = threading.Lock()

    def take(self) -> bool:
        if self.limit <= 0:
            return True
        with self.lock:
            now = self.clock()
            while self.hits and now - self.hits[0] >= self.window_s:
                self.hits.popleft()
            if len(self.hits) >= self.limit:
                return False
            self.hits.append(now)
            return True


class Account:
    """Assemble AccountGateway et XOfficialProvider sans changer leurs signatures.

    - fil : `AccountGateway.feed()` (qui appelle `provider.feed()`) ;
    - capacités : `provider.capabilities()[kind + "_write"]["enabled"]` (aucune requête réseau) ;
    - action : `AccountGateway.action(body)` (qui appelle `provider.set_action(post_id, kind, desired)`),
      UNIQUEMENT si la capacité était annoncée au dernier fil servi ET l'est encore.
    """

    def __init__(self, provider=None):
        self.provider = provider
        self.gateway = AccountGateway(provider)
        self._served = {k: False for k in KINDS}
        self._lock = threading.Lock()

    @property
    def connected(self) -> bool:
        return self.provider is not None

    def capabilities(self) -> Dict[str, bool]:
        if self.provider is None:
            return {k: False for k in KINDS}
        try:
            caps = self.provider.capabilities()
        except Exception:
            return {k: False for k in KINDS}
        out = {}
        for k in KINDS:
            entry = caps.get(f"{k}_write") if isinstance(caps, dict) else None
            out[k] = isinstance(entry, dict) and entry.get("enabled") is True
        return out

    def feed(self) -> dict:
        with self._lock:
            self._served = {k: False for k in KINDS}
        result = self.gateway.feed()          # lève PermissionError / ProviderError / ValueError
        caps = self.capabilities()
        with self._lock:
            self._served = dict(caps)
        return {"posts": result["posts"], "capabilities": caps}

    def actionable(self, kind) -> bool:
        if kind not in KINDS:
            return False
        with self._lock:
            served = self._served.get(kind) is True
        return served and self.capabilities()[kind]

    def action(self, body) -> dict:
        return self.gateway.action(body)


def _feed_error(exc: Exception):
    if isinstance(exc, PermissionError):
        return 401, "no_account"
    if isinstance(exc, ProviderError):
        if exc.code == "no_credential" or exc.http_status == 401:
            return 401, "no_account"
        if exc.code.startswith("missing_scope") or exc.http_status == 403:
            return 403, "not_authorized"
        if exc.http_status == 429:
            return 503, "rate_limited"
        return 502, "feed_unavailable"
    return 502, "feed_unavailable"


class DevServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False
    request_queue_size = 16

    def __init__(self, host: str, port: int, account: Account, *, web_root: pathlib.Path = WEB_ROOT,
                 feed_min_interval_s: float = 5.0, actions_per_minute: int = 20,
                 clock: Callable[[], float] = time.monotonic, log: Optional[Callable[[str], None]] = None):
        ip = loopback_literal(host)
        self.address_family = socket.AF_INET6 if ip.version == 6 else socket.AF_INET
        self.account = account
        self.web_root = pathlib.Path(web_root).resolve(strict=True)
        self.feed_min_interval_s = feed_min_interval_s
        self.clock = clock
        self._last_feed = None
        self._feed_lock = threading.Lock()
        self.action_rate = _RateWindow(actions_per_minute, 60.0, clock)
        self.slots = threading.BoundedSemaphore(MAX_CONCURRENT)
        self.log = log or (lambda line: None)
        super().__init__((str(ip), port), Handler)
        bound = ipaddress.ip_address(self.server_address[0])
        if not bound.is_loopback:  # ceinture et bretelles
            self.server_close()
            raise RuntimeError("socket hors boucle locale")
        self.port = self.server_address[1]
        hosts = {f"{ip}:{self.port}" if ip.version == 4 else f"[{ip}]:{self.port}", f"localhost:{self.port}"}
        self.allowed_hosts = frozenset(hosts)

    def verify_request(self, request, client_address):
        try:
            return ipaddress.ip_address(client_address[0]).is_loopback
        except ValueError:
            return False

    def feed_allowed(self) -> bool:
        with self._feed_lock:
            now = self.clock()
            if (self.feed_min_interval_s > 0 and self._last_feed is not None
                    and now - self._last_feed < self.feed_min_interval_s):
                return False
            self._last_feed = now
            return True


class Handler(BaseHTTPRequestHandler):
    server: DevServer
    protocol_version = "HTTP/1.0"     # une requête par connexion : pas de renvoi automatique sur socket réutilisé
    timeout = SOCKET_TIMEOUT_S
    server_version = "OpenTV-xtv-dev"
    sys_version = ""

    # ------------------------------------------------------------ journalisation minimale
    def log_message(self, format, *args):  # noqa: A002 - API stdlib ; on n'écrit jamais l'entrée brute
        return

    def log_error(self, format, *args):  # noqa: A002
        return

    def _log(self, code: int):
        path = getattr(self, "path", None)
        route = path.split("?", 1)[0] if isinstance(path, str) else ""
        if route not in ASSETS and route not in (FEED_PATH, ACTION_PATH):
            route = "<autre>"
        method = getattr(self, "command", None)
        method = method if method in ("GET", "POST") else "<autre>"
        self.server.log(f"{method} {route} {code}")

    # ------------------------------------------------------------ réponses
    def _send(self, code: int, body: bytes, ctype: str, *, api: bool):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in _COMMON_HEADERS:
            self.send_header(k, v)
        self.send_header("Connection", "close")
        self.end_headers()
        if getattr(self, "command", None) != "HEAD":
            self.wfile.write(body)
        self._log(code)

    def _json(self, code: int, obj: dict):
        self._send(code, json.dumps(obj, separators=(",", ":")).encode("utf-8"), "application/json", api=True)

    def send_error(self, code, message=None, explain=None):
        # Réponse d'erreur stdlib (ligne/en-têtes invalides) : jamais d'écho de l'entrée.
        try:
            self.close_connection = True
            self._json(code, {"error": "bad_request"})
        except Exception:
            pass

    # ------------------------------------------------------------ gardes communes
    def _guard_common(self) -> str:
        if len(self.headers) > MAX_HEADERS:
            raise _Reject(431, "too_many_headers")
        if not isinstance(self.path, str) or len(self.path) > MAX_TARGET_LEN or not self.path.startswith("/"):
            raise _Reject(400, "bad_target")
        hosts = self.headers.get_all("Host") or []
        if len(hosts) != 1 or hosts[0] not in self.server.allowed_hosts:
            raise _Reject(421, "bad_host")  # anti-DNS-rebinding
        return hosts[0]

    def _guard_api(self, host: str, *, write: bool):
        origins = self.headers.get_all("Origin") or []
        if len(origins) > 1:
            raise _Reject(403, "bad_origin")
        origin = origins[0] if origins else None
        if write and origin is None:
            raise _Reject(403, "origin_required")
        if origin is not None and origin != "http://" + host:
            raise _Reject(403, "bad_origin")
        site = self.headers.get("Sec-Fetch-Site")
        if site is not None and site != "same-origin":
            raise _Reject(403, "cross_site")
        dest = self.headers.get("Sec-Fetch-Dest")
        if dest is not None and dest != "empty":
            raise _Reject(403, "bad_destination")
        if "?" in self.path:
            raise _Reject(400, "query_refused")

    def _dispatch(self, fn):
        if not self.server.slots.acquire(blocking=False):
            self.close_connection = True
            return self._json(503, {"error": "busy"})
        try:
            fn()
        except _Reject as r:
            self._json(r.code, r.body if r.body is not None else {"error": r.error})
        except (ConnectionError, socket.timeout):
            self.close_connection = True
        except Exception:
            self._json(500, {"error": "internal"})
        finally:
            self.server.slots.release()

    # ------------------------------------------------------------ méthodes
    def do_GET(self):
        self._dispatch(self._get)

    def do_POST(self):
        self._dispatch(self._post)

    def _not_allowed(self):
        def go():
            self._guard_common()
            raise _Reject(405, "method_not_allowed")
        self._dispatch(go)

    do_HEAD = do_PUT = do_DELETE = do_PATCH = do_OPTIONS = do_TRACE = do_CONNECT = _not_allowed

    def _get(self):
        host = self._guard_common()
        route = self.path.split("?", 1)[0]
        if route == FEED_PATH:
            self._guard_api(host, write=False)
            return self._feed()
        if route == ACTION_PATH:
            raise _Reject(405, "method_not_allowed")
        if route not in ASSETS:
            raise _Reject(404, "not_found")
        return self._asset(*ASSETS[route])

    def _asset(self, name: str, ctype: str):
        path = self.server.web_root / name
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
        try:
            fd = os.open(path, flags)
        except OSError:
            raise _Reject(404, "not_found") from None
        try:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_ASSET_BYTES:
                raise _Reject(404, "not_found")
            with os.fdopen(fd, "rb", closefd=False) as f:
                data = f.read(MAX_ASSET_BYTES + 1)
        finally:
            os.close(fd)
        if len(data) > MAX_ASSET_BYTES:
            raise _Reject(404, "not_found")
        self._send(200, data, ctype, api=False)

    def _feed(self):
        acct = self.server.account
        if not acct.connected:
            raise _Reject(401, "no_account")          # aucun fil, aucun appel
        if not self.server.feed_allowed():
            raise _Reject(429, "feed_rate_limited")    # garde de facturation
        try:
            out = acct.feed()
        except Exception as exc:  # jamais de détail du fournisseur dans la réponse
            code, err = _feed_error(exc)
            raise _Reject(code, err) from None
        self._json(200, out)

    def _post(self):
        host = self._guard_common()
        route = self.path.split("?", 1)[0]
        if route != ACTION_PATH:
            raise _Reject(404 if route not in ASSETS and route != FEED_PATH else 405, "not_found")
        self._guard_api(host, write=True)
        ctype = (self.headers.get("Content-Type") or "").replace(" ", "").lower()
        if ctype not in ("application/json", "application/json;charset=utf-8"):
            raise _Reject(415, "json_required")
        if self.headers.get("Transfer-Encoding") is not None:
            raise _Reject(411, "length_required")
        lengths = self.headers.get_all("Content-Length") or []
        if len(lengths) != 1 or not lengths[0].isdigit():
            raise _Reject(411, "length_required")
        n = int(lengths[0])
        if n > MAX_BODY_BYTES:
            self.close_connection = True
            raise _Reject(413, "body_too_large")
        raw = self.rfile.read(n)
        if len(raw) != n:
            raise _Reject(400, "short_body")
        try:
            body = parse_action_body(raw)
        except (ValueError, RecursionError):
            raise _Reject(400, "bad_json", {"status": "denied"}) from None
        acct = self.server.account
        if not acct.connected:
            raise _Reject(401, "no_account", {"status": "denied"})
        if not isinstance(body, dict) or not acct.actionable(body.get("kind")):
            # Capacité absente ou entrée invalide : aucune requête au gateway ni au fournisseur.
            return self._json(200, {"status": "denied"})
        if not self.server.action_rate.take():
            raise _Reject(429, "action_rate_limited", {"status": "denied"})
        reply = acct.action(body)
        out = {"status": reply.get("status") if reply.get("status") in ("confirmed", "accepted", "denied",
                                                                        "unknown") else "unknown"}
        if out["status"] == "confirmed":
            if type(reply.get("value")) is not bool:
                out = {"status": "unknown"}
            else:
                out["value"] = reply["value"]
        self._json(200, out)


def build_server(*, host: str = "127.0.0.1", port: int = 0, provider=None, **kw) -> DevServer:
    """Point d'injection unique. `provider=None` (défaut) = aucun compte, aucun réseau, aucune facturation."""
    return DevServer(host, port, Account(provider), **kw)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Serveur de dev OpenTV X TV (boucle locale, sans compte).")
    ap.add_argument("--host", default="127.0.0.1", help="IP littérale de boucle locale (127.0.0.1 ou ::1)")
    ap.add_argument("--port", type=int, default=8790)
    args = ap.parse_args(argv)
    # Volontairement AUCUNE option de compte, de jeton ou de transport réel.
    srv = build_server(host=args.host, port=args.port, provider=None,
                       log=lambda line: print(line, file=sys.stderr, flush=True))
    print(f"OpenTV X TV (dev, sans compte) : http://{args.host if ':' not in args.host else '[' + args.host + ']'}"
          f":{srv.port}/  — démo : /?mode=demo — Ctrl+C pour arrêter", file=sys.stderr, flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
