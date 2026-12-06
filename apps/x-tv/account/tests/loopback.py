"""Banc HERMÉTIQUE : PKI de test (openssl), faux X en TLS sur 127.0.0.1, connexions épinglées sur la boucle locale.

Rien ne quitte la machine : chaque nom (api.x.com, x.com, tv.opentv.test) est résolu vers 127.0.0.1 par une connexion
épinglée, et le certificat présenté est vérifié pour CE nom contre l'AC de test (vérification TLS réelle, SNI réel).
Le « consentement » X est une fixture : elle valide la requête d'autorisation comme le documente X puis décide
(approve/deny) à la place d'un humain. Aucun compte, aucun jeton, aucune donnée réels.
"""
from __future__ import annotations

import base64
import hashlib
import http.client
import importlib.util
import json
import os
import pathlib
import secrets
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from socketserver import ThreadingMixIn

HERE = pathlib.Path(__file__).resolve().parent
PROVIDER = HERE.parents[1] / "provider"
if str(PROVIDER) not in sys.path:
    sys.path.insert(0, str(PROVIDER))

_spec = importlib.util.spec_from_file_location("provider_fake_x", PROVIDER / "tests" / "fake_x.py")
fake_x = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fake_x)

from x_official.transport import HttpRequest, UrllibTransport, _NoRedirect  # noqa: E402

TV_HOST = "tv.opentv.test"
CLIENT_ID = "opentv-test-client"
CLIENT_SECRET = "test-secret-not-real-0123456789"


# ------------------------------------------------------------------------------------------------ PKI de test
class TestPKI:
    """AC + un certificat serveur par nom, générés par openssl dans un répertoire 0700 éphémère."""

    def __init__(self, names=("api.x.com", "x.com", TV_HOST)):
        self.dir = pathlib.Path(tempfile.mkdtemp(prefix="xtv-pki-"))
        d = self.dir
        self._run("req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes",
                  "-keyout", d / "ca.key", "-out", d / "ca.pem", "-days", "2", "-subj", "/CN=OpenTV test CA",
                  "-addext", "basicConstraints=critical,CA:TRUE", "-addext", "keyUsage=critical,keyCertSign,cRLSign")
        self.certs = {}
        for n in names:
            key, csr, crt, ext = d / f"{n}.key", d / f"{n}.csr", d / f"{n}.pem", d / f"{n}.ext"
            ext.write_text(f"subjectAltName=DNS:{n}\nbasicConstraints=critical,CA:FALSE\n"
                           "keyUsage=critical,digitalSignature\nextendedKeyUsage=serverAuth\n"
                           "authorityKeyIdentifier=keyid\nsubjectKeyIdentifier=hash\n")
            self._run("req", "-new", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes",
                      "-keyout", key, "-out", csr, "-subj", f"/CN={n}")
            self._run("x509", "-req", "-in", csr, "-CA", d / "ca.pem", "-CAkey", d / "ca.key", "-CAcreateserial",
                      "-out", crt, "-days", "2", "-extfile", ext)
            os.chmod(key, 0o600)
            self.certs[n] = (crt, key)

    @staticmethod
    def _run(*args):
        subprocess.run(["openssl", *map(str, args)], check=True, capture_output=True, timeout=30)

    def client_context(self) -> ssl.SSLContext:
        ctx = ssl.create_default_context(cafile=str(self.dir / "ca.pem"))   # vérif. nom + chaîne, TLS ≥ 1.2
        return ctx

    def server_context(self, *names) -> ssl.SSLContext:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        default = names[0]
        ctx.load_cert_chain(*map(str, self.certs[default]))
        others = {n: ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER) for n in names[1:]}
        for n, c in others.items():
            c.load_cert_chain(*map(str, self.certs[n]))

        def sni(sock, name, _ctx):
            if name in others:
                sock.context = others[name]
        ctx.sni_callback = sni
        return ctx


# ------------------------------------------------------------------------------------------------ connexions épinglées
class PinnedHTTPSConnection(http.client.HTTPSConnection):
    pins: dict = {}

    def connect(self):
        port = self.pins[self.host]                       # KeyError => nom non épinglé : jamais de DNS réel
        sock = socket.create_connection(("127.0.0.1", port), self.timeout)
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host)


def pinned_conn_class(pins):
    return type("Pinned", (PinnedHTTPSConnection,), {"pins": dict(pins)})


class PinnedHTTPSHandler(urllib.request.HTTPSHandler):
    def __init__(self, pins, ctx):
        super().__init__(context=ctx)
        self._cls, self._ctx = pinned_conn_class(pins), ctx

    def https_open(self, req):
        return self.do_open(self._cls, req, context=self._ctx)


def real_transport(pins, ctx) -> UrllibTransport:
    """Le VRAI UrllibTransport de l'adaptateur (gardes d'URL, sans proxy ni redirection, corps borné) ; seule la
    résolution est épinglée sur 127.0.0.1."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect(), PinnedHTTPSHandler(pins, ctx))
    return UrllibTransport(opener)


def phone_get(url, pins, ctx, headers=None):
    """Le navigateur du téléphone : un GET, sans suivre de redirection. -> (status, headers, body)."""
    u = urllib.parse.urlsplit(url)
    conn = pinned_conn_class(pins)(u.hostname, u.port or 443, context=ctx, timeout=10)
    try:
        target = u.path + ("?" + u.query if u.query else "")
        hdrs = {"User-Agent": "phone-fixture"}
        hdrs.update(headers or {})
        conn.request("GET", target, headers=hdrs)
        r = conn.getresponse()
        return r.status, {k.lower(): v for k, v in r.getheaders()}, r.read()
    finally:
        conn.close()


# ------------------------------------------------------------------------------------------------ IPv4 Tailscale FICTIVES
# Adresses de fixture (100.64.0.0/10), jamais celles d'un vrai appareil. Les tests réseau du mode `tailscale_ipv4` ne
# s'exécutent que si ces trois adresses sont LOCALES (ex. conteneur Linux `--network none` qui les ajoute à `lo`) :
# toute connexion reste alors sur l'interface de bouclage. Ailleurs ils sont sautés AVANT toute connexion.
TS_PI, TS_PHONE, TS_OTHER = "100.64.0.10", "100.64.0.20", "100.64.0.30"
TS_ABSENT = "100.64.0.99"            # jamais configurée : l'écoute doit échouer (callback_unavailable)
TS_FIXTURE = (TS_PI, TS_PHONE, TS_OTHER)


def addresses_local(addrs=TS_FIXTURE) -> bool:
    """Vrai si chaque adresse est attribuée à cette machine (bind seulement, aucun paquet émis)."""
    for a in addrs:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            s.bind((a, 0))
        except OSError:
            return False
        finally:
            s.close()
    return True


class SourcedHTTPSConnection(http.client.HTTPSConnection):
    """Le téléphone sur le tailnet : connexion vers `dst` depuis l'adresse source `src`, certificat vérifié pour le
    nom de l'URL (SNI réel). Jamais de DNS."""
    src = dst = None

    def connect(self):
        sock = socket.create_connection((self.dst, self.port), self.timeout, source_address=(self.src, 0))
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host)


def sourced_get(url, src, dst, ctx, headers=None):
    """GET depuis l'IPv4 source `src` vers l'IPv4 `dst` (port de l'URL), Host = nom:port de l'URL."""
    u = urllib.parse.urlsplit(url)
    cls = type("Sourced", (SourcedHTTPSConnection,), {"src": src, "dst": dst})
    conn = cls(u.hostname, u.port or 443, context=ctx, timeout=10)
    try:
        conn.request("GET", u.path + ("?" + u.query if u.query else ""), headers=dict(headers or {}))
        r = conn.getresponse()
        return r.status, {k.lower(): v for k, v in r.getheaders()}, r.read()
    finally:
        conn.close()


def raw_bytes_from(src, dst, port, timeout=3.0) -> bytes:
    """Connexion TCP brute depuis `src` + ClientHello réel : renvoie les octets reçus du serveur (b'' si fermé sans
    réponse). Une source refusée avant la poignée de main TLS ne reçoit AUCUN octet (pas de ServerHello)."""
    s = socket.create_connection((dst, port), timeout, source_address=(src, 0))
    try:
        hello = ssl.MemoryBIO()
        out = ssl.MemoryBIO()
        obj = ssl.create_default_context().wrap_bio(hello, out, server_hostname=TV_HOST)
        try:
            obj.do_handshake()
        except ssl.SSLWantReadError:
            pass
        s.sendall(out.read())
        s.settimeout(timeout)
        try:
            return s.recv(4096)
        except (ConnectionError, socket.timeout):
            return b""
    finally:
        s.close()


# ------------------------------------------------------------------------------------------------ faux X (TLS)
def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


class FakeOAuth:
    """Serveur d'autorisation X simulé, d'après docs.x.com (code 30 s, exact match, S256, rotation du refresh)."""
    KNOWN_SCOPES = {"tweet.read", "users.read", "offline.access", "like.read", "bookmark.read", "bookmark.write",
                    "like.write", "tweet.write", "follows.read", "dm.read"}

    def __init__(self, fakex, clock, *, callbacks, secret=None):
        self.fakex, self.clock, self.callbacks, self.secret = fakex, clock, set(callbacks), secret
        self.consent = "approve"
        self.grant_scopes = None
        self.codes, self.refresh = {}, {}
        self.authorize_queries, self.token_calls, self.revoked = [], [], []
        self.token_fault = None            # HttpResponse-like (status, body) injecté une fois
        self.lock = threading.Lock()

    def authorize(self, query):
        q = urllib.parse.parse_qs(query, keep_blank_values=True, strict_parsing=True)
        self.authorize_queries.append(q)
        one = {k: v[0] for k, v in q.items() if len(v) == 1}
        if len(one) != len(q):
            return 400, None
        redirect = one.get("redirect_uri")
        if (one.get("response_type") != "code" or one.get("client_id") != CLIENT_ID or redirect not in self.callbacks
                or one.get("code_challenge_method") != "S256"
                or not isinstance(one.get("code_challenge"), str) or len(one["code_challenge"]) != 43
                or not (1 <= len(one.get("state", "")) <= 500)):
            return 400, None                 # « Callback URL not approved » etc. : jamais de redirection
        scopes = set(one.get("scope", "").split(" "))
        if not scopes <= self.KNOWN_SCOPES:
            return 400, None
        sep = "&" if "?" in redirect else "?"
        if self.consent == "deny":
            return 302, redirect + sep + urllib.parse.urlencode({"error": "access_denied", "state": one["state"]})
        code = _b64url(secrets.token_bytes(24))
        with self.lock:
            granted = set(self.grant_scopes) if self.grant_scopes is not None else scopes
            self.codes[code] = {"challenge": one["code_challenge"], "redirect": redirect, "scopes": granted,
                                "issued": self.clock.t, "used": False}
        return 302, redirect + sep + urllib.parse.urlencode({"state": one["state"], "code": code})

    def _client_ok(self, form, auth):
        if self.secret is not None:
            want = "Basic " + base64.b64encode(f"{CLIENT_ID}:{self.secret}".encode()).decode()
            return auth == want
        return auth is None and form.get("client_id") == CLIENT_ID

    def _issue(self, scopes):
        at = "at-" + _b64url(secrets.token_bytes(24))
        self.fakex.tokens[at] = {"uid": fake_x.ME, "scopes": set(scopes)}
        body = {"token_type": "bearer", "expires_in": 7200, "access_token": at, "scope": " ".join(sorted(scopes))}
        if "offline.access" in scopes:
            rt = "rt-" + _b64url(secrets.token_bytes(24))
            self.refresh[rt] = set(scopes)
            body["refresh_token"] = rt
        return body

    def token(self, form, auth):
        with self.lock:
            self.token_calls.append(dict(form))
            if self.token_fault is not None:
                f, self.token_fault = self.token_fault, None
                return f
            if not self._client_ok(form, auth):
                return 401, {"error": "unauthorized_client"}
            if form.get("grant_type") == "authorization_code":
                c = self.codes.get(form.get("code"))
                if c is None or c["used"]:
                    return 400, {"error": "invalid_grant"}
                c["used"] = True                                         # usage unique côté X aussi
                if self.clock.t - c["issued"] > 30:
                    return 400, {"error": "invalid_grant", "error_description": "expired"}
                if form.get("redirect_uri") != c["redirect"]:
                    return 400, {"error": "invalid_grant"}
                v = form.get("code_verifier", "")
                if _b64url(hashlib.sha256(v.encode()).digest()) != c["challenge"]:
                    return 400, {"error": "invalid_grant"}
                return 200, self._issue(c["scopes"])
            if form.get("grant_type") == "refresh_token":
                scopes = self.refresh.pop(form.get("refresh_token"), None)    # rotation : l'ancien meurt
                if scopes is None:
                    return 400, {"error": "invalid_grant"}
                return 200, self._issue(scopes)
            return 400, {"error": "unsupported_grant_type"}

    def revoke(self, form, auth):
        with self.lock:
            if not self._client_ok(form, auth):
                return 401, {"error": "unauthorized_client"}
            tok = form.get("token")
            self.revoked.append(tok)
            self.fakex.tokens.pop(tok, None)
            self.refresh.pop(tok, None)
            return 200, {"revoked": True}


class _XHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *a):
        return

    def _reply(self, status, headers, body: bytes):
        self.send_response(status)
        for k, v in headers.items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _handle(self):
        srv = self.server
        host = self.headers.get("Host", "").split(":")[0]
        u = urllib.parse.urlsplit(self.path)
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n) if n else b""
        srv.log.append((self.command, host, u.path))
        oauth = srv.oauth
        if host == "x.com" and self.command == "GET" and u.path == "/i/oauth2/authorize":
            status, loc = oauth.authorize(u.query)
            return self._reply(status, {"Location": loc} if loc else {}, b"")
        if host == "api.x.com" and self.command == "POST" and u.path in ("/2/oauth2/token", "/2/oauth2/revoke"):
            if self.headers.get("Content-Type") != "application/x-www-form-urlencoded":
                return self._reply(400, {}, b"{}")
            form = dict(urllib.parse.parse_qsl(body.decode()))
            fn = oauth.token if u.path.endswith("token") else oauth.revoke
            status, obj = fn(form, self.headers.get("Authorization"))
            return self._reply(status, {"Content-Type": "application/json"}, json.dumps(obj).encode())
        if host == "api.x.com":
            req = HttpRequest(self.command, "https://api.x.com" + self.path, tuple(self.headers.items()), body or None)
            r = srv.fakex(req)
            return self._reply(r.status, dict(r.headers), r.body)
        return self._reply(404, {}, b"")

    do_GET = do_POST = do_DELETE = _handle


class _TLSServer(ThreadingMixIn, HTTPServer):
    daemon_threads = True
    block_on_close = False

    def __init__(self, ctx, handler):
        self.ctx = ctx
        super().__init__(("127.0.0.1", 0), handler)

    def get_request(self):
        sock, addr = self.socket.accept()
        return self.ctx.wrap_socket(sock, server_side=True), addr


class FakeXServer:
    def __init__(self, pki: TestPKI, clock, *, callbacks, secret=None):
        self.fakex = fake_x.FakeX()
        self.fakex.tokens.clear()                     # seuls les jetons émis par l'OAuth simulé sont valides
        self.oauth = FakeOAuth(self.fakex, clock, callbacks=callbacks, secret=secret)
        self.srv = _TLSServer(pki.server_context("api.x.com", "x.com"), _XHandler)
        self.srv.fakex, self.srv.oauth, self.srv.log = self.fakex, self.oauth, []
        self.port = self.srv.server_address[1]
        self.thread = threading.Thread(target=self.srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        self.thread.start()

    @property
    def log(self):
        return self.srv.log

    def api_calls(self):
        return [e for e in self.log if e[1] == "api.x.com" and not e[2].startswith("/2/oauth2/")]

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p
