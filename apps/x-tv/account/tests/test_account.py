"""Compte X d'OpenTV — tests de bout en bout HERMÉTIQUES, appels réellement exercés sur la boucle locale.

Chaîne traversée (sockets réels, TLS réel vérifié par nom contre une AC de test) :
  « télé » http.client -> hôte compte (gardes devserver) -> AccountManager
  « téléphone » -> faux x.com/i/oauth2/authorize (consentement FIXTURE) -> 302 -> CallbackListener HTTPS
     -> AccountManager -> OAuthTransport -> vrai UrllibTransport -> faux api.x.com/2/oauth2/token (TLS)
  « télé » GET /api/x/feed -> AccountGateway -> XOfficialProvider -> BudgetedTransport -> vrai UrllibTransport
     -> faux api.x.com (FakeX de l'adaptateur) en TLS.
Toute connexion hors 127.0.0.1/::1 fait échouer la suite. Aucun compte, jeton, consentement ni frais réels.

Lancer depuis apps/x-tv/account : python3 -I -m unittest discover -s tests -t .
"""
from __future__ import annotations

import http.client
import ipaddress
import json
import os
import pathlib
import shutil
import socket
import tempfile
import threading
import unittest
import urllib.parse

from tests import loopback as lb
from tests.loopback import CLIENT_ID, CLIENT_SECRET, TV_HOST, FakeXServer, TestPKI, free_port, phone_get, real_transport

import host as account_host
from host import ACCOUNT_PATH, CANCEL_PATH, CONNECT_PATH, DISCONNECT_PATH, build_account_host, compose
from x_account import (AccountManager, ApiBudget, BudgetedTransport, InsecurePath, OAuthSettings, OAuthTransport,
                       StoreError, TokenStore, minimal_scopes, s256)
from x_account.budget import BUDGET_FILE, USAGE_FILE
from x_account.callback import CallbackListener, bind_address, server_tls_context, source_allowed
from x_account.securefile import git_root
from x_account.store import TOKENS_FILE
from x_official.transport import HttpRequest, TransportError

P1, P2 = "1900000000000000001", "1900000000000000002"

# ----------------------------------------------------------------------------------------- garde réseau (boucle locale)
_real_connect, _real_connect_ex = socket.socket.connect, socket.socket.connect_ex
OUTBOUND = []
PKI = None


def _check(addr):
    host = addr[0] if isinstance(addr, tuple) else addr
    try:
        ok = ipaddress.ip_address(host).is_loopback
    except ValueError:
        ok = False
    if not ok:
        OUTBOUND.append(host)
        raise PermissionError("connexion hors boucle locale interdite")


def setUpModule():
    global PKI
    socket.socket.connect = lambda self, a: (_check(a), _real_connect(self, a))[1]
    socket.socket.connect_ex = lambda self, a: (_check(a), _real_connect_ex(self, a))[1]
    PKI = TestPKI()


def tearDownModule():
    socket.socket.connect, socket.socket.connect_ex = _real_connect, _real_connect_ex
    shutil.rmtree(PKI.dir, ignore_errors=True)
    assert not OUTBOUND, OUTBOUND


class Clock:
    def __init__(self, t):
        self.t = float(t)

    def __call__(self):
        return self.t


class Bench:
    def __init__(self, *, secret=None, features=None, ttl=600):
        self.mono, self.wall, self.xclock = Clock(1000), Clock(1_800_000_000), Clock(0)
        self.state = pathlib.Path(tempfile.mkdtemp(prefix="xtv-state-"))
        self.cbport = free_port()
        self.redirect = f"https://{TV_HOST}:{self.cbport}/x/oauth/callback"
        self.settings = OAuthSettings(CLIENT_ID, self.redirect, scopes=minimal_scopes(**(features or {})),
                                      client_secret=secret, pending_ttl_s=ttl)
        self.x = FakeXServer(PKI, self.xclock, callbacks={self.redirect}, secret=secret)
        self.cctx = PKI.client_context()
        self.transport = real_transport({"api.x.com": self.x.port}, self.cctx)
        cert, key = PKI.certs[TV_HOST]
        self.listener = CallbackListener("127.0.0.1", self.cbport, lambda: server_tls_context(cert, key),
                                         self.settings, clock=self.mono)
        self.ctx = compose(self.settings, state_dir=self.state, api_transport=self.transport,
                           oauth_transport=self.transport, listener=self.listener, monotonic=self.mono,
                           wallclock=self.wall)
        self.logs, self.tv_bodies = [], []
        self.srv = build_account_host(self.ctx, feed_min_interval_s=0, clock=self.mono, log=self.logs.append)
        self.tvport = self.srv.port
        threading.Thread(target=self.srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        self.pins = {"x.com": self.x.port, "api.x.com": self.x.port, TV_HOST: self.cbport}

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.listener.close()
        self.listener.wait_closed()
        self.x.close()
        shutil.rmtree(self.state, ignore_errors=True)

    # ---------------------------------------------------------------- la télé (Chromium, boucle locale)
    def tv(self, method, path, body=None, *, origin=True, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.tvport, timeout=10)
        h = {"Host": f"127.0.0.1:{self.tvport}"}
        if origin:
            h["Origin"] = f"http://127.0.0.1:{self.tvport}"
        raw = None
        if body is not None:
            raw = body if isinstance(body, bytes) else json.dumps(body).encode()
            h["Content-Type"] = "application/json"
        h.update(headers or {})
        try:
            c.request(method, path, body=raw, headers=h)
            r = c.getresponse()
            data = r.read()
        finally:
            c.close()
        self.tv_bodies.append(data)
        try:
            return r.status, json.loads(data)
        except ValueError:
            return r.status, None

    def connect(self):
        st, j = self.tv("POST", CONNECT_PATH, {})
        assert st == 200, (st, j)
        return j["authorizeUrl"]

    # ---------------------------------------------------------------- le téléphone
    def phone(self, url, headers=None):
        return phone_get(url, self.pins, self.cctx, headers)

    def consent(self, authorize_url):
        """Le téléphone ouvre l'URL du QR ; X (fixture) répond par une redirection vers la redirect_uri."""
        st, hdr, _ = self.phone(authorize_url)
        assert st == 302, st
        return hdr["location"]

    def login(self):
        st, _, body = self.phone(self.consent(self.connect()))
        assert st == 200, (st, body)
        return body

    def allow_api(self, n, mode=0o600, enabled=True):
        p = self.state / BUDGET_FILE
        if p.exists():
            p.unlink()
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
        os.write(fd, json.dumps({"version": 1, "api_enabled": enabled, "max_requests_per_utc_day": n}).encode())
        os.close(fd)
        os.chmod(p, mode)

    def stored(self):
        return json.loads((self.state / TOKENS_FILE).read_text())

    def callback_open(self):
        try:
            socket.create_connection(("127.0.0.1", self.cbport), 1).close()
            return True
        except OSError:
            return False


class Base(unittest.TestCase):
    bench_kw: dict = {}

    def setUp(self):
        self.b = Bench(**self.bench_kw)
        self.addCleanup(self.b.close)

    def assertNoSecretsLeaked(self):
        secrets_ = []
        if (self.b.state / TOKENS_FILE).exists():
            s = self.b.stored()
            secrets_ += [s["access_token"], s.get("refresh_token")]
        secrets_ += [c.get("code_verifier") for c in self.b.x.oauth.token_calls]
        secrets_ += [c.get("code") for c in self.b.x.oauth.token_calls]
        for sec in filter(None, secrets_):
            for body in self.b.tv_bodies:
                self.assertNotIn(sec.encode(), body)
            for line in self.b.logs:
                self.assertNotIn(sec, line)


# ===================================================================================================== PKCE / URL
class AuthorizeRequest(Base):
    def test_rfc7636_s256_vector(self):
        self.assertEqual(s256("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"), "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM")

    def test_authorize_url_is_official_s256_exact_redirect_minimal_scopes(self):
        url = self.b.connect()
        u = urllib.parse.urlsplit(url)
        self.assertEqual((u.scheme, u.hostname, u.path), ("https", "x.com", "/i/oauth2/authorize"))
        q = urllib.parse.parse_qs(u.query, strict_parsing=True)
        self.assertEqual(set(q), {"response_type", "client_id", "redirect_uri", "scope", "state", "code_challenge",
                                  "code_challenge_method"})
        self.assertTrue(all(len(v) == 1 for v in q.values()))
        self.assertEqual(q["code_challenge_method"], ["S256"])
        self.assertEqual(q["redirect_uri"], [self.b.redirect])
        self.assertEqual(q["scope"], ["offline.access tweet.read users.read"])
        self.assertEqual(len(q["state"][0]), 43)
        self.assertEqual(len(q["code_challenge"][0]), 43)
        self.assertIn("%20", u.query)                  # espaces encodés comme dans la doc X
        # Deux demandes => state et défi différents ; la première est invalidée.
        url2 = self.b.connect()
        q2 = urllib.parse.parse_qs(urllib.parse.urlsplit(url2).query)
        self.assertNotEqual(q2["state"], q["state"])
        self.assertNotEqual(q2["code_challenge"], q["code_challenge"])
        st, _, _ = self.b.phone(self.b.consent(url))
        self.assertEqual(st, 400)                        # ancien state : refusé, sans échange
        self.assertEqual(self.b.x.oauth.token_calls, [])

    def test_optional_scopes_only_when_owner_enables_them(self):
        s = minimal_scopes(offline_access=False)
        self.assertEqual(s, {"tweet.read", "users.read"})
        s = minimal_scopes(bookmark_read=True, bookmark_write=True)
        self.assertEqual(s, {"tweet.read", "users.read", "offline.access", "bookmark.read", "bookmark.write"})
        with self.assertRaises(ValueError):
            OAuthSettings(CLIENT_ID, self.b.redirect, scopes=frozenset({"tweet.read", "users.read", "like.write"}))
        with self.assertRaises(ValueError):
            OAuthSettings(CLIENT_ID, self.b.redirect, scopes=frozenset({"tweet.read", "dm.read", "users.read"}))
        with self.assertRaises(ValueError):
            OAuthSettings(CLIENT_ID, self.b.redirect, scopes=frozenset({"users.read"}))

    def test_redirect_uri_must_be_https_dns_exact(self):
        bad = ["http://tv.example.net/cb", "https://192.168.2.50/cb", "https://[::1]/cb", "https://localhost/cb",
               "https://opentv.local/cb", "https://tv.example.net/cb?x=1", "https://tv.example.net/cb#f",
               "https://u:p@tv.example.net/cb", "https://tv.example.net//cb", "https://tv.example.net/a/../cb",
               "https://TV.example.net/cb", "x-opentv://cb", "https://tv.example.net"]
        for uri in bad:
            with self.subTest(uri=uri), self.assertRaises(ValueError):
                OAuthSettings(CLIENT_ID, uri)
        OAuthSettings(CLIENT_ID, "https://tv.example.net/x/oauth/callback")
        OAuthSettings(CLIENT_ID, "https://tv.example.net:8443/x/oauth/callback")


# ===================================================================================================== flux complet
class PhoneDelegatedLogin(Base):
    def test_full_flow_phone_consent_tokens_server_side_only(self):
        self.assertEqual(self.b.tv("GET", ACCOUNT_PATH)[1]["account"]["state"], "disconnected")
        self.assertFalse(self.b.callback_open())                       # fermé hors demande
        url = self.b.connect()
        self.assertTrue(self.b.callback_open())
        st, j = self.b.tv("GET", ACCOUNT_PATH)
        self.assertEqual(j["account"]["state"], "pending")
        self.assertEqual(j["account"]["authorizeUrl"], url)
        body = self.b.phone(self.b.consent(url))[2]
        self.assertIn("relié".encode(), body)
        self.assertNotIn(b"code", body.lower().replace(b"<!doctype", b""))
        # Un seul échange : grant authorization_code, verifier S256 vérifié par le faux X, client public.
        calls = self.b.x.oauth.token_calls
        self.assertEqual([c["grant_type"] for c in calls], ["authorization_code"])
        self.assertEqual(set(calls[0]), {"code", "grant_type", "redirect_uri", "code_verifier", "client_id"})
        self.assertEqual(calls[0]["redirect_uri"], self.b.redirect)
        st, j = self.b.tv("GET", ACCOUNT_PATH)
        self.assertEqual(j["account"], {"state": "connected", "scopes": ["offline.access", "tweet.read", "users.read"],
                                        "offline": True})
        # Jetons : fichier 0600 dans un répertoire 0700 hors dépôt, jamais renvoyés à la télé ni journalisés.
        st_ = os.stat(self.b.state / TOKENS_FILE)
        self.assertEqual(st_.st_mode & 0o777, 0o600)
        self.assertEqual(os.stat(self.b.state).st_mode & 0o777, 0o700)
        self.assertTrue(self.b.listener.wait_closed())
        self.assertFalse(self.b.callback_open())                       # refermé après usage
        self.assertNoSecretsLeaked()

    def test_feed_over_https_after_owner_authorizes_api(self):
        self.b.login()
        st, j = self.b.tv("GET", "/api/x/feed")
        self.assertEqual((st, j), (403, {"error": "api_disabled"}))   # connecté mais consommation non autorisée
        self.assertEqual(self.b.x.api_calls(), [])
        self.b.allow_api(10)
        st, j = self.b.tv("GET", "/api/x/feed")
        self.assertEqual(st, 200)
        self.assertEqual([p["id"] for p in j["posts"]][:2], [P1, P2])
        self.assertEqual(j["posts"][0]["videoUrl"], "https://video.twimg.com/hi.mp4")
        self.assertEqual(j["posts"][0]["liked"], None)                  # like.read non demandé : inconnu
        self.assertEqual(j["capabilities"], {"like": False, "bookmark": False})
        self.assertEqual([e[2] for e in self.b.x.api_calls()],
                         ["/2/users/me", f"/2/users/{lb.fake_x.ME}/timelines/reverse_chronological"])
        self.assertEqual(json.loads((self.b.state / USAGE_FILE).read_text())["requests"], 2)
        self.assertNoSecretsLeaked()

    def test_concurrent_duplicate_callbacks_exchange_once(self):
        loc = self.b.consent(self.b.connect())
        out = []
        ts = [threading.Thread(target=lambda: out.append(self.b.phone(loc)[0])) for _ in range(4)]
        [t.start() for t in ts]
        [t.join(10) for t in ts]
        self.assertEqual(sorted(out), [200, 410, 410, 410])
        self.assertEqual(len(self.b.x.oauth.token_calls), 1)


class ConfidentialClient(Base):
    bench_kw = {"secret": CLIENT_SECRET}

    def test_basic_auth_no_client_id_in_body(self):
        self.b.login()
        c = self.b.x.oauth.token_calls[0]
        self.assertNotIn("client_id", c)                 # Basic accepté par le faux X => en-tête correct
        self.assertEqual(self.b.tv("GET", ACCOUNT_PATH)[1]["account"]["state"], "connected")
        self.assertNotIn(CLIENT_SECRET, repr(self.b.settings))


# ===================================================================================================== refus
class CallbackRefusals(Base):
    def test_wrong_state_does_not_consume_then_real_callback_succeeds(self):
        loc = self.b.consent(self.b.connect())
        u = urllib.parse.urlsplit(loc)
        q = dict(urllib.parse.parse_qsl(u.query))
        forged = dict(q, state="A" * 43)
        st, _, _ = self.b.phone(urllib.parse.urlunsplit(u._replace(query=urllib.parse.urlencode(forged))))
        self.assertEqual(st, 400)
        self.assertEqual(self.b.x.oauth.token_calls, [])
        self.assertEqual(self.b.tv("GET", ACCOUNT_PATH)[1]["account"]["state"], "pending")
        self.assertEqual(self.b.phone(loc)[0], 200)

    def test_single_use_replay_refused(self):
        loc = self.b.consent(self.b.connect())
        self.assertEqual(self.b.phone(loc)[0], 200)
        self.b.listener.wait_closed()
        self.assertFalse(self.b.callback_open())
        # Même rouvert par une nouvelle demande, l'ancien callback reste refusé (state différent).
        self.b.tv("POST", DISCONNECT_PATH, {})
        self.b.connect()
        self.assertEqual(self.b.phone(loc)[0], 400)
        self.assertEqual(len(self.b.x.oauth.token_calls), 1)

    def test_exact_path_host_method_and_query(self):
        loc = self.b.consent(self.b.connect())
        u = urllib.parse.urlsplit(loc)
        base = f"https://{TV_HOST}:{self.b.cbport}"
        cases = [
            (base + u.path + "/?" + u.query, None, 404),
            (base + u.path.upper() + "?" + u.query, None, 404),
            (base + "/x/oauth/./callback?" + u.query, None, 404),
            (base + "/x/oauth/callback%2F?" + u.query, None, 404),
            (loc, {"Host": "evil.example"}, 421),
            (loc, {"Host": TV_HOST}, 421),                              # port omis : pas l'en-tête exact
            (loc + "&state=" + "B" * 43, None, 400),                   # state dupliqué
            (base + u.path + "?state=" + "B" * 43 + "&" + u.query, None, 400),   # dupliqué, le vrai en dernier
            (loc + "&extra=1", None, 400),
            (loc + "&code=again", None, 400),
            (base + u.path + "?state&code", None, 400),
        ]
        for url, hdr, want in cases:
            with self.subTest(url=url[:90], hdr=hdr):
                self.assertEqual(self.b.phone(url, hdr)[0], want)
        c = lb.pinned_conn_class(self.b.pins)(TV_HOST, self.b.cbport, context=self.b.cctx, timeout=5)
        c.request("POST", u.path + "?" + u.query, body=b"")
        self.assertEqual(c.getresponse().status, 405)
        c.close()
        self.assertEqual(self.b.x.oauth.token_calls, [])
        self.assertEqual(self.b.phone(loc)[0], 200)                    # rien de tout cela n'a consommé la demande

    def test_plain_http_on_callback_port_gets_no_http_answer(self):
        self.b.connect()
        s = socket.create_connection(("127.0.0.1", self.b.cbport), 3)
        s.sendall(b"GET /x/oauth/callback?state=x&code=y HTTP/1.0\r\nHost: x\r\n\r\n")
        s.settimeout(3)
        try:
            data = s.recv(100)
        except (ConnectionError, socket.timeout):
            data = b""
        s.close()
        self.assertFalse(data.startswith(b"HTTP/"))
        self.assertEqual(self.b.tv("GET", ACCOUNT_PATH)[1]["account"]["state"], "pending")

    def test_tls_name_mismatch_rejected_by_phone(self):
        url = self.b.connect()
        pins = dict(self.b.pins, **{"api.x.com": self.b.cbport})     # le listener ne présente que tv.opentv.test
        with self.assertRaises(ssl_error()):
            phone_get(f"https://api.x.com:{self.b.cbport}/x/oauth/callback", pins, self.b.cctx)
        self.assertTrue(url)

    def test_consent_denied_upstream(self):
        self.b.x.oauth.consent = "deny"
        st, _, body = self.b.phone(self.b.consent(self.b.connect()))
        self.assertEqual(st, 200)
        self.assertIn("refusée".encode(), body)
        self.assertEqual(self.b.x.oauth.token_calls, [])
        self.assertEqual(self.b.tv("GET", ACCOUNT_PATH)[1]["account"], {"state": "disconnected", "reason": "denied"})
        self.assertFalse(os.path.exists(self.b.state / TOKENS_FILE))
        self.assertTrue(self.b.listener.wait_closed())
        self.assertFalse(self.b.callback_open())

    def test_insufficient_scope_granted_nothing_kept_and_revoked(self):
        self.b.x.oauth.grant_scopes = {"tweet.read", "offline.access"}
        st, _, _ = self.b.phone(self.b.consent(self.b.connect()))
        self.assertEqual(st, 403)
        self.assertFalse(os.path.exists(self.b.state / TOKENS_FILE))
        self.assertEqual(len(self.b.x.oauth.revoked), 2)               # refresh + access révoqués
        self.assertEqual(self.b.x.oauth.refresh, {})
        self.assertEqual(self.b.tv("GET", ACCOUNT_PATH)[1]["account"]["reason"], "insufficient_scope")

    def test_cancel_closes_and_refuses_callback(self):
        loc = self.b.consent(self.b.connect())
        st, j = self.b.tv("POST", CANCEL_PATH, {})
        self.assertEqual(j["account"], {"state": "disconnected", "reason": "cancelled"})
        self.assertTrue(self.b.listener.wait_closed())
        self.assertFalse(self.b.callback_open())
        with self.assertRaises(OSError):
            self.b.phone(loc)
        self.assertEqual(self.b.x.oauth.token_calls, [])


class Expiry(Base):
    def test_pending_expires_callback_refused_without_exchange(self):
        loc = self.b.consent(self.b.connect())
        self.b.mono.t += 600
        st, _, _ = self.b.phone(loc)
        self.assertEqual(st, 410)
        self.assertEqual(self.b.x.oauth.token_calls, [])
        self.assertEqual(self.b.tv("GET", ACCOUNT_PATH)[1]["account"], {"state": "disconnected", "reason": "expired"})
        self.assertTrue(self.b.listener.wait_closed())
        self.assertFalse(self.b.callback_open())

    def test_status_poll_after_ttl_closes_listener(self):
        self.b.connect()
        self.b.mono.t += 599
        self.assertEqual(self.b.tv("GET", ACCOUNT_PATH)[1]["account"]["expiresIn"], 1)
        self.b.mono.t += 1
        self.assertEqual(self.b.tv("GET", ACCOUNT_PATH)[1]["account"]["state"], "disconnected")
        self.assertTrue(self.b.listener.wait_closed())
        self.assertFalse(self.b.callback_open())

    def test_code_older_than_30s_rejected_by_x_nothing_stored(self):
        loc = self.b.consent(self.b.connect())
        self.b.xclock.t += 31                                           # le code X expire en 30 s
        st, _, _ = self.b.phone(loc)
        self.assertEqual(st, 502)
        self.assertEqual(len(self.b.x.oauth.token_calls), 1)            # une tentative, aucune nouvelle
        self.assertFalse(os.path.exists(self.b.state / TOKENS_FILE))
        self.assertEqual(self.b.tv("GET", ACCOUNT_PATH)[1]["account"]["reason"], "failed")

    def test_refresh_rotates_and_invalid_grant_requires_reconnect(self):
        self.b.login()
        self.b.allow_api(50)
        first_rt = self.b.stored()["refresh_token"]
        self.assertEqual(self.b.tv("GET", "/api/x/feed")[0], 200)
        self.b.wall.t += 7200 - 200                                     # dans la marge de 5 min
        self.assertEqual(self.b.tv("GET", "/api/x/feed")[0], 200)
        self.assertEqual([c["grant_type"] for c in self.b.x.oauth.token_calls],
                         ["authorization_code", "refresh_token"])
        self.assertNotEqual(self.b.stored()["refresh_token"], first_rt)
        self.assertNotIn(first_rt, self.b.x.oauth.refresh)              # rotation côté X
        # Refresh révoqué côté X => reconnexion exigée, fichier supprimé, plus aucune requête API.
        self.b.x.oauth.refresh.clear()
        self.b.wall.t += 7200
        self.b.mono.t += 31
        n_api = len(self.b.x.api_calls())
        self.assertEqual(self.b.tv("GET", "/api/x/feed"), (401, {"error": "no_account"}))
        self.assertEqual(len(self.b.x.api_calls()), n_api)
        self.assertFalse(os.path.exists(self.b.state / TOKENS_FILE))
        self.assertEqual(self.b.tv("GET", ACCOUNT_PATH)[1]["account"],
                         {"state": "disconnected", "reason": "reconnect_required"})
        self.assertNoSecretsLeaked()

    def test_refresh_attempts_are_bounded(self):
        self.b.login()
        self.b.allow_api(50)
        self.b.wall.t += 7200
        self.b.x.oauth.token_fault = (503, {"error": "temporarily_unavailable"})
        self.assertEqual(self.b.tv("GET", "/api/x/feed")[0], 401)
        for _ in range(3):
            self.assertEqual(self.b.tv("GET", "/api/x/feed")[0], 401)
        self.assertEqual(len(self.b.x.oauth.token_calls), 2)            # code + UNE tentative de refresh
        self.assertTrue(os.path.exists(self.b.state / TOKENS_FILE))     # panne temporaire : on garde le refresh
        self.b.mono.t += 30
        self.assertEqual(self.b.tv("GET", "/api/x/feed")[0], 200)
        self.assertEqual(len(self.b.x.oauth.token_calls), 3)
        self.assertEqual(self.b.x.api_calls()[0][2], "/2/users/me")

    def test_access_token_without_offline_expires_to_reconnect(self):
        self.b.close()
        self.b = Bench(features={"offline_access": False})
        self.addCleanup(self.b.close)
        self.b.login()
        self.assertFalse(self.b.tv("GET", ACCOUNT_PATH)[1]["account"]["offline"])
        self.b.allow_api(5)
        self.assertIsNotNone(self.b.ctx.manager.token_source())
        self.b.wall.t += 7200
        self.assertIsNone(self.b.ctx.manager.token_source())             # mémoire seule, aucun réseau
        self.assertEqual([e[2] for e in self.b.x.log], ["/i/oauth2/authorize", "/2/oauth2/token"])  # rien d'autre
        self.assertEqual(self.b.tv("GET", "/api/x/feed")[0], 401)
        self.assertEqual(len(self.b.x.oauth.token_calls), 1)
        self.assertEqual(self.b.x.api_calls(), [])


# ===================================================================================================== déconnexion
class Disconnect(Base):
    def test_disconnect_deletes_locally_then_revokes(self):
        self.b.login()
        s = self.b.stored()
        st, j = self.b.tv("POST", DISCONNECT_PATH, {})
        self.assertEqual((st, j), (200, {"state": "disconnected", "remoteRevoked": True}))
        self.assertEqual(self.b.x.oauth.revoked, [s["refresh_token"], s["access_token"]])
        self.assertFalse(os.path.exists(self.b.state / TOKENS_FILE))
        self.b.allow_api(5)
        self.assertEqual(self.b.tv("GET", "/api/x/feed"), (401, {"error": "no_account"}))
        self.assertEqual(self.b.x.api_calls(), [])

    def test_disconnect_when_x_unreachable_still_deletes(self):
        self.b.login()
        self.b.x.close()
        st, j = self.b.tv("POST", DISCONNECT_PATH, {})
        self.assertEqual(j, {"state": "disconnected", "remoteRevoked": False})
        self.assertFalse(os.path.exists(self.b.state / TOKENS_FILE))
        self.b.x = FakeXServer(PKI, self.b.xclock, callbacks={self.b.redirect})   # pour close()

    def test_restart_reloads_tokens_from_private_store(self):
        self.b.login()
        m2 = AccountManager(self.b.settings, TokenStore(self.b.state), OAuthTransport(self.b.transport),
                            monotonic=self.b.mono, wallclock=self.b.wall)
        self.assertEqual(m2.status()["state"], "connected")
        self.assertIsNotNone(m2.token_source())


# ===================================================================================================== budget / egress
class ApiConsumption(Base):
    def test_budget_absent_disabled_exhausted_and_daily_reset(self):
        self.b.login()
        self.assertEqual(self.b.tv("GET", ACCOUNT_PATH)[1]["api"],
                         {"enabled": False, "reason": "api_not_authorized_by_owner", "limit": 0, "used": 0,
                          "remaining": 0})
        self.b.allow_api(3, mode=0o644)                                   # autorisation non privée : ignorée
        self.assertEqual(self.b.tv("GET", "/api/x/feed")[0], 403)
        self.b.allow_api(3, enabled=False)
        self.assertEqual(self.b.tv("GET", "/api/x/feed")[0], 403)
        self.assertEqual(self.b.x.api_calls(), [])
        self.b.allow_api(3)
        self.assertEqual(self.b.tv("GET", "/api/x/feed")[0], 200)          # me + timeline = 2
        self.assertEqual(self.b.tv("GET", "/api/x/feed")[0], 200)          # timeline = 3
        self.assertEqual(self.b.tv("GET", "/api/x/feed"), (429, {"error": "api_budget_exhausted"}))
        self.assertEqual(len(self.b.x.api_calls()), 3)
        self.assertEqual(ApiBudget(self.b.state, wallclock=self.b.wall).status()["used"], 3)   # persisté
        self.b.wall.t += 86400                                             # jour UTC suivant (jeton rafraîchi)
        self.assertEqual(self.b.tv("GET", "/api/x/feed")[0], 200)          # nouveau jeton => me + timeline
        os.unlink(self.b.state / BUDGET_FILE)                              # retrait immédiat
        self.assertEqual(self.b.tv("GET", "/api/x/feed")[0], 403)
        self.assertEqual(len(self.b.x.api_calls()), 5)
        self.assertEqual(json.loads((self.b.state / USAGE_FILE).read_text())["requests"], 2)

    def test_cap_enforced_inside_transport_mid_feed(self):
        self.b.login()
        self.b.allow_api(1)                                                # précontrôle OK (1 restante)…
        self.assertEqual(self.b.tv("GET", "/api/x/feed"), (502, {"error": "feed_unavailable"}))
        self.assertEqual([e[2] for e in self.b.x.api_calls()], ["/2/users/me"])   # …le transport coupe la 2e
        b = ApiBudget(self.b.state, wallclock=self.b.wall)
        self.assertEqual(b.status()["remaining"], 0)
        self.assertFalse(b.take())

    def test_transport_allowlists_refuse_before_network(self):
        budget = ApiBudget(self.b.state, wallclock=self.b.wall)
        self.b.allow_api(100)
        bt = BudgetedTransport(self.b.transport, budget)
        ot = OAuthTransport(self.b.transport)
        refused = [
            (bt, HttpRequest("GET", "https://api.x.com/2/tweets/search/recent?query=a")),
            (bt, HttpRequest("POST", "https://api.x.com/2/tweets", body=b"{}")),
            (bt, HttpRequest("GET", "https://api.x.com/2/users/me/../me")),
            (bt, HttpRequest("POST", "https://api.x.com/2/oauth2/token")),
            (bt, HttpRequest("GET", "https://x.com/2/users/me")),
            (bt, HttpRequest("GET", "http://api.x.com/2/users/me")),
            (bt, HttpRequest("GET", "https://api.x.com:8443/2/users/me")),
            (ot, HttpRequest("GET", "https://api.x.com/2/users/me")),
            (ot, HttpRequest("POST", "https://api.x.com/2/oauth2/token", (("Authorization", "Bearer t"),))),
            (ot, HttpRequest("POST", "https://api.x.com/2/oauth2/invalidate_token")),
        ]
        for t, req in refused:
            with self.subTest(req=repr(req)), self.assertRaises(TransportError):
                t(req)
        self.assertEqual(self.b.x.log, [])
        self.assertEqual(budget.status()["used"], 0)

    def test_bookmark_action_through_https_chain_and_budget_precheck(self):
        self.b.close()
        self.b = Bench(features={"bookmark_read": True, "bookmark_write": True})
        self.addCleanup(self.b.close)
        self.b.login()
        self.b.allow_api(6)
        st, j = self.b.tv("GET", "/api/x/feed")                            # me, timeline, bookmarks = 3
        self.assertEqual(j["capabilities"], {"like": False, "bookmark": True})
        self.assertEqual(j["posts"][0]["bookmarked"], False)
        st, j = self.b.tv("POST", "/api/x/action", {"postId": P1, "kind": "bookmark", "desired": True})
        self.assertEqual(j, {"status": "confirmed", "value": True})        # POST + relecture = 5
        self.assertEqual(self.b.x.fakex.bookmarks[lb.fake_x.ME][0], P1)
        before = len(self.b.x.api_calls())
        st, j = self.b.tv("POST", "/api/x/action", {"postId": P2, "kind": "bookmark", "desired": False})
        self.assertEqual(j, {"status": "denied"})                          # 1 restante < 2 : rien n'est envoyé
        self.assertEqual(len(self.b.x.api_calls()), before)
        self.assertEqual(len(self.b.x.fakex.mutations()), 1)              # la seule mutation confirmée
        st, j = self.b.tv("POST", "/api/x/action", {"postId": P1, "kind": "like", "desired": True})
        self.assertEqual(j, {"status": "denied"})


# ===================================================================================================== routes télé
class TvRoutes(Base):
    def test_guards_on_account_routes(self):
        self.assertEqual(self.b.tv("POST", CONNECT_PATH, {}, origin=False)[0], 403)
        self.assertEqual(self.b.tv("POST", CONNECT_PATH, {}, headers={"Origin": "http://evil.example"})[0], 403)
        self.assertEqual(self.b.tv("POST", CONNECT_PATH, {}, headers={"Sec-Fetch-Site": "cross-site"})[0], 403)
        self.assertEqual(self.b.tv("POST", CONNECT_PATH, {}, headers={"Host": f"evil.example:{self.b.tvport}"})[0],
                         421)
        self.assertEqual(self.b.tv("POST", CONNECT_PATH, {"go": 1})[0], 400)
        self.assertEqual(self.b.tv("POST", CONNECT_PATH, b"{}", headers={"Content-Type": "text/plain"})[0], 415)
        self.assertEqual(self.b.tv("GET", CONNECT_PATH)[0], 405)
        self.assertEqual(self.b.tv("GET", ACCOUNT_PATH + "?x=1")[0], 400)
        self.assertEqual(self.b.tv("GET", ACCOUNT_PATH)[1]["account"]["state"], "disconnected")
        self.assertFalse(self.b.callback_open())

    def test_connect_while_connected_conflicts(self):
        self.b.login()
        self.assertEqual(self.b.tv("POST", CONNECT_PATH, {}), (409, {"error": "already_connected"}))

    def test_callback_port_unavailable(self):
        blocker = socket.socket()
        blocker.bind(("127.0.0.1", self.b.cbport))
        blocker.listen(1)
        self.addCleanup(blocker.close)
        self.assertEqual(self.b.tv("POST", CONNECT_PATH, {}), (503, {"error": "callback_unavailable"}))
        self.assertEqual(self.b.tv("GET", ACCOUNT_PATH)[1]["account"]["state"], "disconnected")

    def test_status_shape_never_carries_secrets(self):
        self.b.connect()
        acct = self.b.tv("GET", ACCOUNT_PATH)[1]["account"]
        self.assertEqual(set(acct), {"state", "authorizeUrl", "expiresIn", "scopes"})
        self.b.phone(self.b.consent(acct["authorizeUrl"]))
        self.assertNoSecretsLeaked()


# ===================================================================================================== stockage / config
class Storage(unittest.TestCase):
    def private_dir(self):
        d = pathlib.Path(tempfile.mkdtemp(prefix="xtv-st-"))
        self.addCleanup(lambda: [p.unlink() for p in d.iterdir()] and None)
        return d

    def test_store_refuses_repo_wide_perms_symlink(self):
        repo = pathlib.Path(tempfile.mkdtemp(prefix="xtv-repo-"))
        (repo / ".git").mkdir()
        (repo / "state").mkdir(mode=0o700)
        with self.assertRaises(InsecurePath):
            TokenStore(repo / "state")
        here = pathlib.Path(__file__).resolve().parent
        if git_root(here) is not None:                                     # dans le dépôt réel (pas en copie)
            with self.assertRaises(InsecurePath):
                TokenStore(here)
        d = self.private_dir()
        os.chmod(d, 0o755)
        with self.assertRaises(InsecurePath):
            TokenStore(d)
        os.chmod(d, 0o700)
        st = TokenStore(d)
        (d / TOKENS_FILE).write_text('{"version":1,"access_token":"a","expires_at":1,"scope":"tweet.read users.read"}')
        os.chmod(d / TOKENS_FILE, 0o644)
        with self.assertRaises(StoreError):
            st.load()
        os.unlink(d / TOKENS_FILE)
        target = d / "elsewhere.json"
        target.write_text("{}")
        os.chmod(target, 0o600)
        os.symlink(target, d / TOKENS_FILE)
        with self.assertRaises(StoreError):
            st.load()

    def test_owner_config_loader(self):
        d = self.private_dir()
        cfg = {"version": 1, "client_id": CLIENT_ID, "redirect_uri": "https://tv.example.net/x/oauth/callback",
               "callback_bind": "192.168.2.50", "callback_port": 8443, "tls_cert_file": str(d / "c.pem"),
               "tls_key_file": str(d / "k.pem"), "state_dir": str(d), "features": {"offline_access": True}}
        p = d / "x-account.json"
        p.write_text(json.dumps(cfg))
        os.chmod(p, 0o600)
        c = account_host.load_owner_config(p)
        self.assertEqual(c["settings"].scopes, {"tweet.read", "users.read", "offline.access"})
        self.assertFalse(c["settings"].confidential)
        for bad in ({"features": {"like_write": True}}, {"extra": 1}, {"version": 2}, {"callback_port": "443"},
                    {"redirect_uri": "http://tv.example.net/cb"}):
            p.unlink()
            p.write_text(json.dumps(dict(cfg, **bad)))
            os.chmod(p, 0o600)
            with self.subTest(bad=bad), self.assertRaises((ValueError, KeyError)):
                account_host.load_owner_config(p)
        os.chmod(p, 0o644)
        with self.assertRaises(InsecurePath):
            account_host.load_owner_config(p)
        self.assertEqual(account_host.main(["--config", str(pathlib.Path(__file__).parent / "x-account.json")]), 2)

    def test_callback_network_predicates(self):
        for ok in ("127.0.0.1", "192.168.2.10", "10.1.2.3", "172.16.0.9", "::1", "fe80::1", "::ffff:192.168.1.2"):
            self.assertTrue(source_allowed(ok), ok)
        for bad in ("8.8.8.8", "1.1.1.1", "2001:4860::1", "::ffff:8.8.8.8", "nom"):
            self.assertFalse(source_allowed(bad), bad)
        for bad in ("0.0.0.0", "::", "8.8.8.8", "localhost"):
            with self.assertRaises(ValueError):
                bind_address(bad)
        bind_address("192.168.2.50")

    def test_listener_requires_tls_context(self):
        s = OAuthSettings(CLIENT_ID, "https://tv.example.net/cb")
        lst = CallbackListener("127.0.0.1", 0, lambda: None, s)
        lst.attach(object())
        with self.assertRaises(TypeError):
            lst.open()
        self.assertFalse(lst.is_open)


def ssl_error():
    import ssl
    return (ssl.SSLError, ssl.CertificateError)


if __name__ == "__main__":
    unittest.main()
