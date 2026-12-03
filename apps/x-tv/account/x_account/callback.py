"""Point de retour OAuth pour le téléphone : HTTPS uniquement, ouvert seulement pendant une demande en cours.

X redirige le navigateur du téléphone vers la redirect_uri EXACTE enregistrée (https://<nom DNS>/<chemin>). Ce
listener répond sur cette URL depuis le réseau local, en TLS avec le certificat du propriétaire pour ce nom. Il n'existe
aucune variante HTTP : le constructeur exige un contexte TLS serveur.

Gardes : source en adresse privée/locale ; GET seulement ; Host exact ; chemin exact (sans normalisation) ; requête
stricte (clés connues, uniques, bornées) ; 30 requêtes/min ; délai socket 5 s ; réponses fixes sans écho, `no-store`,
`no-referrer`, CSP `default-src 'none'`. Fermé dès que la demande est consommée, annulée ou expirée.
"""
from __future__ import annotations

import ipaddress
import pathlib
import socket
import ssl
import threading
import time
import urllib.parse
from collections import deque
from http.server import BaseHTTPRequestHandler, HTTPServer
from socketserver import ThreadingMixIn
from typing import Callable, Optional

from .config import OAuthSettings
from .oauth import CONNECTED, DENIED, EXPIRED, INSUFFICIENT_SCOPE, INVALID, NO_PENDING
from .securefile import read_private_path, require_outside_repo

PRIVATE_NETS = tuple(ipaddress.ip_network(n) for n in (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8", "169.254.0.0/16",
    "::1/128", "fc00::/7", "fe80::/10"))
ALLOWED_KEYS = frozenset({"state", "code", "error", "error_description", "error_uri"})
MAX_TARGET = 2048
CALLBACKS_PER_MINUTE = 30
SOCKET_TIMEOUT_S = 5.0

_PAGES = {
    CONNECTED: (200, "OpenTV est relié à votre compte X. Vous pouvez fermer cette page et revenir à la télé."),
    DENIED: (200, "Autorisation refusée : OpenTV n'a reçu aucun accès. Vous pouvez fermer cette page."),
    INSUFFICIENT_SCOPE: (403, "Autorisation incomplète : rien n'a été conservé. Recommencez depuis la télé."),
    EXPIRED: (410, "Demande expirée ou déjà utilisée. Recommencez depuis la télé."),
    NO_PENDING: (410, "Demande expirée ou déjà utilisée. Recommencez depuis la télé."),
    INVALID: (400, "Demande invalide."),
}
_FAILED_PAGE = (502, "La connexion n'a pas abouti. Recommencez depuis la télé.")


def source_allowed(host: str) -> bool:
    try:
        ip = ipaddress.ip_address(host.split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return any(ip.version == n.version and ip in n for n in PRIVATE_NETS)


def bind_address(host: str) -> ipaddress._BaseAddress:
    """IP littérale précise, privée ou locale (jamais 0.0.0.0/::, jamais une adresse publique)."""
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        raise ValueError("callback_bind : IP littérale exigée") from None
    if ip.is_unspecified or not source_allowed(str(ip)):
        raise ValueError("callback_bind : adresse privée précise exigée")
    return ip


def server_tls_context(cert_file, key_file) -> ssl.SSLContext:
    """Certificat du propriétaire pour le nom de la redirect_uri ; clé 0600 hors dépôt. TLS ≥ 1.2."""
    cert = require_outside_repo(pathlib.Path(cert_file))
    key = require_outside_repo(pathlib.Path(key_file))
    read_private_path(key, 64 * 1024)          # vérifie propriétaire, 0600, pas de lien symbolique
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.options |= getattr(ssl, "OP_NO_COMPRESSION", 0)
    ctx.load_cert_chain(str(cert), str(key))
    return ctx


class _Rate:
    def __init__(self, limit: int, clock: Callable[[], float]):
        self.limit, self.clock, self.hits, self.lock = limit, clock, deque(), threading.Lock()

    def take(self) -> bool:
        with self.lock:
            now = self.clock()
            while self.hits and now - self.hits[0] >= 60.0:
                self.hits.popleft()
            if len(self.hits) >= self.limit:
                return False
            self.hits.append(now)
            return True


class _Server(ThreadingMixIn, HTTPServer):
    daemon_threads = True
    block_on_close = False
    allow_reuse_address = True    # SO_REUSEADDR : réouverture malgré TIME_WAIT ; jamais SO_REUSEPORT
    allow_reuse_port = False
    request_queue_size = 8

    def __init__(self, ip, port: int, ctx: ssl.SSLContext, manager, settings: OAuthSettings, rate: _Rate):
        if not isinstance(ctx, ssl.SSLContext):
            raise TypeError("contexte TLS serveur obligatoire")
        self.address_family = socket.AF_INET6 if ip.version == 6 else socket.AF_INET
        self.ctx, self.manager, self.settings, self.rate = ctx, manager, settings, rate
        self.path_exact = settings.redirect.path
        self.host_exact = settings.callback_host_header
        super().__init__((str(ip), port), _Handler)

    def get_request(self):
        sock, addr = self.socket.accept()
        sock.settimeout(SOCKET_TIMEOUT_S)
        return self.ctx.wrap_socket(sock, server_side=True, do_handshake_on_connect=False), addr

    def verify_request(self, request, client_address):
        return source_allowed(client_address[0])

    def handle_error(self, request, client_address):  # jamais de trace (pourrait contenir la requête)
        return


class _Handler(BaseHTTPRequestHandler):
    server: _Server
    protocol_version = "HTTP/1.0"
    timeout = SOCKET_TIMEOUT_S
    server_version = "OpenTV"
    sys_version = ""

    def setup(self):
        self.request.do_handshake()      # échec TLS => connexion fermée, aucune réponse en clair
        super().setup()

    def log_message(self, format, *args):  # noqa: A002 - jamais l'URL (elle porte code et state)
        return

    def log_error(self, format, *args):  # noqa: A002
        return

    def _page(self, code: int, text: str):
        body = ("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'>"
                f"<title>OpenTV</title><p>{text}</p>").encode("utf-8")
        self.send_response(code)
        for k, v in (("Content-Type", "text/html; charset=utf-8"), ("Content-Length", str(len(body))),
                     ("Cache-Control", "no-store"), ("Referrer-Policy", "no-referrer"),
                     ("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'"),
                     ("X-Content-Type-Options", "nosniff"), ("X-Frame-Options", "DENY"), ("Connection", "close")):
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def send_error(self, code, message=None, explain=None):
        try:
            self.close_connection = True
            self._page(400, "Demande invalide.")
        except Exception:
            pass

    def _refuse(self):
        self._page(405, "Méthode refusée.")

    do_POST = do_PUT = do_DELETE = do_PATCH = do_OPTIONS = do_HEAD = do_TRACE = do_CONNECT = _refuse

    def do_GET(self):
        srv = self.server
        if not srv.rate.take():
            return self._page(429, "Trop de demandes.")
        hosts = self.headers.get_all("Host") or []
        if len(hosts) != 1 or hosts[0] != srv.host_exact:
            return self._page(421, "Hôte inattendu.")
        target = self.path
        if not isinstance(target, str) or len(target) > MAX_TARGET:
            return self._page(400, "Demande invalide.")
        path, _, query = target.partition("?")
        if path != srv.path_exact:
            return self._page(404, "Introuvable.")
        try:
            pairs = urllib.parse.parse_qsl(query, keep_blank_values=True, strict_parsing=True, max_num_fields=5)
        except ValueError:
            return self._page(400, "Demande invalide.")
        params = {}
        for k, v in pairs:
            if k in params or k not in ALLOWED_KEYS or len(v) > 1024:
                return self._page(400, "Demande invalide.")
            params[k] = v
        outcome = srv.manager.handle_callback(params)
        self._page(*_PAGES.get(outcome, _FAILED_PAGE))


class CallbackListener:
    """Ouvre/ferme le serveur HTTPS de retour à la demande (appelé par AccountManager)."""

    def __init__(self, bind_ip: str, port: int, tls_context_factory: Callable[[], ssl.SSLContext],
                 settings: OAuthSettings, *, clock: Callable[[], float] = time.monotonic):
        self.ip = bind_address(bind_ip)
        if not (0 <= port <= 65535):
            raise ValueError("port invalide")
        self.port = port
        self._ctx_factory = tls_context_factory
        self.settings = settings
        self.rate = _Rate(CALLBACKS_PER_MINUTE, clock)
        self.manager = None
        self._lock = threading.Lock()
        self._srv: Optional[_Server] = None
        self._thread: Optional[threading.Thread] = None
        self._closer: Optional[threading.Thread] = None
        self.bound_port: Optional[int] = None

    def attach(self, manager) -> None:
        self.manager = manager

    @property
    def is_open(self) -> bool:
        with self._lock:
            return self._srv is not None

    def open(self) -> None:
        with self._lock:
            if self._closer is not None:
                self._closer.join(5)
                self._closer = None
            if self._srv is not None:
                return
            if self.manager is None:
                raise RuntimeError("listener non rattaché")
            srv = _Server(self.ip, self.port, self._ctx_factory(), self.manager, self.settings, self.rate)
            self.bound_port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True,
                                 name="xtv-oauth-callback")
            t.start()
            self._srv, self._thread = srv, t

    @staticmethod
    def _shutdown(srv: _Server) -> None:
        srv.shutdown()
        srv.server_close()

    def close(self) -> None:
        """Non bloquant (peut être appelé depuis un fil de traitement du listener lui-même)."""
        with self._lock:
            srv, self._srv = self._srv, None
            if srv is None:
                return
            self._closer = threading.Thread(target=self._shutdown, args=(srv,), daemon=True)
            self._closer.start()

    def wait_closed(self, timeout: float = 5.0) -> bool:
        with self._lock:
            closer = self._closer
        if closer is not None:
            closer.join(timeout)
            return not closer.is_alive()
        return True
