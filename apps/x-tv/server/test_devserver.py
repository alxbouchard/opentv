"""Serveur de dev X TV — tests de bout en bout HERMÉTIQUES.

Chaîne réellement traversée : client HTTP (http.client, 127.0.0.1) -> devserver (gardes) -> AccountGateway
(../gateway.py) -> XOfficialProvider (../provider/x_official, code réel) -> FakeX (faux serveur X API en mémoire,
../provider/tests/fake_x.py). ID de publication SYNTHÉTIQUE au format réel (19 chiffres).

Ce que ces tests prouvent : les gardes HTTP, le câblage gateway/adaptateur, l'absence de mutation sans capacité,
l'absence de rejeu, et la confirmation par une lecture indépendante DU FAUX SERVEUR.
Ce qu'ils NE prouvent PAS : l'accès au compte réel, la facturation réelle, ni la persistance côté X (aucun appel à
api.x.com ; toute connexion hors boucle locale fait échouer la suite).

Lancer depuis apps/x-tv/server : python3 -I -m unittest discover -s . -t .
"""
import ast
import contextlib
import http.client
import io
import ipaddress
import json
import os
import pathlib
import re
import socket
import sys
import tempfile
import threading
import unittest

import devserver  # insère apps/x-tv et apps/x-tv/provider dans sys.path
from devserver import ACTION_PATH, ASSETS, FEED_PATH, build_server, loopback_literal
from tests.fake_x import ALL_SCOPES, ME, TOKEN, FakeX, problem
from x_official import Credential, ProviderConfig, XOfficialProvider

P1, P2, P3, P4 = ("1900000000000000001", "1900000000000000002", "1900000000000000003", "1900000000000000004")
UNSEEN = "1900000000000000099"
WRITE_OK = ProviderConfig(enable_bookmark_write=True)
WEB = pathlib.Path(devserver.__file__).resolve().parents[1] / "web"

# ----------------------------------------------------------------------------- garde réseau
_real_connect = socket.socket.connect
_real_connect_ex = socket.socket.connect_ex
OUTBOUND = []


def _loopback_only(addr):
    host = addr[0] if isinstance(addr, tuple) else addr
    try:
        ok = ipaddress.ip_address(host).is_loopback
    except ValueError:
        ok = False
    if not ok:
        OUTBOUND.append(host)
        raise PermissionError("connexion hors boucle locale interdite pendant les tests")


def _guarded_connect(self, addr):
    _loopback_only(addr)
    return _real_connect(self, addr)


def _guarded_connect_ex(self, addr):
    _loopback_only(addr)
    return _real_connect_ex(self, addr)


def setUpModule():
    socket.socket.connect = _guarded_connect
    socket.socket.connect_ex = _guarded_connect_ex


def tearDownModule():
    socket.socket.connect = _real_connect
    socket.socket.connect_ex = _real_connect_ex
    assert not OUTBOUND, OUTBOUND


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


# ----------------------------------------------------------------------------- base
class Base(unittest.TestCase):
    def setUp(self):
        self.servers = []
        self.logs = []

    def tearDown(self):
        for s, t in self.servers:
            s.shutdown()
            s.server_close()
            t.join(5)

    def serve(self, provider=None, **kw):
        kw.setdefault("feed_min_interval_s", 0)
        kw.setdefault("actions_per_minute", 0)
        kw.setdefault("log", self.logs.append)
        srv = build_server(provider=provider, **kw)
        t = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        t.start()
        self.servers.append((srv, t))
        return srv

    def start(self, config=WRITE_OK, scopes=ALL_SCOPES, fake=None, **kw):
        """Compte synthétique : vrai adaptateur + faux transport ; espions sur gateway et adaptateur."""
        self.fake = fake or FakeX()
        self.cred = {"token": TOKEN, "scopes": frozenset(scopes)}
        self.provider = XOfficialProvider(self.fake, lambda: Credential(self.cred["token"], self.cred["scopes"]),
                                          config)
        self.provider_calls = []
        real_set = self.provider.set_action

        def spy_set(*a):
            self.provider_calls.append(a)
            return real_set(*a)
        self.provider.set_action = spy_set
        self.srv = self.serve(self.provider, **kw)
        self.gateway_calls = []
        real_action = self.srv.account.gateway.action

        def spy_action(body):
            self.gateway_calls.append(body)
            return real_action(body)
        self.srv.account.gateway.action = spy_action
        return self.srv

    # Requête brute : chaque en-tête est contrôlé (None = absent).
    def raw(self, method, path, headers=None, body=None, srv=None, host=None):
        srv = srv or self.srv
        c = http.client.HTTPConnection("127.0.0.1", srv.port, timeout=5)
        try:
            c.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
            hdrs = {"Host": host if host is not None else f"127.0.0.1:{srv.port}"}
            hdrs.update(headers or {})
            if body is not None and "Content-Length" not in hdrs:
                hdrs["Content-Length"] = str(len(body))
            for k, v in hdrs.items():
                if v is not None:
                    for one in (v if isinstance(v, list) else [v]):
                        c.putheader(k, one)
            c.endheaders(body)
            r = c.getresponse()
            data = r.read()
            return r.status, {k.lower(): v for k, v in r.getheaders()}, data
        finally:
            c.close()

    def feed(self, srv=None, **headers):
        h = {"Accept": "application/json", "Sec-Fetch-Site": "same-origin", "Sec-Fetch-Mode": "cors",
             "Sec-Fetch-Dest": "empty"}
        h.update(headers)
        code, hdrs, data = self.raw("GET", FEED_PATH, h, srv=srv)
        return code, json.loads(data)

    def post(self, body, srv=None, raw_body=None, **headers):
        srv = srv or self.srv
        h = {"Origin": f"http://127.0.0.1:{srv.port}", "Content-Type": "application/json",
             "Accept": "application/json", "Sec-Fetch-Site": "same-origin", "Sec-Fetch-Mode": "cors",
             "Sec-Fetch-Dest": "empty"}
        h.update(headers)
        payload = raw_body if raw_body is not None else json.dumps(body).encode()
        code, hdrs, data = self.raw("POST", ACTION_PATH, h, payload, srv=srv)
        return code, json.loads(data)

    def act(self, post_id, kind, desired, **headers):
        return self.post({"postId": post_id, "kind": kind, "desired": desired}, **headers)

    def post_state(self, posts, pid):
        return next(p for p in posts if p["id"] == pid)

    def assertNoMutation(self):
        self.assertEqual(self.fake.mutations(), [])
        self.assertEqual(self.gateway_calls, [])
        self.assertEqual(self.provider_calls, [])


# ----------------------------------------------------------------------------- compte absent
class NoAccount(Base):
    def test_default_server_has_no_account_and_answers_401_without_feed(self):
        srv = self.srv = self.serve()
        self.assertIsNone(srv.account.provider)
        self.assertIsNone(srv.account.gateway.provider)
        code, body = self.feed()
        self.assertEqual(code, 401)
        self.assertEqual(body, {"error": "no_account"})
        code, body = self.act(P1, "bookmark", True)
        self.assertEqual((code, body), (401, {"status": "denied"}))

    def test_provider_without_credential_is_401_and_sends_nothing(self):
        fake = FakeX()
        p = XOfficialProvider(fake, lambda: None, WRITE_OK)
        self.srv = self.serve(p)
        code, body = self.feed()
        self.assertEqual((code, body), (401, {"error": "no_account"}))
        self.assertEqual(fake.requests, [])
        self.assertEqual(self.act(P1, "bookmark", True), (200, {"status": "denied"}))
        self.assertEqual(fake.requests, [])

    def test_revoked_token_is_401_no_feed(self):
        self.start()
        self.cred["token"] = "tok-FAKE-revoked-000000000000"
        code, body = self.feed()
        self.assertEqual((code, body), (401, {"error": "no_account"}))
        self.assertNotIn("posts", body)
        self.assertNoMutation()

    def test_error_mapping_defense_in_depth(self):
        # Le gateway lève PermissionError sans fournisseur : 401 même si la garde `connected` disparaissait.
        from x_official import ProviderError
        fe = devserver._feed_error
        self.assertEqual(fe(PermissionError("Compte X non connecté")), (401, "no_account"))
        self.assertEqual(fe(ProviderError("no_credential")), (401, "no_account"))
        self.assertEqual(fe(ProviderError("identity_http_error", 401)), (401, "no_account"))
        self.assertEqual(fe(ProviderError("missing_scope:users.read")), (403, "not_authorized"))
        self.assertEqual(fe(ProviderError("feed_http_error", 429)), (503, "rate_limited"))
        self.assertEqual(fe(ProviderError("feed_http_error", 500)), (502, "feed_unavailable"))
        self.assertEqual(fe(ValueError("Identité de publication ambiguë")), (502, "feed_unavailable"))

    def test_feed_failure_never_invents_posts_and_disarms_actions(self):
        self.start()
        self.assertEqual(self.feed()[0], 200)
        self.fake.fault("GET", r"/timelines/", problem(503, "service-unavailable"))
        code, body = self.feed()
        self.assertEqual((code, body), (502, {"error": "feed_unavailable"}))
        self.assertEqual(self.act(P1, "bookmark", True), (200, {"status": "denied"}))
        self.assertNoMutation()


# ----------------------------------------------------------------------------- flux réel synthétique
class Flow(Base):
    def test_feed_shape_and_capabilities(self):
        self.start()
        code, body = self.feed()
        self.assertEqual(code, 200)
        self.assertEqual(set(body), {"posts", "capabilities"})
        self.assertEqual(body["capabilities"], {"like": False, "bookmark": True})
        p1 = self.post_state(body["posts"], P1)
        self.assertEqual(set(p1), {"id", "author", "text", "liked", "bookmarked", "videoUrl",
                                   "createdAt", "photoUrl", "likeTarget"})
        self.assertEqual(p1["likeTarget"], P1)
        self.assertIs(p1["bookmarked"], False)
        self.assertIs(self.post_state(body["posts"], P2)["bookmarked"], True)
        self.assertEqual(p1["videoUrl"], "https://video.twimg.com/hi.mp4")
        self.assertEqual(self.fake.mutations(), [])

    def test_positive_bookmark_confirmed_and_independently_confirmed(self):
        self.start()
        self.feed()
        code, body = self.act(P1, "bookmark", True)
        self.assertEqual((code, body), (200, {"status": "confirmed", "value": True}))
        # Exactement une mutation, vers le compte de /users/me, pour l'ID synthétique demandé.
        muts = self.fake.mutations()
        self.assertEqual(len(muts), 1)
        self.assertEqual(muts[0].method, "POST")
        self.assertTrue(muts[0].url.endswith(f"/2/users/{ME}/bookmarks"))
        self.assertEqual(json.loads(muts[0].body), {"tweet_id": P1})
        self.assertEqual(self.provider_calls, [(P1, "bookmark", True)])
        # Confirmation indépendante : un AUTRE client (nouvel adaptateur, nouveau gateway, nouveau serveur, sans
        # cache d'identité) relit l'état du faux compte par HTTP.
        other = XOfficialProvider(self.fake, lambda: Credential(TOKEN, frozenset(ALL_SCOPES)), WRITE_OK)
        srv2 = self.serve(other)
        code, body2 = self.feed(srv=srv2)
        self.assertEqual(code, 200)
        self.assertIs(self.post_state(body2["posts"], P1)["bookmarked"], True)
        self.assertEqual(self.fake.bookmarks[ME][0], P1)
        self.assertEqual(len(self.fake.mutations()), 1)  # la relecture n'a rien écrit

    def test_like_with_declared_entitlement_goes_through_the_same_chain(self):
        fake = FakeX()
        fake.like_write_allowed = True
        self.start(config=ProviderConfig(enable_like_write=True, like_write_entitled=True), fake=fake)
        code, body = self.feed()
        self.assertEqual(body["capabilities"], {"like": True, "bookmark": False})
        self.assertEqual(self.act(P1, "like", True), (200, {"status": "confirmed", "value": True}))
        self.assertEqual([r.method for r in fake.mutations()], ["POST"])
        self.assertEqual(self.act(P3, "like", False), (200, {"status": "confirmed", "value": False}))
        self.assertEqual([r.method for r in fake.mutations()], ["POST", "DELETE"])

    def test_refresh_then_reverse_and_stale_replay(self):
        self.start()
        self.feed()
        self.assertEqual(self.act(P1, "bookmark", True)[1]["status"], "confirmed")
        _, body = self.feed()  # actualiser : l'état vient de la relecture du compte
        self.assertIs(self.post_state(body["posts"], P1)["bookmarked"], True)
        # rejeu de la même intention après actualisation : refusé sans requête
        self.assertEqual(self.act(P1, "bookmark", True), (200, {"status": "denied"}))
        self.assertEqual(len(self.fake.mutations()), 1)
        # intention inverse, cohérente avec l'état relu : une seule mutation DELETE
        self.assertEqual(self.act(P1, "bookmark", False), (200, {"status": "confirmed", "value": False}))
        self.assertEqual([r.method for r in self.fake.mutations()], ["POST", "DELETE"])


# ----------------------------------------------------------------------------- capacités / inconnus / refus
class Refusals(Base):
    def test_missing_capability_is_not_actionable_zero_mutation(self):
        self.start(config=ProviderConfig())  # défauts : aucune écriture
        _, body = self.feed()
        self.assertEqual(body["capabilities"], {"like": False, "bookmark": False})
        for kind, pid, desired in (("like", P1, True), ("bookmark", P1, True), ("like", P3, False)):
            self.assertEqual(self.act(pid, kind, desired), (200, {"status": "denied"}))
        self.assertNoMutation()

    def test_like_disabled_by_default_even_when_bookmark_enabled(self):
        self.start()
        _, body = self.feed()
        self.assertIs(self.post_state(body["posts"], P1)["liked"], False)  # lu, mais non actionnable
        self.assertEqual(self.act(P1, "like", True), (200, {"status": "denied"}))
        self.assertNoMutation()

    def test_capability_must_hold_at_feed_time_and_now(self):
        # Annoncée absente au fil puis apparue : refusé (le client a montré « non actionnable »).
        self.start(scopes=ALL_SCOPES - {"bookmark.write"})
        _, body = self.feed()
        self.assertIs(body["capabilities"]["bookmark"], False)
        self.cred["scopes"] = frozenset(ALL_SCOPES)
        self.assertEqual(self.act(P1, "bookmark", True), (200, {"status": "denied"}))
        self.assertNoMutation()

    def test_capability_withdrawn_after_feed_is_refused(self):
        self.start()
        _, body = self.feed()
        self.assertIs(body["capabilities"]["bookmark"], True)
        self.cred["scopes"] = frozenset(ALL_SCOPES - {"bookmark.write"})
        self.assertEqual(self.act(P1, "bookmark", True), (200, {"status": "denied"}))
        self.assertNoMutation()

    def test_action_before_any_feed_is_refused(self):
        self.start()
        self.assertEqual(self.act(P1, "bookmark", True), (200, {"status": "denied"}))
        self.assertNoMutation()

    def test_unknown_targets_and_states(self):
        self.start(fake=self._fake_partial_bookmarks())
        _, body = self.feed()
        self.assertIsNone(self.post_state(body["posts"], P1)["bookmarked"])  # fenêtre partielle => inconnu
        cases = [
            {"postId": UNSEEN, "kind": "bookmark", "desired": True},          # absent du fil
            {"postId": P1, "kind": "bookmark", "desired": True},              # état inconnu
            {"postId": P2, "kind": "bookmark", "desired": True},              # déjà dans cet état
            {"postId": P2, "kind": "retweet", "desired": True},               # type inconnu
            {"postId": P2, "kind": "bookmark", "desired": 0},                 # booléen strict
            {"postId": P2, "kind": "bookmark", "desired": False, "x": 1},     # clé en trop
            {"postId": int(P2), "kind": "bookmark", "desired": False},        # ID non chaîne
        ]
        for c in cases:
            self.assertEqual(self.post(c), (200, {"status": "denied"}), c)
        self.assertEqual(self.post(["x"]), (200, {"status": "denied"}))
        self.assertEqual(self.fake.mutations(), [])
        self.assertEqual(self.provider_calls, [])

    @staticmethod
    def _fake_partial_bookmarks():
        fake = FakeX()
        # 101 signets : la fenêtre de 100 n'est pas complète => état inconnu pour les absents.
        extra = [str(1800000000000000000 + i) for i in range(101)]
        for i in extra:
            fake.posts[i] = {"id": i, "author_id": "2000000000000000001", "text": "x"}
        fake.bookmarks[ME] = [P2] + extra
        return fake

    def test_x_refusal_is_denied_and_not_retried(self):
        self.start()
        self.feed()
        self.fake.fault("POST", r"/bookmarks$", problem(403, "client-forbidden"))
        self.assertEqual(self.act(P1, "bookmark", True), (200, {"status": "denied"}))
        self.assertEqual(self.act(P1, "bookmark", True), (200, {"status": "denied"}))
        self.assertEqual(len(self.provider_calls), 1)
        self.assertEqual(len(self.fake.mutations()), 1)

    def test_lost_response_is_unknown_never_replayed_until_refresh(self):
        self.start()
        self.feed()
        self.fake.fault("POST", r"/bookmarks$", "timeout_after")  # appliqué côté faux serveur, réponse perdue
        self.assertEqual(self.act(P1, "bookmark", True), (200, {"status": "unknown"}))
        self.assertEqual(self.act(P1, "bookmark", True), (200, {"status": "denied"}))
        self.assertEqual(len(self.fake.mutations()), 1)
        _, body = self.feed()
        self.assertIs(self.post_state(body["posts"], P1)["bookmarked"], True)  # la vérité vient de la relecture
        self.assertEqual(self.act(P1, "bookmark", True), (200, {"status": "denied"}))
        self.assertEqual(len(self.fake.mutations()), 1)


# ----------------------------------------------------------------------------- double OK
class DoubleOk(Base):
    def test_sequential_double_ok_sends_one_mutation(self):
        self.start()
        self.feed()
        self.assertEqual(self.act(P1, "bookmark", True), (200, {"status": "confirmed", "value": True}))
        self.assertEqual(self.act(P1, "bookmark", True), (200, {"status": "denied"}))
        self.assertEqual(len(self.fake.mutations()), 1)

    def test_concurrent_double_ok_sends_one_mutation(self):
        self.start()
        self.feed()
        gate = threading.Event()
        real = self.fake.__call__
        inner = self.fake

        class Slow:
            def __call__(self_, req):
                if req.method == "POST":
                    gate.wait(2)
                return real(req)
        self.provider._transport = Slow()  # même FakeX, mutation ralentie pour forcer le chevauchement
        results = []
        ts = [threading.Thread(target=lambda: results.append(self.act(P1, "bookmark", True))) for _ in range(2)]
        for t in ts:
            t.start()
        threading.Timer(0.3, gate.set).start()
        for t in ts:
            t.join(10)
        statuses = sorted(r[1]["status"] for r in results)
        self.assertEqual(statuses, ["confirmed", "denied"])
        self.assertEqual(len(inner.mutations()), 1)


# ----------------------------------------------------------------------------- CSRF / Origin / Host
class CrossSite(Base):
    def setUp(self):
        super().setUp()
        self.start()
        self.feed()

    def expect_refused(self, code, **headers):
        got, body = self.act(P1, "bookmark", True, **headers)
        self.assertEqual(got, code, headers)
        self.assertNotIn("value", body)

    def tearDown(self):
        self.assertNoMutation()
        super().tearDown()

    def test_origin_required_and_exact(self):
        port = self.srv.port
        self.expect_refused(403, Origin=None)
        for o in ("null", "http://evil.example", f"http://127.0.0.1:{port + 1}", f"https://127.0.0.1:{port}",
                  f"http://localhost:{port}", f"http://127.0.0.1:{port}/", f"http://127.0.0.1.evil:{port}"):
            self.expect_refused(403, Origin=o)
        self.expect_refused(403, Origin=[f"http://127.0.0.1:{port}", f"http://127.0.0.1:{port}"])

    def test_fetch_metadata(self):
        for site in ("cross-site", "same-site", "none"):
            self.expect_refused(403, **{"Sec-Fetch-Site": site})
        for dest in ("document", "iframe", "image", "script"):
            self.expect_refused(403, **{"Sec-Fetch-Dest": dest})

    def test_simple_form_content_types_refused(self):
        for ct in ("text/plain", "application/x-www-form-urlencoded", "multipart/form-data; boundary=x", None,
                   "application/json-patch+json"):
            self.expect_refused(415, **{"Content-Type": ct})

    def test_no_cors_preflight_and_no_cors_headers(self):
        code, hdrs, _ = self.raw("OPTIONS", ACTION_PATH, {
            "Origin": "http://evil.example", "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type"})
        self.assertEqual(code, 405)
        self.assertFalse(any(k.startswith("access-control-") for k in hdrs))
        for method in ("PUT", "DELETE", "PATCH"):
            self.assertEqual(self.raw(method, ACTION_PATH, {"Content-Length": "0"})[0], 405)
        self.assertEqual(self.raw("GET", ACTION_PATH)[0], 405)

    def test_host_rebinding_refused_on_every_route(self):
        port = self.srv.port
        for host in ("evil.example", f"evil.example:{port}", f"127.0.0.1:{port + 1}", "127.0.0.1", "",
                     f"192.168.1.10:{port}"):
            for path in ("/", "/index.html", FEED_PATH):
                self.assertEqual(self.raw("GET", path, host=host)[0], 421, (host, path))
            code, _ = self.post({"postId": P1, "kind": "bookmark", "desired": True}, Host=host,
                                Origin=f"http://{host}")
            self.assertEqual(code, 421)
        # Host dupliqué
        self.assertEqual(self.raw("GET", "/", {"Host": [f"127.0.0.1:{port}", "evil.example"]})[0], 421)

    def test_feed_cross_origin_reads_refused(self):
        for h in ({"Origin": "http://evil.example"}, {"Sec-Fetch-Site": "cross-site"},
                  {"Sec-Fetch-Site": "same-site"}, {"Sec-Fetch-Dest": "image"}, {"Sec-Fetch-Dest": "script"}):
            code, _ = self.feed(**h)
            self.assertEqual(code, 403, h)
        self.assertEqual(self.raw("GET", FEED_PATH + "?x=1")[0], 400)

    def test_localhost_host_requires_matching_origin(self):
        port = self.srv.port
        code, body = self.act(P1, "bookmark", True, Host=f"localhost:{port}")  # Origin 127.0.0.1 ≠ Host
        self.assertEqual(code, 403)


class CrossSiteAccepted(Base):
    def test_localhost_host_with_matching_origin_works(self):
        self.start()
        port = self.srv.port
        self.assertEqual(self.feed(Host=f"localhost:{port}")[0], 200)
        self.assertEqual(self.act(P1, "bookmark", True, Host=f"localhost:{port}", Origin=f"http://localhost:{port}"),
                         (200, {"status": "confirmed", "value": True}))

    def test_without_fetch_metadata_same_origin_post_is_accepted(self):
        self.start()
        self.feed(**{"Sec-Fetch-Site": None, "Sec-Fetch-Mode": None, "Sec-Fetch-Dest": None})
        self.assertEqual(self.act(P1, "bookmark", True, **{"Sec-Fetch-Site": None, "Sec-Fetch-Dest": None}),
                         (200, {"status": "confirmed", "value": True}))


# ----------------------------------------------------------------------------- limites / JSON strict
class Limits(Base):
    def setUp(self):
        super().setUp()
        self.start()
        self.feed()

    def test_body_limits_and_strict_json(self):
        good = json.dumps({"postId": P1, "kind": "bookmark", "desired": True}).encode()
        self.assertEqual(self.post(None, raw_body=good + b" " * 1100)[0], 413)
        self.assertEqual(self.post(None, raw_body=good, **{"Content-Length": None})[0], 411)
        self.assertEqual(self.post(None, raw_body=good, **{"Content-Length": "-1"})[0], 411)
        self.assertEqual(self.post(None, raw_body=good, **{"Content-Length": [str(len(good))] * 2})[0], 411)
        self.assertEqual(self.post(None, raw_body=good, **{"Transfer-Encoding": "chunked"})[0], 411)
        for raw in (b"", b"{", b"\xff\xfe", b'{"postId":"1","postId":"2","kind":"bookmark","desired":true}',
                    b'{"postId":"1","kind":"bookmark","desired":NaN}', b'{"desired":Infinity}', b"\x00"):
            code, body = self.post(None, raw_body=raw)
            self.assertEqual(code, 400, raw[:40])
            self.assertEqual(body, {"status": "denied"})
        self.assertEqual(self.fake.mutations(), [])
        self.assertEqual(self.provider_calls, [])

    def test_duplicate_key_cannot_smuggle_intent(self):
        raw = ('{"postId":"%s","kind":"like","kind":"bookmark","desired":true}' % P1).encode()
        self.assertEqual(self.post(None, raw_body=raw), (400, {"status": "denied"}))
        self.assertEqual(self.gateway_calls, [])

    def test_header_and_target_limits(self):
        many = {f"X-H{i}": "1" for i in range(60)}
        self.assertEqual(self.raw("GET", "/", many)[0], 431)
        self.assertEqual(self.raw("GET", "/" + "a" * 3000)[0], 400)

    def test_concurrency_cap(self):
        held = 0
        while self.srv.slots.acquire(blocking=False):
            held += 1
        try:
            self.assertEqual(held, devserver.MAX_CONCURRENT)
            self.assertEqual(self.feed()[0], 503)
        finally:
            for _ in range(held):
                self.srv.slots.release()

    def test_rate_limits_guard_billing(self):
        clock = Clock()
        srv = self.start(feed_min_interval_s=5, actions_per_minute=1, clock=clock)
        self.assertEqual(self.feed()[0], 200)
        n = len(self.fake.requests)
        self.assertEqual(self.feed(), (429, {"error": "feed_rate_limited"}))
        self.assertEqual(len(self.fake.requests), n)  # aucune lecture facturable de plus
        clock.t += 5
        self.assertEqual(self.feed()[0], 200)
        self.assertEqual(self.act(P1, "bookmark", True)[1]["status"], "confirmed")
        self.assertEqual(self.act(P1, "bookmark", False), (429, {"status": "denied"}))
        self.assertEqual(len(self.fake.mutations()), 1)
        clock.t += 60
        self.assertEqual(self.act(P1, "bookmark", False), (200, {"status": "confirmed", "value": False}))
        self.assertEqual([r.method for r in self.fake.mutations()], ["POST", "DELETE"])
        _ = srv


# ----------------------------------------------------------------------------- fichiers servis
class Assets(Base):
    def test_positive_list_served_byte_for_byte(self):
        self.srv = self.serve()
        for route, (name, ctype) in ASSETS.items():
            code, hdrs, data = self.raw("GET", route)
            self.assertEqual(code, 200, route)
            self.assertEqual(data, (WEB / name).read_bytes())
            self.assertEqual(hdrs["content-type"], ctype)
            self.assertEqual(hdrs["x-content-type-options"], "nosniff")
            self.assertIn("frame-ancestors 'none'", hdrs["content-security-policy"])
            self.assertNotIn("access-control-allow-origin", hdrs)
        self.assertEqual(self.raw("GET", "/?mode=demo")[0], 200)

    def test_everything_else_is_404(self):
        self.srv = self.serve()
        for path in ("/test/unit.test.mjs", "/test/e2e.mjs", "/test/fixture-server.mjs", "/README.md",
                     "/../gateway.py", "/%2e%2e/gateway.py", "/..%2fgateway.py", "/web/index.html",
                     "/provider/tests/fake_x.py", "/server/devserver.py", "/.git/HEAD", "//etc/passwd",
                     "/index.html/", "/INDEX.HTML", "/index.html%00", "/main.mjs.map", "/favicon.ico",
                     "/media-tests/README.md", "/audio/hdmi_handoff.py", "/api/x", "/api/x/feed/"):
            code, hdrs, data = self.raw("GET", path)
            self.assertEqual(code, 404, path)
            self.assertEqual(json.loads(data), {"error": "not_found"})

    def test_symlink_or_non_regular_asset_refused(self):
        with tempfile.TemporaryDirectory() as d:
            root = pathlib.Path(d) / "web"
            root.mkdir()
            secret = pathlib.Path(d) / "secret.txt"
            secret.write_text("SECRET-NE-PAS-SERVIR")
            (root / "index.html").symlink_to(secret)
            (root / "main.mjs").mkdir()
            (root / "styles.css").write_text("body{}")
            self.srv = self.serve(web_root=root)
            for path in ("/", "/index.html", "/main.mjs", "/app.mjs"):
                code, _, data = self.raw("GET", path)
                self.assertEqual(code, 404, path)
                self.assertNotIn(b"SECRET", data)
            self.assertEqual(self.raw("GET", "/styles.css")[0], 200)


# ----------------------------------------------------------------------------- boucle locale / secrets / logs
class Isolation(Base):
    def test_bind_refuses_non_loopback(self):
        for host in ("0.0.0.0", "::", "", "localhost", "192.168.1.10", "10.0.0.2", "example.com"):
            with self.assertRaises(ValueError, msg=host):
                loopback_literal(host)
        with self.assertRaises(ValueError):
            build_server(host="192.0.2.1")
        self.srv = self.serve()
        self.assertTrue(ipaddress.ip_address(self.srv.server_address[0]).is_loopback)

    def test_ipv6_loopback(self):
        if not socket.has_ipv6:
            self.skipTest("IPv6 indisponible")
        try:
            srv = self.serve(host="::1")
        except OSError:
            self.skipTest("::1 non attribuable")
        self.assertEqual(srv.server_address[0], "::1")

    def test_default_launch_has_no_account_option_and_no_real_transport(self):
        tree = ast.parse(pathlib.Path(devserver.__file__).read_text())
        docs = {id(n.body[0].value) for n in ast.walk(tree)
                if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef)) and n.body
                and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)}
        idents, strings = set(), []
        for n in ast.walk(tree):
            if isinstance(n, ast.Name):
                idents.add(n.id)
            elif isinstance(n, ast.Attribute):
                idents.add(n.attr)
            elif isinstance(n, ast.alias):
                idents.add(n.name.split(".")[0])
                idents.add(n.name)
            elif isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs:
                strings.append(n.value)
        for forbidden in ("UrllibTransport", "XOfficialProvider", "Credential", "environ", "getenv", "expanduser",
                          "home", "keyring", "dotenv", "urllib", "urlopen", "create_connection", "connect"):
            self.assertNotIn(forbidden, idents, forbidden)
        for s in strings:
            self.assertNotIn("api.x.com", s)
            self.assertNotIn("twitter.com", s)
        self.assertIsNone(build_server.__kwdefaults__["provider"])
        with contextlib.redirect_stdout(io.StringIO()) as out, self.assertRaises(SystemExit):
            devserver.main(["--help"])
        opts = set(re.findall(r"--[a-z-]+", out.getvalue()))
        self.assertEqual(opts, {"--help", "--host", "--port"})

    def test_logs_contain_no_account_data(self):
        self.start()
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            self.feed()
            self.act(P1, "bookmark", True)
            self.raw("GET", "/nope?token=" + TOKEN)
            self.raw("GARBAGE", "/x")
        text = "\n".join(self.logs)
        self.assertTrue(self.logs)
        for line in self.logs:
            self.assertRegex(line, r"^(GET|POST|<autre>) (/[a-z/.-]*|<autre>) \d{3}$")
        for secret in (TOKEN, "Bearer", P1, ME, "alex_tv", "Lancement", "token="):
            self.assertNotIn(secret, text)
            self.assertNotIn(secret, stderr.getvalue())
        self.assertEqual(stderr.getvalue(), "")

    def test_error_bodies_leak_nothing_from_provider(self):
        self.start()
        self.fake.fault("GET", r"/timelines/", problem(400, "invalid-request", "secret-title"))
        code, hdrs, data = self.raw("GET", FEED_PATH)
        self.assertEqual(code, 502)
        self.assertEqual(json.loads(data), {"error": "feed_unavailable"})
        self.assertEqual(hdrs["cache-control"], "no-store")


if __name__ == "__main__":
    unittest.main()
