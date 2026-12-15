"""Adaptateur X API officielle — tests HERMÉTIQUES (faux transport en mémoire, aucun réseau, aucun secret réel).

Lancer depuis apps/x-tv/provider : python3 -I -m unittest discover -s tests -t .

Ce que ces tests prouvent : le contrat de l'adaptateur face à un serveur simulé fidèle aux docs publiques.
Ce qu'ils NE prouvent PAS : l'accès réel du compte d'Alex, le nom exact du paramètre de champs accepté en
production (tweet.fields / post.fields), les coûts réellement facturés, ni la persistance vue par l'appli X du
téléphone. Ces points exigent son consentement et une dépense (voir RAPPORT.md).
"""
import io
import json
import pathlib
import re
import threading
import unittest
import urllib.error
import urllib.parse

from tests.fake_x import ALL_SCOPES, ME, OTHER, TOKEN, TOKEN_OTHER, FakeX, ok, problem
from x_official import (CapabilityDisabled, Credential, HttpRequest, HttpResponse, ProviderConfig, ProviderError,
                        TransportError, UrllibTransport, XOfficialProvider)

PKG = pathlib.Path(__file__).resolve().parents[1] / "x_official"
P1, P2, P3, P4 = ("1900000000000000001", "1900000000000000002", "1900000000000000003", "1900000000000000004")
WRITE_OK = ProviderConfig(enable_bookmark_write=True)


def cred(token=TOKEN, scopes=ALL_SCOPES):
    return lambda: Credential(token, frozenset(scopes) if scopes is not None else None)


def make(fake=None, config=None, token=TOKEN, scopes=ALL_SCOPES):
    fake = fake or FakeX()
    return fake, XOfficialProvider(fake, cred(token, scopes), config)


class Identity(unittest.TestCase):
    def test_user_id_comes_only_from_users_me_and_is_cached_per_token(self):
        fake, p = make()
        p.feed()
        p.feed()
        paths = fake.paths()
        self.assertEqual(paths[0], ("GET", "/2/users/me"))
        self.assertEqual(sum(1 for x in paths if x[1] == "/2/users/me"), 1)
        for _, path in paths[1:]:
            self.assertTrue(path.startswith(f"/2/users/{ME}/"), path)

    def test_token_change_refetches_identity_never_reuses_previous_account_id(self):
        fake = FakeX()
        current = {"t": TOKEN}
        p = XOfficialProvider(fake, lambda: Credential(current["t"], frozenset(ALL_SCOPES)))
        p.feed()
        current["t"] = TOKEN_OTHER
        items = p.feed()
        self.assertEqual([i["id"] for i in items], [P2])
        me_calls = [r for r in fake.requests if r.url.endswith("/2/users/me")]
        self.assertEqual(len(me_calls), 2)
        other_paths = [urllib.parse.urlsplit(r.url).path for r in fake.requests[len(fake.requests) - 4:]]
        self.assertTrue(all(ME not in x for x in other_paths), other_paths)

    def test_identity_failure_blocks_mutation_without_sending_it(self):
        fake, p = make(config=WRITE_OK)
        p.feed()
        p._identity = None
        fake.fault("GET", r"^/2/users/me$", problem(503, None))
        r = p.set_action(P1, "bookmark", True)
        self.assertEqual((r["status"], r["mutationSent"]), ("denied", False))
        self.assertTrue(r["reason"].startswith("identity_unavailable"))
        self.assertEqual(fake.mutations(), [])

    def test_malformed_identity_is_refused(self):
        fake, p = make()
        fake.fault("GET", r"^/2/users/me$", ok({"data": {"id": "../1"}}))
        with self.assertRaises(ProviderError) as cm:
            p.feed()
        self.assertEqual(cm.exception.code, "identity_malformed")
        self.assertEqual(len(fake.requests), 1)


class Feed(unittest.TestCase):
    def test_contract_shape_author_text_video_and_tristate(self):
        fake, p = make()
        items = p.feed()
        self.assertEqual([i["id"] for i in items], [P1, P2, P3, P4])
        for i in items:
            self.assertEqual(set(i), {"id", "author", "text", "liked", "bookmarked", "videoUrl",
                                      "photoUrl", "createdAt", "likeTarget"})
        a = {i["id"]: i for i in items}
        self.assertEqual(a[P1]["author"], {"id": "2000000000000000001", "username": "nasa", "name": "NASA"})
        self.assertEqual(a[P1]["text"], "Lancement")
        # mp4 https video.twimg.com au meilleur débit borné ; m3u8, http et hôte étranger rejetés
        self.assertEqual(a[P1]["videoUrl"], "https://video.twimg.com/hi.mp4")
        self.assertIsNone(a[P2]["videoUrl"])
        self.assertEqual(a[P3]["videoUrl"], "https://video.twimg.com/g.mp4")
        self.assertIsNone(a[P4]["author"])  # auteur non fourni par l'API -> null, jamais inventé
        # listes complètes (pas de next_token) : True/False exacts
        self.assertEqual((a[P3]["liked"], a[P1]["liked"]), (True, False))
        self.assertEqual((a[P2]["bookmarked"], a[P1]["bookmarked"]), (True, False))

    def test_timeline_request_uses_documented_params(self):
        fake, p = make()
        p.feed()
        tl = [r for r in fake.requests if "reverse_chronological" in r.url][0]
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(tl.url).query))
        self.assertEqual(q["max_results"], "20")
        self.assertEqual(q["expansions"], "author_id,attachments.media_keys")
        self.assertIn("variants", q["media.fields"])
        self.assertIn("tweet.fields", q)
        self.assertEqual(tl.method, "GET")
        self.assertEqual(tl.header("Authorization"), "Bearer " + TOKEN)

    def test_fields_param_switch_and_loud_failure_when_rejected(self):
        fake = FakeX()
        fake.accepted_fields_params = {"post.fields"}
        _, p = make(fake)
        with self.assertRaises(ProviderError) as cm:
            p.feed()
        self.assertEqual((cm.exception.code, cm.exception.http_status), ("feed_http_error", 400))
        _, p2 = make(fake, ProviderConfig(fields_param="post.fields"))
        self.assertEqual(len(p2.feed()), 4)

    def test_partial_state_window_gives_null_not_false(self):
        fake = FakeX()
        fake.likes[ME] = [str(1800000000000000000 + i) for i in range(7)] + [P3]
        for i in fake.likes[ME]:
            fake.posts.setdefault(i, {"id": i, "text": "x"})
        _, p = make(fake, ProviderConfig(state_page_size=5, state_max_pages=1))
        a = {i["id"]: i for i in p.feed()}
        self.assertIsNone(a[P3]["liked"])   # au-delà de la fenêtre lue : inconnu
        self.assertIsNone(a[P1]["liked"])   # absent d'une fenêtre partielle : inconnu, pas False
        _, p2 = make(fake, ProviderConfig(state_page_size=5, state_max_pages=2))
        a2 = {i["id"]: i for i in p2.feed()}
        self.assertEqual((a2[P3]["liked"], a2[P1]["liked"]), (True, False))

    def test_state_reads_disabled_or_scope_missing_gives_null_and_no_request(self):
        fake, p = make(config=ProviderConfig(state_max_pages=0))
        items = p.feed()
        self.assertTrue(all(i["liked"] is None and i["bookmarked"] is None for i in items))
        self.assertFalse(any("liked_tweets" in r.url or "bookmarks" in r.url for r in fake.requests))
        fake2, p2 = make(scopes={"tweet.read", "users.read", "bookmark.read"})
        items2 = p2.feed()
        self.assertTrue(all(i["liked"] is None for i in items2))
        self.assertFalse(any("liked_tweets" in r.url for r in fake2.requests))
        self.assertEqual({i["id"]: i["bookmarked"] for i in items2}[P2], True)

    def test_state_read_error_gives_null(self):
        fake, p = make()
        fake.fault("GET", r"/liked_tweets$", problem(429, "rate-limit-exceeded"))
        fake.fault("GET", r"/bookmarks$", "timeout_before")
        items = p.feed()
        self.assertTrue(all(i["liked"] is None and i["bookmarked"] is None for i in items))

    def test_for_you_is_disabled_without_any_request(self):
        fake, p = make()
        with self.assertRaises(CapabilityDisabled):
            p.feed("for_you")
        self.assertEqual(fake.requests, [])
        self.assertFalse(p.capabilities()["feed_for_you"]["enabled"])

    def test_feed_errors_raise_never_fake_empty_list(self):
        for fault in (problem(503, None), problem(401, None), "timeout_before", ok({"errors": [{"type": "x"}]}),
                      HttpResponse(200, {}, b"<html>")):
            fake, p = make()
            fake.fault("GET", r"reverse_chronological$", fault)
            with self.assertRaises(ProviderError):
                p.feed()

    def test_genuinely_empty_feed_is_empty_list(self):
        fake = FakeX()
        fake.timeline[ME] = []
        _, p = make(fake)
        self.assertEqual(p.feed(), [])

    def test_missing_scope_for_feed_is_disabled_without_request(self):
        fake, p = make(scopes={"users.read"})
        with self.assertRaises(CapabilityDisabled):
            p.feed()
        self.assertEqual(fake.requests, [])

    def test_no_credential(self):
        fake = FakeX()
        for src in (lambda: None, lambda: (_ for _ in ()).throw(RuntimeError("x")), lambda: Credential("")):
            p = XOfficialProvider(fake, src)
            with self.assertRaises(ProviderError) as cm:
                p.feed()
            self.assertEqual(cm.exception.code, "no_credential")
        self.assertEqual(fake.requests, [])


class Actions(unittest.TestCase):
    def setUp(self):
        self.fake, self.p = make(config=WRITE_OK)
        self.p.feed()
        self.fake.requests.clear()

    def test_like_write_disabled_by_default_self_serve(self):
        for cfg in (ProviderConfig(), ProviderConfig(enable_like_write=True), ProviderConfig(like_write_entitled=True)):
            fake, p = make(config=cfg)
            p.feed()
            fake.requests.clear()
            r = p.set_action(P1, "like", True)
            self.assertEqual((r["status"], r["mutationSent"]), ("denied", False))
            self.assertNotIn("value", r)
            self.assertEqual(fake.requests, [])
        self.assertEqual(make()[1].capabilities()["like_write"]["reason"],
                         "like_write_removed_from_self_serve_2026_04_20")

    def test_like_write_when_entitled_but_server_refuses_is_denied_once(self):
        fake, p = make(config=ProviderConfig(enable_like_write=True, like_write_entitled=True))
        p.feed()
        fake.requests.clear()
        r = p.set_action(P1, "like", True)
        self.assertEqual((r["status"], r["reason"], r["mutationSent"]), ("denied", "forbidden:client-forbidden", True))
        self.assertEqual(len(fake.mutations()), 1)
        self.assertEqual(len(fake.requests), 1)

    def test_like_write_entitled_and_allowed_confirms_by_independent_read(self):
        fake = FakeX()
        fake.like_write_allowed = True
        _, p = make(fake, ProviderConfig(enable_like_write=True, like_write_entitled=True))
        p.feed()
        r = p.set_action(P1, "like", True)
        self.assertEqual((r["status"], r["value"]), ("confirmed", True))
        r = p.set_action(P3, "like", False)
        self.assertEqual((r["status"], r["value"]), ("confirmed", False))

    def test_bookmark_write_disabled_until_owner_enables(self):
        fake, p = make()
        p.feed()
        fake.requests.clear()
        r = p.set_action(P1, "bookmark", True)
        self.assertEqual((r["status"], r["reason"]), ("denied", "not_enabled_by_owner"))
        self.assertEqual(fake.requests, [])

    def test_bookmark_add_one_mutation_then_independent_read_confirms(self):
        r = self.p.set_action(P1, "bookmark", True)
        self.assertEqual(r, {"status": "confirmed", "reason": "independent_read", "mutationSent": True, "value": True})
        self.assertEqual(self.fake.paths(), [("POST", f"/2/users/{ME}/bookmarks"), ("GET", f"/2/users/{ME}/bookmarks")])
        post = self.fake.mutations()[0]
        self.assertEqual(json.loads(post.body), {"tweet_id": P1})
        self.assertEqual(post.header("Content-Type"), "application/json")

    def test_bookmark_remove_confirmed_false_only_when_list_complete(self):
        r = self.p.set_action(P2, "bookmark", False)
        self.assertEqual((r["status"], r["value"]), ("confirmed", False))
        self.assertEqual(self.fake.paths()[0], ("DELETE", f"/2/users/{ME}/bookmarks/{P2}"))
        self.assertIsNone(self.fake.mutations()[0].body)

    def test_remove_with_incomplete_window_is_only_accepted(self):
        fake = FakeX()
        fake.bookmarks[ME] = [str(1800000000000000000 + i) for i in range(10)] + [P2]
        for i in fake.bookmarks[ME]:
            fake.posts.setdefault(i, {"id": i, "text": "x"})
        _, p = make(fake, ProviderConfig(enable_bookmark_write=True, state_page_size=5))
        p.feed()
        r = p.set_action(P2, "bookmark", False)
        self.assertEqual((r["status"], r["reason"], r["value"]), ("accepted", "not_in_read_window", False))

    def test_persistence_across_reopen_and_other_client(self):
        self.assertEqual(self.p.set_action(P1, "bookmark", True)["status"], "confirmed")
        # « réouverture » : nouvel adaptateur, aucune mémoire partagée hors du serveur
        _, reopened = make(self.fake)
        self.assertTrue({i["id"]: i for i in reopened.feed()}[P1]["bookmarked"])
        # « autre client » (téléphone) retire l'enregistrement directement sur le compte
        self.fake.bookmarks[ME].remove(P1)
        self.assertFalse({i["id"]: i for i in reopened.feed()}[P1]["bookmarked"])
        # un autre compte lit SON état, jamais celui d'Alex (P2 est enregistré chez Alex, pas chez l'autre)
        _, other = make(self.fake, token=TOKEN_OTHER)
        self.assertEqual([(i["id"], i["bookmarked"]) for i in other.feed()], [(P2, False)])
        self.assertIn(P2, self.fake.bookmarks[ME])

    def test_eventual_consistency_is_never_confirmed(self):
        # lecture en retard sur une liste COMPLÈTE : contradiction -> unknown (ni succès ni refus)
        self.fake.freeze_reads()
        r = self.p.set_action(P1, "bookmark", True)
        self.assertEqual((r["status"], r["reason"]), ("unknown", "read_contradicts_mutation"))
        self.assertNotIn("value", r)
        self.assertEqual(len(self.fake.mutations()), 1)
        # lecture en retard sur une fenêtre PARTIELLE : seulement « accepted » (réponse de mutation non prouvée)
        fake = FakeX()
        fake.bookmarks[ME] = [str(1800000000000000000 + i) for i in range(10)]
        for i in fake.bookmarks[ME]:
            fake.posts.setdefault(i, {"id": i, "text": "x"})
        _, p = make(fake, ProviderConfig(enable_bookmark_write=True, state_page_size=5))
        p.feed()
        fake.freeze_reads()
        r = p.set_action(P1, "bookmark", True)
        self.assertEqual((r["status"], r["reason"], r["value"]), ("accepted", "not_in_read_window", True))
        self.assertEqual(len(fake.mutations()), 1)

    def test_read_contradicting_removal_is_unknown(self):
        self.fake.freeze_reads()
        r = self.p.set_action(P2, "bookmark", False)
        self.assertEqual((r["status"], r["reason"]), ("unknown", "read_contradicts_mutation"))
        self.assertNotIn("value", r)

    def test_no_read_scope_means_accepted_never_confirmed(self):
        fake, p = make(config=WRITE_OK, scopes={"tweet.read", "users.read", "bookmark.write"})
        p.feed()
        fake.requests.clear()
        r = p.set_action(P1, "bookmark", True)
        self.assertEqual((r["status"], r["reason"]), ("accepted", "not_independently_verified"))
        self.assertEqual([m for m, _ in fake.paths()], ["POST"])

    def test_timeout_after_apply_is_unknown_and_never_retried(self):
        self.fake.fault("POST", r"/bookmarks$", "timeout_after")
        r = self.p.set_action(P1, "bookmark", True)
        self.assertEqual((r["status"], r["mutationSent"]), ("unknown", True))
        self.assertNotIn("value", r)
        self.assertEqual(len(self.fake.requests), 1)
        # la vérité vient d'une lecture ultérieure, pas d'un rejeu
        self.assertTrue({i["id"]: i for i in self.p.feed()}[P1]["bookmarked"])
        self.assertEqual(len(self.fake.mutations()), 1)

    def test_server_errors_are_unknown_single_request(self):
        for fault in (problem(500, None), problem(503, None), HttpResponse(302, {"location": "https://x.com"}, b""),
                      HttpResponse(200, {}, b"not json"), ok({"data": {}}), ok({"data": {"bookmarked": "true"}})):
            fake, p = make(config=WRITE_OK)
            p.feed()
            fake.requests.clear()
            fake.fault("POST", r"/bookmarks$", fault)
            r = p.set_action(P1, "bookmark", True)
            self.assertEqual(r["status"], "unknown", fault)
            self.assertEqual(len(fake.requests), 1)

    def test_mutation_response_mismatch_is_unknown(self):
        self.fake.fault("POST", r"/bookmarks$", ok({"data": {"bookmarked": False}}))
        r = self.p.set_action(P1, "bookmark", True)
        self.assertEqual((r["status"], r["reason"]), ("unknown", "mutation_response_mismatch"))
        self.assertEqual(len(self.fake.requests), 1)

    def test_client_errors_are_denied_single_request(self):
        cases = [(problem(429, "rate-limit-exceeded"), "rate_limited:rate-limit-exceeded"),
                 (problem(401, None), "unauthorized"), (problem(403, "usage-capped"), "forbidden:usage-capped"),
                 (problem(404, "resource-not-found"), "not_found:resource-not-found"),
                 (problem(400, "invalid-request"), "invalid_request:invalid-request"), (problem(402, None), "http_402")]
        for fault, reason in cases:
            fake, p = make(config=WRITE_OK)
            p.feed()
            fake.requests.clear()
            fake.fault("POST", r"/bookmarks$", fault)
            r = p.set_action(P1, "bookmark", True)
            self.assertEqual((r["status"], r["reason"], r["mutationSent"]), ("denied", reason, True))
            self.assertEqual(len(fake.requests), 1)

    def test_429_exposes_retry_after_but_does_not_retry(self):
        resp = problem(429, "rate-limit-exceeded")
        self.fake.fault("POST", r"/bookmarks$", HttpResponse(429, {"retry-after": "42"}, resp.body))
        r = self.p.set_action(P1, "bookmark", True)
        self.assertEqual((r["status"], r["retryAfter"]), ("denied", 42))
        self.assertEqual(len(self.fake.requests), 1)

    def test_missing_write_scope_declared_is_denied_without_request(self):
        fake, p = make(config=WRITE_OK, scopes={"tweet.read", "users.read", "bookmark.read"})
        p.feed()
        fake.requests.clear()
        r = p.set_action(P1, "bookmark", True)
        self.assertEqual((r["status"], r["reason"]), ("denied", "missing_scope:bookmark.write"))
        self.assertEqual(fake.requests, [])

    def test_undeclared_scopes_let_api_decide(self):
        fake = FakeX()
        fake.tokens[TOKEN]["scopes"] = {"tweet.read", "users.read"}
        _, p = make(fake, WRITE_OK, scopes=None)
        p.feed()
        fake.requests.clear()
        r = p.set_action(P1, "bookmark", True)
        self.assertEqual((r["status"], r["reason"]), ("denied", "forbidden:client-forbidden"))
        self.assertEqual(len(fake.requests), 1)

    def test_invalid_input_and_foreign_post_are_denied_without_request(self):
        for args in ((P1, "repost", True), ("abc", "bookmark", True), (P1, "bookmark", "true"), (P1, "bookmark", 1),
                     (P1 + "/../x", "bookmark", True), (int(P1), "bookmark", True), ("1" * 20, "bookmark", True)):
            r = self.p.set_action(*args)
            self.assertEqual((r["status"], r["reason"], r["mutationSent"]), ("denied", "invalid_request", False), args)
        r = self.p.set_action("1900000000000000999", "bookmark", True)
        self.assertEqual(r["reason"], "post_not_from_feed")
        self.assertEqual(self.fake.requests, [])

    def test_reentrant_call_during_mutation_is_busy(self):
        inner = {}
        fake = self.fake
        p = self.p

        def transport(req):
            if req.method == "POST" and not inner:
                inner["r"] = p.set_action(P3, "bookmark", True)
            return fake(req)

        p._transport = transport
        r = p.set_action(P1, "bookmark", True)
        self.assertEqual(r["status"], "confirmed")
        self.assertEqual((inner["r"]["status"], inner["r"]["reason"]), ("denied", "busy"))
        self.assertEqual(len(fake.mutations()), 1)

    def test_parallel_threads_send_at_most_one_mutation(self):
        gate, release = threading.Event(), threading.Event()
        fake, p = self.fake, self.p

        def transport(req):
            if req.method == "POST":
                gate.set()
                release.wait(5)
            return fake(req)

        p._transport = transport
        out = []
        t = threading.Thread(target=lambda: out.append(p.set_action(P1, "bookmark", True)))
        t.start()
        self.assertTrue(gate.wait(5))
        second = p.set_action(P1, "bookmark", True)
        release.set()
        t.join(5)
        self.assertEqual(second["reason"], "busy")
        self.assertEqual(out[0]["status"], "confirmed")
        self.assertEqual(len(fake.mutations()), 1)


class Secrecy(unittest.TestCase):
    def test_token_never_in_repr_errors_or_results(self):
        fake, p = make(config=WRITE_OK)
        texts = [repr(Credential(TOKEN, None)), repr(p.capabilities())]
        p.feed()
        texts += [repr(r) for r in fake.requests]
        texts.append(repr(p.set_action(P1, "bookmark", True)))
        fake.fault("GET", r"reverse_chronological$", problem(401, None))
        try:
            p.feed()
        except ProviderError as e:
            texts += [str(e), repr(e)]
        for t in texts:
            self.assertNotIn(TOKEN, t)
            self.assertNotIn(TOKEN[8:], t)

    def test_package_reads_no_env_file_or_config_and_has_no_default_network(self):
        src = "\n".join(f.read_text() for f in sorted(PKG.glob("*.py")))
        for forbidden in (r"os\.environ", r"getenv", r"(?<![.\w])open\(", r"Path\(", r"logging", r"print\(",
                          r"subprocess", r"socket", r"http\.client", r"x\.com/i/", r"graphql", r"(?i)cookie",
                          r"auth_token", r"\bct0\b", r"twitter\.com", r"(?i)oauth2/token", r"client_secret"):
            self.assertIsNone(re.search(forbidden, src), forbidden)
        provider_src = (PKG / "provider.py").read_text()
        self.assertNotIn("urllib.request", provider_src)
        self.assertNotIn("UrllibTransport", provider_src)
        with self.assertRaises(TypeError):
            XOfficialProvider(None, cred())  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            XOfficialProvider(FakeX(), None)  # type: ignore[arg-type]

    def test_only_official_api_paths(self):
        fake, p = make(config=WRITE_OK)
        p.feed()
        p.set_action(P1, "bookmark", True)
        p.set_action(P1, "bookmark", False)
        allowed = re.compile(r"^/2/users/(me|%s/(timelines/reverse_chronological|liked_tweets|bookmarks(/[0-9]+)?))$" % ME)
        for r in fake.requests:
            u = urllib.parse.urlsplit(r.url)
            self.assertEqual((u.scheme, u.hostname), ("https", "api.x.com"))
            self.assertRegex(u.path, allowed)


class _FakeResp:
    def __init__(self, status, body, headers=None):
        self.status, self._body = status, body
        self.headers = _Hdr(headers or {})

    def read(self, n=-1):
        return self._body[:n] if n >= 0 else self._body

    def getcode(self):
        return self.status

    def close(self):
        pass


class _Hdr(dict):
    def items(self):
        return list(super().items())


class _Opener:
    def __init__(self, result):
        self.result, self.seen = result, []

    def open(self, req, timeout=None):
        self.seen.append((req, timeout))
        if isinstance(self.result, BaseException):
            raise self.result
        return self.result


class Transport(unittest.TestCase):
    def req(self, url="https://api.x.com/2/users/me", method="GET"):
        return HttpRequest(method, url, (("Authorization", "Bearer " + TOKEN),), None, 3.0)

    def test_refuses_any_url_other_than_https_api_x_com_before_sending(self):
        op = _Opener(_FakeResp(200, b"{}"))
        t = UrllibTransport(op)
        for url in ("http://api.x.com/2/users/me", "https://x.com/2/users/me", "https://api.x.com.evil/2",
                    "https://evil@api.x.com/2", "https://api.x.com:8443/2", "https://api.twitter.com/2/users/me",
                    "https://api.x.com/2#f", "ftp://api.x.com/2"):
            with self.assertRaises(TransportError):
                t(self.req(url))
        with self.assertRaises(TransportError):
            t(self.req(method="PUT"))
        self.assertEqual(op.seen, [])

    def test_maps_success_http_error_and_network_error(self):
        t = UrllibTransport(_Opener(_FakeResp(200, b'{"data":{"id":"1"}}', {"X-Request-Id": "ab"})))
        r = t(self.req())
        self.assertEqual((r.status, r.body, r.headers["x-request-id"]), (200, b'{"data":{"id":"1"}}', "ab"))
        err = urllib.error.HTTPError("https://api.x.com/2/users/me", 429, "TMR", {"Retry-After": "7"},
                                     io.BytesIO(b'{"status":429}'))
        r = UrllibTransport(_Opener(err))(self.req())
        self.assertEqual((r.status, r.headers.get("retry-after")), (429, "7"))
        with self.assertRaises(TransportError) as cm:
            UrllibTransport(_Opener(urllib.error.URLError("boom " + TOKEN)))(self.req())
        self.assertNotIn(TOKEN, str(cm.exception))
        with self.assertRaises(TransportError):
            UrllibTransport(_Opener(TimeoutError()))(self.req())

    def test_default_opener_has_no_redirect_and_no_env_proxy(self):
        import urllib.request as ur
        from unittest import mock
        with mock.patch.dict("os.environ", {"HTTPS_PROXY": "http://127.0.0.1:9", "https_proxy": "http://127.0.0.1:9"}):
            t = UrllibTransport()
        handlers = t._opener.handlers
        self.assertFalse([h for h in handlers if isinstance(h, ur.ProxyHandler) and h.proxies])
        self.assertFalse([h for h in handlers if hasattr(h, "https_proxy_open") or hasattr(h, "proxy_open")])
        redirect = [h for h in handlers if isinstance(h, ur.HTTPRedirectHandler)]
        self.assertEqual(len(redirect), 1)
        self.assertIsNone(redirect[0].redirect_request(None, None, 302, "", {}, "https://x.com"))

    def test_request_repr_masks_authorization(self):
        self.assertNotIn(TOKEN, repr(self.req()))


if __name__ == "__main__":
    unittest.main()
