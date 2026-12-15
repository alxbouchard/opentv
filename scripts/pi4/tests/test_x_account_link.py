"""Tuile X mode compte RACCORDÉE au compte X officiel : fabrique de production (xaccountlink.build), routes du compte
(QR, annuler, déconnecter), budget à zéro sans opt-in, refus lisibles, aucun jeton côté télé ni dans les journaux.

Hors compte réel : propriétaire fictif + faux X TLS sur 127.0.0.1 (tests/x_account_bench.py) ; toute connexion hors
boucle locale fait échouer le module."""
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.parse

from tests.test_service import make_app, Servers
from tests._common import write_catalogue
from tests.test_x_account import FFMPEG, REPO, full_chrome, staged_share
from tests.test_x_escape import NodeDriver, tmp
from tests._common import PI4
from tests import x_account_bench as xb
from opentv_pi import xaccount, xaccountlink

LB = PKI = None
TAILNET_LOCAL = False           # IPv4 Tailscale FICTIVES attribuées à cet hôte (conteneur) : connexions locales
OUTBOUND = []
_real_connect, _real_connect_ex = socket.socket.connect, socket.socket.connect_ex


def wait(fn, t=3.0):
    import time
    end = time.monotonic() + t
    while time.monotonic() < end:
        if fn():
            return True
        time.sleep(0.05)
    return fn()


def _check(addr):
    host = addr[0] if isinstance(addr, tuple) else ""
    if isinstance(addr, tuple) and host not in ("127.0.0.1", "::1", "localhost") and not (
            TAILNET_LOCAL and host in LB.TS_FIXTURE):
        OUTBOUND.append(addr)
        raise OSError("connexion hors boucle locale interdite au banc : %r" % (addr,))


def setUpModule():
    global LB, PKI, TAILNET_LOCAL
    LB = xb.loopback()
    TAILNET_LOCAL = LB.addresses_local()                 # bind seulement, aucun paquet
    socket.socket.connect = lambda self, a: (_check(a), _real_connect(self, a))[1]
    socket.socket.connect_ex = lambda self, a: (_check(a), _real_connect_ex(self, a))[1]
    LB = xb.loopback()
    PKI = LB.TestPKI()


def tearDownModule():
    import shutil
    socket.socket.connect, socket.socket.connect_ex = _real_connect, _real_connect_ex
    if PKI is not None:
        shutil.rmtree(PKI.dir, ignore_errors=True)
    assert not OUTBOUND, OUTBOUND


class Base(unittest.TestCase):
    def setUp(self):
        self.o = xb.Owner(self, LB, PKI)

    def app(self, config=None, **env):
        a = make_app(self, OPENTV_SHARE_DIR=staged_share(self), OPENTV_X_ACCOUNT="1",
                     OPENTV_X_ACCOUNT_CONFIG=config or self.o.config, app_kw={"x_account_transport": self.o.transport()},
                     **env)
        if a.x_account_adapter is not None:
            self.addCleanup(a.x_account_adapter.close)
        return a

    def get(self, s, a, path, **h):
        hh = {"X-OpenTV-TV": a.tv_key}
        hh.update(h)
        st, _, b = s.req("GET", path, headers=hh)
        return st, (json.loads(b) if b.startswith("{") else b)

    def post(self, s, a, path, body="{}", **h):
        port = s.web.tv_port()
        hh = {"X-OpenTV-TV": a.tv_key, "Content-Type": "application/json", "Origin": "http://127.0.0.1:%d" % port}
        hh.update(h)
        st, _, b = s.req("POST", path, body=body, headers=hh)
        return st, (json.loads(b) if b.startswith("{") else b)

    def connect_via_phone(self, s, a):
        st, v = self.post(s, a, xaccount.CONNECT_PATH)
        self.assertEqual((st, v["account"]["state"]), (200, "pending"), v)
        url = v["account"]["authorizeUrl"]
        self.assertTrue(self.o.listener_open())
        res = self.o.phone(url)
        self.assertEqual(res[:2], (302, 200), res)
        self.assertIn("OpenTV est relié", res[2])
        return url

    def assert_no_secret(self, *blobs):
        sec = self.o.secrets()
        self.assertTrue(sec)
        for b in blobs:
            text = b if isinstance(b, str) else json.dumps(b)
            for x in sec:
                self.assertNotIn(x, text)


class TestFactory(Base):
    def test_flag_off_or_config_absent_no_adapter_no_port(self):
        off = make_app(self, OPENTV_X_ACCOUNT="0", OPENTV_X_ACCOUNT_CONFIG=self.o.config)
        self.assertEqual((off.x_account_adapter, off.x_account_reason), (None, "not_configured"))
        a = self.app(config=os.path.join(self.o.dir, "absent.json"))
        self.assertEqual((a.x_account_adapter, a.x_account_reason), (None, "not_configured"))
        s = Servers(self, a)
        st, v = self.get(s, a, xaccount.ACCOUNT_PATH)
        self.assertEqual((st, v), (200, {"ok": True, "mode": "compte", "configured": False, "reason": "not_configured"}))
        self.assertEqual(self.post(s, a, xaccount.CONNECT_PATH)[0], 503)
        self.assertFalse(self.o.listener_open())
        self.assertEqual(self.o.x.log, [])

    def test_refused_config_is_logged_by_type_only(self):
        os.chmod(self.o.config, 0o644)                               # lisible par d'autres : refus
        a = self.app()
        self.assertEqual((a.x_account_adapter, a.x_account_reason), (None, "config_refused"))
        ev = [e for e in a.test_logs if e["event"] == "x_account_link"]
        self.assertEqual(ev, [{"event": "x_account_link", "state": "config_refused", "error": "InsecurePath"}])
        s = Servers(self, a)
        self.assertEqual(self.get(s, a, xaccount.ACCOUNT_PATH)[1]["reason"], "config_refused")
        self.assertEqual(self.get(s, a, xaccount.STATUS_PATH)[1]["state"], "not_configured")

    def test_ready_config_builds_production_chain_without_network(self):
        a = self.app()
        self.assertEqual(a.x_account_reason, "ready")
        tv = a.x_account_adapter.tv
        self.assertEqual(type(tv.ctx.provider._transport).__name__, "BudgetedTransport")
        self.assertIs(tv.ctx.provider._transport.inner.__class__.__name__ == "UrllibTransport", True)
        self.assertEqual(tv.status(), "disconnected")
        self.assertEqual(self.o.x.log, [])                            # construire n'envoie rien
        self.assertFalse(self.o.listener_open())                     # aucun port tant qu'aucun QR n'est demandé


class TestAccountFlow(Base):
    def test_qr_phone_consent_feed_budget_disconnect(self):
        a = self.app()
        s = Servers(self, a)
        seen = []
        st, v = self.get(s, a, xaccount.ACCOUNT_PATH)
        seen.append(v)
        self.assertEqual(v["account"], {"state": "disconnected", "reason": None})
        self.assertEqual(v["api"]["enabled"], False)
        url = self.connect_via_phone(s, a)
        self.assertTrue(url.startswith("https://x.com/i/oauth2/authorize?"))
        q = dict(p.split("=", 1) for p in url.split("?", 1)[1].split("&"))
        self.assertEqual(q["code_challenge_method"], "S256")
        self.assertEqual(q["scope"], "offline.access%20tweet.read%20users.read")   # strict nécessaire
        st, v = self.get(s, a, xaccount.ACCOUNT_PATH)
        seen.append(v)
        self.assertEqual(v["account"]["state"], "connected")
        self.assertTrue(wait(lambda: not self.o.listener_open()))   # refermé dès la demande consommée
        self.assertEqual(oct(os.stat(os.path.join(self.o.state, "x-oauth-tokens.json")).st_mode & 0o777), "0o600")
        # pas de second compte : nouvelle demande refusée, aucun port rouvert
        st, v = self.post(s, a, xaccount.CONNECT_PATH)
        self.assertEqual((st, v["error"]), (409, "already_connected"))
        self.assertFalse(self.o.listener_open())
        # budget à zéro : ni fil ni requête API (seul l'échange OAuth a eu lieu)
        st, v = self.get(s, a, xaccount.FEED_PATH)
        self.assertEqual((st, v), (403, {"ok": False, "error": "api_disabled"}))
        self.assertEqual(self.o.api_calls(), [])
        # opt-in privé du propriétaire : fil HTTPS (users/me + fil antichronologique), rien d'autre
        self.o.budget(10)
        st, v = self.get(s, a, xaccount.FEED_PATH)
        seen.append(v)
        self.assertEqual(st, 200, v)
        self.assertTrue(v["posts"])
        self.assertEqual(v["capabilities"], {"like": False, "bookmark": False})   # aucune écriture consentie
        paths = [e[2] for e in self.o.api_calls()]
        self.assertEqual(len(paths), 2, paths)
        self.assertTrue(paths[0].endswith("/users/me") and "reverse_chronological" in paths[1], paths)
        st, v = self.get(s, a, xaccount.ACCOUNT_PATH)
        self.assertEqual((v["api"]["used"], v["api"]["limit"]), (2, 10))
        pid = seen[-1]["posts"][0]["id"]
        st, r = self.post(s, a, xaccount.ACTION_PATH, json.dumps({"postId": pid, "kind": "bookmark", "desired": True}))
        self.assertEqual(r["status"], "denied")
        self.assertEqual(self.o.mutations(), [])                      # jamais d'action involontaire
        # plafond atteint : refus lisible, aucune requête
        self.o.budget(2)
        n = len(self.o.api_calls())
        self.assertEqual(self.get(s, a, xaccount.FEED_PATH), (429, {"ok": False, "error": "budget_exhausted"}))
        self.assertEqual(len(self.o.api_calls()), n)
        # déconnexion explicite : effacement local puis révocation chez X
        st, v = self.post(s, a, xaccount.DISCONNECT_PATH)
        seen.append(v)
        self.assertEqual((st, v["account"], v["remoteRevoked"]), (200, {"state": "disconnected", "reason": "disconnected"},
                                                                  True))
        self.assertFalse(os.path.exists(os.path.join(self.o.state, "x-oauth-tokens.json")))
        self.assertEqual(len(self.o.x.oauth.revoked), 2)
        self.assertEqual(self.get(s, a, xaccount.FEED_PATH)[0], 401)
        self.assert_no_secret(seen, a.test_logs)

    def test_budget_closed_sends_nothing_not_even_a_refresh(self):
        """Budget à zéro : le fil est refusé AVANT tout réseau, même un jeton proche de l'expiration n'est pas
        rafraîchi (aucun appel OAuth)."""
        import dataclasses
        import time
        a = self.app()
        s = Servers(self, a)
        self.connect_via_phone(s, a)
        m = a.x_account_adapter.tv.ctx.manager
        m._tokens = dataclasses.replace(m._tokens, expires_at=time.time() + 60)   # à rafraîchir
        n = len(self.o.x.oauth.token_calls)
        self.assertEqual(self.get(s, a, xaccount.FEED_PATH), (403, {"ok": False, "error": "api_disabled"}))
        self.o.budget(1)                                                # plafond 1, déjà consommé aujourd'hui
        with open(os.path.join(self.o.state, "x-api-usage.json"), "w") as f:
            f.write(json.dumps({"day": time.strftime("%Y-%m-%d", time.gmtime()), "requests": 1}))
        os.chmod(os.path.join(self.o.state, "x-api-usage.json"), 0o600)
        self.assertEqual(self.get(s, a, xaccount.FEED_PATH), (429, {"ok": False, "error": "budget_exhausted"}))
        self.assertEqual((len(self.o.x.oauth.token_calls), self.o.api_calls()), (n, []))

    def test_cancel_closes_listener_and_old_qr_is_dead(self):
        a = self.app()
        s = Servers(self, a)
        st, v = self.post(s, a, xaccount.CONNECT_PATH)
        url = v["account"]["authorizeUrl"]
        self.assertTrue(self.o.listener_open())
        st, v = self.post(s, a, xaccount.CANCEL_PATH)
        self.assertEqual(v["account"], {"state": "disconnected", "reason": "cancelled"})
        self.assertTrue(wait(lambda: not self.o.listener_open()))
        st_x, cb, _ = self.o.phone(url)
        self.assertEqual(st_x, 302)
        self.assertIsInstance(cb, OSError)                            # retour HTTPS fermé : rien n'arrive au service
        self.assertEqual(self.o.x.oauth.token_calls, [])
        self.assertFalse(os.path.exists(os.path.join(self.o.state, "x-oauth-tokens.json")))

    def test_abandoned_qr_closes_the_lan_port(self):
        """La télé quitte l'écran du QR sans Annuler (Retour physique = relance du kiosque) : plus aucune vue ->
        demande annulée et port refermé après watch_s, bien avant l'expiration de 10 min."""
        a = self.app()
        s = Servers(self, a)
        a.x_account_adapter.tv.watch_s = 0.6
        st, v = self.post(s, a, xaccount.CONNECT_PATH)
        self.assertTrue(self.o.listener_open())
        for _ in range(4):                                               # la page interroge : rien n'est annulé
            import time
            time.sleep(0.3)
            self.assertEqual(self.get(s, a, xaccount.ACCOUNT_PATH)[1]["account"]["state"], "pending")
        self.assertTrue(wait(lambda: not self.o.listener_open(), 4))    # plus de page : port refermé
        self.assertEqual(self.get(s, a, xaccount.ACCOUNT_PATH)[1]["account"], {"state": "disconnected",
                                                                                "reason": "cancelled"})
        self.assertIsInstance(self.o.phone(v["account"]["authorizeUrl"])[1], OSError)

    def test_denied_on_phone_keeps_nothing(self):
        a = self.app()
        s = Servers(self, a)
        self.o.x.oauth.consent = "deny"
        st, v = self.post(s, a, xaccount.CONNECT_PATH)
        res = self.o.phone(v["account"]["authorizeUrl"])
        self.assertIn("Autorisation refusée", res[2])
        self.assertEqual(self.get(s, a, xaccount.ACCOUNT_PATH)[1]["account"], {"state": "disconnected",
                                                                                "reason": "denied"})
        self.assertEqual(self.o.x.oauth.token_calls, [])

    def test_upstream_refusals_are_readable_and_not_retried(self):
        a = self.app()
        s = Servers(self, a)
        self.connect_via_phone(s, a)
        self.o.budget(50)
        fx = self.o.x.fakex
        for status, ptype, code, http in ((402, None, "credits", 402), (403, "usage-capped", "credits", 402),
                                          (429, "rate-limit-exceeded", "rate_limited", 503),
                                          (403, "client-forbidden", "forbidden", 403), (500, None, "upstream", 502)):
            before = len(self.o.api_calls())
            fx.fault("GET", r"/timelines/reverse_chronological$", LB.fake_x.problem(status, ptype))   # une fois
            st, v = self.get(s, a, xaccount.FEED_PATH)
            self.assertEqual((st, v), (http, {"ok": False, "error": code}), (status, ptype))
            calls = self.o.api_calls()[before:]
            self.assertEqual(sum("reverse_chronological" in e[2] for e in calls), 1)   # aucune nouvelle tentative


class TestTailscaleFactory(Base):
    """Mode explicite `tailscale_ipv4` par la VRAIE fabrique (xaccountlink.build), IPv4 fictives, sans réseau."""

    def setUp(self):
        self.o = xb.Owner(self, LB, PKI, tailnet=(LB.TS_PI, LB.TS_PHONE))

    def no_address_in(self, logs):
        text = json.dumps(logs)
        for ip in (LB.TS_PI, LB.TS_PHONE, LB.TS_ABSENT, "192.168.2.50"):
            self.assertNotIn(ip, text)

    def test_ready_pair_binds_the_listener_to_the_exact_couple(self):
        a = self.app()
        self.assertEqual(a.x_account_reason, "ready")
        lst = a.x_account_adapter.tv.ctx.listener
        self.assertEqual((str(lst.ip), str(lst.peer), lst.port), (LB.TS_PI, LB.TS_PHONE, self.o.cbport))
        self.assertEqual(lst.settings.callback_host_header, "%s:%d" % (LB.TV_HOST, self.o.cbport))   # même Host
        self.assertEqual(lst.settings.redirect.path, "/x/oauth/callback")                         # même chemin
        self.assertFalse(lst.is_open)                                   # aucun port tant qu'aucun QR
        self.assertEqual(self.o.x.log, [])
        self.no_address_in(a.test_logs)

    def test_historical_config_keeps_no_peer(self):
        h = xb.Owner(self, LB, PKI)
        a = self.app(config=h.config)
        lst = a.x_account_adapter.tv.ctx.listener
        self.assertEqual((str(lst.ip), lst.peer), ("127.0.0.1", None))

    def test_partial_hybrid_or_unknown_mode_refused_by_type_only(self):
        base = dict(self.o.cfg)
        drop = lambda *ks: {k: v for k, v in base.items() if k not in ks}   # noqa: E731
        cases = {
            "mode seul": drop("callback_peer_ipv4"),
            "source seule": drop("callback_mode"),
            "mode inconnu": dict(base, callback_mode="tailscale"),
            "mode null": dict(base, callback_mode=None),
            "écoute LAN": dict(base, callback_bind="192.168.2.50"),
            "écoute boucle locale": dict(base, callback_bind="127.0.0.1"),
            "écoute IPv6": dict(base, callback_bind="fd7a:115c:a1e0::1"),
            "même adresse": dict(base, callback_peer_ipv4=LB.TS_PI),
            "CIDR": dict(base, callback_peer_ipv4="100.64.0.0/10"),
            "groupe": dict(base, callback_peer_ipv4=[LB.TS_PHONE, LB.TS_OTHER]),
            "source LAN": dict(base, callback_peer_ipv4="10.99.0.60"),
        }
        for label, cfg in cases.items():
            with self.subTest(label):
                self.o.rewrite(cfg)
                a = self.app()
                self.assertEqual((a.x_account_adapter, a.x_account_reason), (None, "config_refused"))
                ev = [e for e in a.test_logs if e["event"] == "x_account_link"]
                self.assertEqual(ev, [{"event": "x_account_link", "state": "config_refused", "error": "ValueError"}])
                self.no_address_in(a.test_logs)
        self.assertEqual(self.o.x.log, [])

    def test_unassigned_tailnet_address_is_callback_unavailable(self):
        """tailscaled arrêté ou IP changée : l'écoute échoue, la télé le dit, rien n'est envoyé à X."""
        self.o.rewrite(dict(self.o.cfg, callback_bind=LB.TS_ABSENT))
        a = self.app()
        self.assertEqual(a.x_account_reason, "ready")
        s = Servers(self, a)
        self.assertEqual(self.post(s, a, xaccount.CONNECT_PATH), (503, {"ok": False, "error": "callback_unavailable"}))
        self.assertFalse(a.x_account_adapter.tv.ctx.listener.is_open)
        self.assertEqual(self.get(s, a, xaccount.ACCOUNT_PATH)[1]["account"]["state"], "disconnected")
        self.assertEqual(self.o.x.log, [])
        self.no_address_in(a.test_logs)


@unittest.skipUnless(xb.loopback().addresses_local(), "IPv4 Tailscale fictives non locales (conteneur Linux requis)")
class TestTailscaleFactoryNetwork(Base):
    """Chaîne de production complète sur les IPv4 Tailscale FICTIVES attribuées à `lo` (conteneur --network none)."""

    def setUp(self):
        self.o = xb.Owner(self, LB, PKI, tailnet=(LB.TS_PI, LB.TS_PHONE))

    def test_only_the_exact_phone_links_the_account(self):
        a = self.app()
        s = Servers(self, a)
        st, v = self.post(s, a, xaccount.CONNECT_PATH)
        self.assertEqual((st, v["account"]["state"]), (200, "pending"), v)
        url = v["account"]["authorizeUrl"]
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
        self.assertEqual((q["redirect_uri"], q["code_challenge_method"]), ([self.o.redirect], ["S256"]))
        self.assertTrue(self.o.listener_open())
        for src in (LB.TS_OTHER, LB.TS_PI, "127.0.0.1"):              # autre appareil, la Pi, boucle locale
            with self.subTest(src=src):
                self.assertEqual(LB.raw_bytes_from(src, LB.TS_PI, self.o.cbport), b"")   # aucun ServerHello
                st_x, cb, _ = self.o.phone(url, src=src)
                self.assertEqual(st_x, 302)
                self.assertIsInstance(cb, OSError)
        self.assertEqual(self.o.x.oauth.token_calls, [])
        self.assertEqual(self.get(s, a, xaccount.ACCOUNT_PATH)[1]["account"]["state"], "pending")
        for dst in ("127.0.0.1", LB.TS_PHONE):                         # n'écoute que sur l'IPv4 de la Pi
            c = socket.socket()
            c.settimeout(1)
            self.addCleanup(c.close)
            self.assertNotEqual(c.connect_ex((dst, self.o.cbport)), 0, dst)
        res = self.o.phone(url, src=LB.TS_PHONE)
        self.assertEqual(res[:2], (302, 200), res)
        self.assertIn("OpenTV est relié", res[2])
        st, v = self.get(s, a, xaccount.ACCOUNT_PATH)
        self.assertEqual(v["account"]["state"], "connected")
        self.assertTrue(wait(lambda: not self.o.listener_open()))      # refermé dès la demande consommée
        self.assertEqual(len(self.o.x.oauth.token_calls), 1)
        self.assertEqual(self.o.api_calls(), [])
        self.assertEqual(oct(os.stat(os.path.join(self.o.state, "x-oauth-tokens.json")).st_mode & 0o777), "0o600")
        self.assert_no_secret(v, a.test_logs)
        for ip in (LB.TS_PI, LB.TS_PHONE):
            self.assertNotIn(ip, json.dumps(a.test_logs))


class FakeAdapter:
    """Adaptateur qui tente de faire fuir des secrets par la vue : la route ne doit rendre que des clés fermées."""

    def __init__(self, url="https://x.com/i/oauth2/authorize?state=s"):
        self.url, self.calls = url, []

    def status(self):
        return "disconnected"

    def view(self):
        return {"account": {"state": "pending", "authorizeUrl": self.url, "expiresIn": 9, "access_token": "AT-LEAK",
                            "code_verifier": "CV-LEAK"},
                "api": {"enabled": "true", "limit": 1, "refresh_token": "RT-LEAK"}, "feed": "following"}

    def connect(self):
        self.calls.append("connect")
        import time
        time.sleep(0.3)
        return {"authorizeUrl": self.url, "expiresIn": 9}

    def cancel(self):
        self.calls.append("cancel")

    def disconnect(self):
        self.calls.append("disconnect")
        return {"state": "disconnected", "remoteRevoked": None}


class TestRoutesGates(unittest.TestCase):
    def setUp(self):
        self.a = make_app(self, OPENTV_SHARE_DIR=staged_share(self), OPENTV_X_ACCOUNT="1",
                          OPENTV_X_ACCOUNT_CONFIG="/nonexistent/x.json")
        self.ad = self.a.x_account_adapter = FakeAdapter()
        self.s = Servers(self, self.a)
        self.port = self.s.web.tv_port()

    def req(self, method, path, body=None, **h):
        hh = {"X-OpenTV-TV": self.a.tv_key, "Content-Type": "application/json",
              "Origin": "http://127.0.0.1:%d" % self.port}
        hh.update({k.replace("_", "-"): v for k, v in h.items() if v is not None})
        for k, v in h.items():
            if v is None:
                hh.pop(k.replace("_", "-"), None)
        st, _, b = self.s.req(method, path, body=body, headers=hh)
        return st, (json.loads(b) if b.startswith("{") else b)

    def test_view_is_a_closed_list_without_secrets(self):
        st, v = self.req("GET", xaccount.ACCOUNT_PATH)
        self.assertEqual(v["account"], {"state": "pending", "authorizeUrl": self.ad.url, "expiresIn": 9})
        self.assertEqual(v["api"]["enabled"], False)                  # "true" n'est pas true
        self.assertNotIn("LEAK", json.dumps(v))
        self.ad.url = "https://evil.example/i/oauth2/authorize?x"
        self.assertEqual(self.req("GET", xaccount.ACCOUNT_PATH)[1]["account"], {"state": "disconnected",
                                                                                "reason": "failed"})

    def test_post_gates(self):
        P = xaccount.CONNECT_PATH
        self.assertEqual(self.req("POST", P, "{}", X_OpenTV_TV="mauvaise")[0], 403)
        self.assertEqual(self.req("POST", P, "{}", Origin="http://evil.example")[0], 403)
        self.assertEqual(self.req("POST", P, "{}", Origin=None)[0], 403)
        self.assertEqual(self.req("POST", P, "{}", Sec_Fetch_Site="cross-site")[0], 403)
        self.assertEqual(self.req("POST", P, "{}", Content_Type="text/plain")[0], 415)
        for body in ('{"x":1}', "{ }", "[]", "", "{}" + " " * 70):
            self.assertIn(self.req("POST", P, body)[0], (400, 413), body)
        self.assertEqual(self.req("GET", P)[0], 404)                  # POST seulement
        self.assertEqual(self.ad.calls, [])
        self.assertEqual(self.req("POST", P, "{}")[0], 200)
        self.assertEqual(self.ad.calls, ["connect"])

    def test_one_account_operation_at_a_time(self):
        res = []
        ts = [threading.Thread(target=lambda: res.append(self.req("POST", xaccount.CONNECT_PATH, "{}")[0]))
              for _ in range(3)]
        for t in ts:
            t.start()
        for t in ts:
            t.join(5)
        self.assertEqual(sorted(res), [200, 409, 409])
        self.assertEqual(self.ad.calls, ["connect"])

    def test_flag_off_404(self):
        a = make_app(self, OPENTV_SHARE_DIR=staged_share(self), OPENTV_X_ACCOUNT="0")
        a.x_account_adapter = FakeAdapter()
        s = Servers(self, a)
        st, _, _ = s.req("GET", xaccount.ACCOUNT_PATH, headers={"X-OpenTV-TV": a.tv_key})
        self.assertEqual(st, 404)


class TestCli(Base):
    def test_status_and_budget_without_secret(self):
        # le fichier env (root 0640) n'est pas lisible par opentv : la commande ne dépend pas des drapeaux
        cfg = make_app(self, OPENTV_X_ACCOUNT="0", OPENTV_X_ACCOUNT_CONFIG=self.o.config).cfg
        rep, code = xaccountlink.cli(cfg, "status")
        self.assertEqual((code, rep["account"], rep["api"]["enabled"]), (0, {"state": "disconnected", "reason": None},
                                                                         False))
        rep, code = xaccountlink.cli(cfg, "budget", "25")
        self.assertEqual((code, rep["api"]["enabled"], rep["api"]["limit"]), (0, True, 25))
        self.assertEqual(oct(os.stat(os.path.join(self.o.state, "x-api-budget.json")).st_mode & 0o777), "0o600")
        self.assertEqual(xaccountlink.cli(cfg, "budget", "0")[1], 2)
        self.assertEqual(xaccountlink.cli(cfg, "budget", "off")[0]["api"]["enabled"], False)
        self.assertEqual(self.o.x.log, [])                            # aucun réseau

    def test_custom_config_path_is_an_explicit_argument(self):
        """Chemin personnalisé (OPENTV_X_ACCOUNT_CONFIG du service, illisible en opentv dans opentv.env root 0640) :
        `--config` le désigne, sans fichier env ni variable d'environnement ; seul le chemin apparaît, jamais un secret."""
        import contextlib
        import io
        from unittest import mock
        from opentv_pi import cli
        absent = os.path.join(tmp(self), "absent.env")

        def run(*argv):
            out = io.StringIO()
            with mock.patch.dict(os.environ, {}, clear=True), contextlib.redirect_stdout(out):
                code = cli.main(["--env", absent, "x-account"] + list(argv))
            return code, json.loads(out.getvalue())
        code, rep = run("status")                                   # sans --config : défaut, pas le chemin d'Alex
        self.assertEqual((code, rep["configured"], rep["config"]), (1, False, "/etc/opentv/x-account/x-account.json"))
        code, rep = run("status", "--config", self.o.config)
        self.assertEqual((code, rep["configured"], rep["account"]["state"]), (0, True, "disconnected"))
        code, rep = run("budget", "7", "--config", self.o.config)
        self.assertEqual((code, rep["api"]["limit"]), (0, 7))
        self.assertEqual(run("status", "--config", "x-account.json")[0], 2)   # relatif : refusé, rien chargé
        self.assertEqual(self.o.x.log, [])                                        # aucun réseau
        self.assert_no_secret(rep)


X_ACCOUNT_DIRS = ("/etc/opentv/x-account", "/var/lib/opentv/x-account")
# unités livrées sous l'UID opentv (ou son groupe), énumérées ici : une nouvelle unité doit être ajoutée exprès
OPENTV_UID_UNITS = {"opentv.service", "opentv-catalogue-refresh.service", "opentv-catalogue-ratings.service",
                    "opentv-catalogue-ratings-retry.service", "opentv-cec.service", "opentv-cec-announce.service",
                    "opentv-cec-follower.service", "opentv-cec-return.service"}


def x_account_isolation(test, unit_dir):
    """Seul opentv.service atteint la configuration et l'état du compte X ; toute autre unité qui tourne en opentv
    (utilisateur, groupe ou groupe supplémentaire) masque les DEUX dossiers, en masque optionnel « - »."""
    import re
    vals = lambda text, k: " ".join(re.findall(r"^%s=(.+)$" % k, text, re.M)).split()   # noqa: E731
    covers = lambda paths, t: any(t == p or t.startswith(p.rstrip("/") + "/") for p in paths)   # noqa: E731
    seen = set()
    for name in sorted(n for n in os.listdir(unit_dir) if n.endswith(".service")):
        with open(os.path.join(unit_dir, name), encoding="utf-8") as f:
            code = re.sub(r"^#.*$", "", f.read(), flags=re.M)
        if "opentv" not in vals(code, "User") + vals(code, "Group") + vals(code, "SupplementaryGroups"):
            continue
        seen.add(name)
        inacc = vals(code, "InaccessiblePaths")
        test.assertTrue(all(p.startswith("-/") for p in inacc), (name, inacc))   # absent : jamais d'échec de montage
        for d in X_ACCOUNT_DIRS:
            if name == "opentv.service":   # le service principal garde l'accès (lecture config, écriture état)
                test.assertFalse(covers([p[1:] for p in inacc], d), (name, d))
            else:
                test.assertIn("-" + d, inacc, name)
        test.assertNotRegex(" ".join(inacc), r"x-account/", name)          # le dossier, jamais un fichier
    test.assertEqual(seen, OPENTV_UID_UNITS)


def x_account_doc_contract(test, md, env):
    """Notes opérateur : l'exclusivité ne vaut que pour les DEUX arbres masqués ; tout fichier du compte (JSON, secret,
    cert/clé TLS, état) doit y rester, un chemin absolu 0600 ailleurs ne suffit pas (même UID que les unités sœurs)."""
    import re
    siblings = sorted(u[:-len(".service")] for u in OPENTV_UID_UNITS - {"opentv.service"})
    files = md[md.index("- Fichiers :"):md.index("- Pas de second compte")]
    test.assertEqual(len(siblings), 7)
    test.assertIn("sept unités sœurs non root", files)
    for u in siblings:
        test.assertIn("`%s`" % u, files)
    test.assertIn("**seulement** les deux arbres `%s` et `%s`" % X_ACCOUNT_DIRS, files)
    for k in ("client_secret_file", "tls_cert_file", "tls_key_file", "state_dir", "0600"):
        test.assertIn(k, files)
    test.assertIn("le mode ne sépare pas deux processus `opentv`", files)
    cli = md[md.index("`--config <même chemin absolu>`"):md.index("4. **Activer la tuile**")]
    for d in X_ACCOUNT_DIRS:
        test.assertIn(d, cli)
    test.assertIn("ne suffit pas", cli)
    # l'exemple de configuration range chaque fichier et l'état dans l'arbre masqué correspondant
    ex = json.loads(re.search(r"```json\n(.+?)\n   ```", md, re.S).group(1)
                    .replace("<Client ID>", "x").replace("<IP LAN de la Pi>", "x").replace("<ton-domaine>", "x"))
    for k in ("client_secret_file", "tls_cert_file", "tls_key_file"):
        test.assertTrue(ex[k].startswith(X_ACCOUNT_DIRS[0] + "/"), k)
    test.assertEqual(ex["state_dir"], X_ACCOUNT_DIRS[1])
    block = env[env.index("#OPENTV_X_ACCOUNT_CONFIG="):]
    block = block[:block.index("# Réglages")]
    test.assertIn("#OPENTV_X_ACCOUNT_CONFIG=%s/x-account.json\n" % X_ACCOUNT_DIRS[0], block)
    test.assertIn("Seuls les arbres %s et %s sont masqués aux sept unités sœurs non root" % X_ACCOUNT_DIRS, block)
    for k in ("state_dir", "certificat/clé TLS", "un chemin absolu en 0600 ailleurs ne suffit pas", "--config"):
        test.assertIn(k, block)


class TestUnitIsolation(unittest.TestCase):
    def test_operator_notes_match_the_masked_trees(self):
        def read(name):
            with open(os.path.join(PI4, name), encoding="utf-8") as f:
                return f.read()
        x_account_doc_contract(self, read("X-ACCOUNT.md"), read("opentv-pi.env.example"))

    def test_only_the_main_service_reaches_x_account_files(self):
        x_account_isolation(self, os.path.join(PI4, "systemd"))
        with open(os.path.join(PI4, "systemd", "opentv.service"), encoding="utf-8") as f:
            main = f.read()
        self.assertIn("ReadWritePaths=/var/lib/opentv ", main)                     # état du compte X : écrit
        with open(os.path.join(PI4, "system", "tmpfiles-opentv.conf"), encoding="utf-8") as f:
            tmpf = f.read()
        for line in ("d /etc/opentv/x-account 0750 root opentv -", "d /var/lib/opentv/x-account 0700 opentv opentv -"):
            self.assertIn(line, tmpf)                                               # toujours présents : masque actif
        from opentv_pi import config
        self.assertEqual(os.path.dirname(config.Config({}).x_account_config), X_ACCOUNT_DIRS[0])

    def test_installed_units_keep_the_isolation(self):
        root = tempfile.mkdtemp(prefix="otvxunits", dir="/tmp")
        self.addCleanup(shutil.rmtree, root, True)
        env = dict(os.environ, LC_ALL="C")
        env.pop("OPENTV_ROOT", None)
        p = subprocess.run(["bash", os.path.join(PI4, "install.sh"), "--root", root, "--skip-preflight"],
                           capture_output=True, timeout=180, env=env)
        self.assertEqual(p.returncode, 0, p.stderr.decode()[-2000:])
        installed = os.path.join(root, "etc/systemd/system")
        for name in OPENTV_UID_UNITS:   # octets livrés = octets du dépôt
            with open(os.path.join(PI4, "systemd", name), "rb") as a, open(os.path.join(installed, name), "rb") as b:
                self.assertEqual(a.read(), b.read(), name)
        x_account_isolation(self, installed)


def _cv2():
    try:
        import cv2   # décodage du QR depuis la capture d'écran (jamais via la page)
        return cv2
    except ImportError:
        return None


def decode_qr(png, box=None):
    """Décode le QR d'une capture PLEIN ÉCRAN réelle (1920×1080). -> texte ou None."""
    cv2 = _cv2()
    img = cv2.imread(png)
    for det in (cv2.QRCodeDetectorAruco(), cv2.QRCodeDetector()):   # image entière, aucun recadrage ni indice
        txt, _, _ = det.detectAndDecode(img)
        if txt:
            return txt
    return None


@unittest.skipUnless(shutil.which("node") and os.environ.get("OPENTV_TEST_PLAYWRIGHT") and full_chrome() and FFMPEG
                     and _cv2(), "bout en bout : OPENTV_TEST_PLAYWRIGHT + OPENTV_TEST_CHROME_FULL + node + ffmpeg + cv2")
class TestXAccountLinkBrowser(unittest.TestCase):
    """Parcours COMPLET depuis la tuile, sur l'arborescence INSTALLÉE (install.sh --root) et la fabrique de production :
    OK Connecter -> QR local décodé depuis l'écran -> Annuler (retour HTTPS fermé, ancien QR mort) -> Connecter ->
    téléphone (consentement fixture au seul faux X amont, callback TLS) -> compte relié, budget à zéro (aucune requête
    API) -> budget du propriétaire -> fil HTTPS réel du faux X avec vidéo -> Compte X -> Déconnecter (confirmé) ->
    révocation -> OpenTV. Télécommande seule (flèches + OK). Aucun jeton dans le navigateur ni les journaux."""

    def setUp(self):
        global LB, PKI
        if LB is None:
            setUpModule()

    def test_tile_qr_phone_feed_disconnect(self):
        o = xb.Owner(self, LB, PKI)
        root = tempfile.mkdtemp(prefix="otvxlink", dir="/tmp")
        self.addCleanup(shutil.rmtree, root, True)
        env = dict(os.environ, LC_ALL="C")
        env.pop("OPENTV_ROOT", None)
        p = subprocess.run(["bash", os.path.join(PI4, "install.sh"), "--root", root, "--skip-preflight"],
                           capture_output=True, timeout=180, env=env)
        self.assertEqual(p.returncode, 0, p.stderr.decode()[-2000:])
        lib = os.path.join(root, "opt/opentv/lib")
        share = os.path.join(root, "opt/opentv/share/ui")
        for src, dst in ((os.path.join(REPO, "apps/x-tv/gateway.py"), os.path.join(lib, "xtv_gateway.py")),
                         *[(os.path.join(REPO, "apps/x-tv/account/x_account", f), os.path.join(lib, "x_account", f))
                           for f in os.listdir(os.path.join(REPO, "apps/x-tv/account/x_account")) if f.endswith(".py")],
                         *[(os.path.join(REPO, "apps/x-tv/provider/x_official", f), os.path.join(lib, "x_official", f))
                           for f in os.listdir(os.path.join(REPO, "apps/x-tv/provider/x_official")) if f.endswith(".py")]):
            with open(src, "rb") as a, open(dst, "rb") as b:
                self.assertEqual(a.read(), b.read(), dst)                  # octets identiques
        with open(os.path.join(root, "etc/tmpfiles.d/opentv.conf"), encoding="utf-8") as f:
            tmpf = f.read()
        self.assertIn("d /var/lib/opentv/x-account 0700 opentv opentv -", tmpf)
        self.assertIn("d /etc/opentv/x-account 0750 root opentv -", tmpf)
        d = tmp(self)
        cat = write_catalogue(os.path.join(d, "catalogue.json"))
        proc = os.path.join(d, "proc")
        os.makedirs(os.path.join(proc, "sys", "kernel", "random"))
        with open(os.path.join(proc, "sys", "kernel", "random", "boot_id"), "w") as f:
            f.write("0badc0de-0000-4000-8000-000000000001\n")
        spec = {"loopback_py": xb.LOOPBACK_PY, "fakex_port": o.x.port, "ca": os.path.join(PKI.dir, "ca.pem"),
                "proc_root": proc, "env": {
                    "OPENTV_STATE_DIR": os.path.join(d, "state"), "OPENTV_RUN_DIR": os.path.join(d, "run"),
                    "OPENTV_SHARE_DIR": share, "OPENTV_FORYOU_ENGINE_DIR": os.path.join(lib, "foryou"),
                    "OPENTV_CATALOGUE_FILE": cat, "OPENTV_QRCODE_JS": os.path.join(share, "qrcode.js"),
                    "OPENTV_TV_PORT": "0", "OPENTV_SETUP_PORT": "0", "OPENTV_REMOTE_PORT": "0",
                    "OPENTV_HOTSPOT_GRACE_S": "60", "OPENTV_REMOTE_ENABLED": "0", "OPENTV_X_TV": "1",
                    "OPENTV_X_ACCOUNT": "1", "OPENTV_X_ACCOUNT_CONFIG": o.config}}
        sp = os.path.join(d, "spec.json")
        with open(sp, "w") as f:
            json.dump(spec, f)
        host = subprocess.Popen([sys.executable, "-I", os.path.join(PI4, "tests", "x_account_bench_host.py"), lib, sp],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        hout, herr = [], []
        threading.Thread(target=lambda: [hout.append(x) for x in host.stdout], daemon=True).start()
        threading.Thread(target=lambda: [herr.append(x) for x in host.stderr], daemon=True).start()

        def stop_host():
            if host.poll() is None:
                host.stdin.close()
                try:
                    host.wait(10)
                except subprocess.TimeoutExpired:
                    host.kill()
        self.addCleanup(stop_host)
        self.assertTrue(wait(lambda: any(x.startswith("READY ") for x in hout) or host.poll() is not None, 30),
                        "".join(herr)[-2000:])
        ready = json.loads(next(x for x in hout if x.startswith("READY "))[6:])
        self.assertEqual(ready["reason"], "ready", "".join(herr)[-2000:])
        self.assertEqual(ready["outside_lib"], [])                          # tout vient de l'installation
        self.assertTrue({"xtv_gateway", "x_account.tv", "x_official.transport", "opentv_pi.xaccountlink"}
                        <= set(ready["modules"]), ready["modules"])
        tv = "http://127.0.0.1:%d/tv" % ready["tv_port"]
        clip = os.path.join(d, "x.mp4")
        subprocess.run([FFMPEG, "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=25", "-f", "lavfi",
                        "-i", "sine=frequency=440:sample_rate=48000", "-t", "8", "-c:v", "libx264", "-pix_fmt",
                        "yuv420p", "-c:a", "aac", "-movflags", "+faststart", "-shortest", clip], check=True, timeout=120)
        shots = os.environ.get("OPENTV_TEST_SHOT_DIR")
        if not shots or os.path.abspath(shots).startswith(REPO + os.sep):
            shots = tmp(self)
        cfg = {"chrome": full_chrome(), "tv": tv, "clip": clip, "shots": shots,
               "profile": tempfile.mkdtemp(prefix="otvxlink-prof", dir="/tmp")}
        node = NodeDriver(self, os.path.join(PI4, "tests", "e2e_x_account_link.js"), cfg)
        line = node.line
        tokens = os.path.join(o.state, "x-oauth-tokens.json")

        # 1. non relié : « Connecter » au focus, aucun appel à X, aucun port
        u = line("DISCONNECTED ", timeout=90)
        self.assertEqual((u["focus"], u["buttons"], u["videos"]), ("connect", ["connect", "home"], 0))
        self.assertIn("Rien n’est tapé sur la télé", u["text"])
        self.assertEqual(u["api"], ["/api/x/account|GET"])                  # le fil n'est même pas demandé
        self.assertEqual((o.x.log, o.listener_open()), ([], False))

        # 2. OK Connecter : QR LOCAL de l'URL officielle, décodé depuis la capture plein écran
        node.send("CONNECT")
        q1 = line("QR1 ", timeout=30)
        self.assertEqual((q1["focus"], q1["api"]), ("cancel", ["/api/x/account/connect|POST", "/api/x/account|GET"]))
        self.assertGreaterEqual(q1["cell"], 5)                               # ≥ 5 px/module à 1080p
        url1 = decode_qr(q1["full"])
        self.assertIsNotNone(url1, q1)
        self.assertTrue(url1.startswith("https://x.com/i/oauth2/authorize?"), url1)
        qs = urllib.parse.parse_qs(url1.split("?", 1)[1], strict_parsing=True)
        self.assertEqual({k: v[0] for k, v in qs.items() if k not in ("state", "code_challenge")},
                         {"response_type": "code", "client_id": LB.CLIENT_ID, "redirect_uri": o.redirect,
                          "scope": "offline.access tweet.read users.read", "code_challenge_method": "S256"})
        self.assertEqual((len(qs["state"][0]), len(qs["code_challenge"][0])), (43, 43))
        self.assertTrue(o.listener_open())                                   # retour HTTPS ouvert PENDANT le QR
        self.assertIn("Expire dans", q1["text"])
        self.assertEqual(o.x.log, [])                                         # la télé n'a rien envoyé à X

        # 3. OK Annuler : retour HTTPS fermé, l'ancien QR ne mène plus nulle part
        node.send("CANCEL")
        c = line("CANCELLED ", timeout=30)
        self.assertIn("Connexion annulée", c["text"])
        self.assertEqual(c["focus"], "connect")
        self.assertTrue(wait(lambda: not o.listener_open()))
        st_x, cb, _ = o.phone(url1)
        self.assertEqual(st_x, 302)
        self.assertIsInstance(cb, OSError)
        self.assertEqual((o.x.oauth.token_calls, os.path.exists(tokens)), ([], False))

        # 4. nouveau QR, le téléphone approuve chez X, callback TLS
        node.send("CONNECT")
        q2 = line("QR2 ", timeout=30)
        url2 = decode_qr(q2["full"])
        self.assertTrue(url2 and url2 != url1 and url2.startswith("https://x.com/i/oauth2/authorize?"))
        res = o.phone(url2)
        self.assertEqual(res[:2], (302, 200), res)
        self.assertIn("OpenTV est relié", res[2])
        node.send("LINKED")
        lk = line("LINKED ", timeout=30)
        self.assertIn("aucun budget d’API", lk["text"])
        self.assertIn("aucun coût", lk["text"])
        self.assertEqual((lk["focus"], lk["buttons"]), ("home", ["retry", "home", "disconnect"]))
        self.assertEqual(lk["second"][0], 409)                               # pas de second compte
        self.assertNotIn("/api/x/feed|GET", lk["api"])                       # budget à zéro : fil jamais demandé
        self.assertEqual(o.api_calls(), [])                                   # aucune requête API (seul l'échange OAuth)
        self.assertEqual([c.get("grant_type") for c in o.x.oauth.token_calls], ["authorization_code"])
        self.assertTrue(wait(lambda: not o.listener_open()))
        self.assertEqual(oct(os.stat(tokens).st_mode & 0o777), "0o600")
        # commande d'administration INSTALLÉE (sudo -u opentv au salon) : état sans secret, aucun réseau
        n_log = len(o.x.log)
        cli = subprocess.run([sys.executable, "-I", os.path.join(root, "opt/opentv/bin/opentv-pi"), "--env",
                              os.path.join(d, "absent.env"), "x-account", "status"], capture_output=True, text=True,
                             timeout=60, env={"PATH": os.environ.get("PATH", ""), "OPENTV_X_ACCOUNT_CONFIG": o.config})
        self.assertEqual(cli.returncode, 0, cli.stderr)
        rep = json.loads(cli.stdout)
        self.assertEqual((rep["account"]["state"], rep["api"]["enabled"]), ("connected", False))
        self.assertEqual(len(o.x.log), n_log)
        for x in o.secrets():
            self.assertNotIn(x, cli.stdout + cli.stderr)

        # 5. opt-in privé du propriétaire -> fil réel (HTTPS faux X), vidéo du CDN de X servie localement
        o.budget(20)
        node.send("BUDGET")
        fd = line("FEED ", timeout=60)
        self.assertEqual((fd["retryFocus"], fd["badge"], fd["menu"]), ("retry", "Compte", "Compte X"))
        self.assertEqual(fd["posts"][:2], ["1900000000000000001", "1900000000000000002"])
        self.assertTrue(any("NASA" in a for a in fd["authors"]), fd["authors"])
        self.assertTrue(any(v["src"] == "https://video.twimg.com/hi.mp4" and v["rs"] >= 2 for v in fd["videos"]),
                        fd["videos"])
        self.assertEqual(sorted(fd["caps"]), ["bookmark:disabled", "like:phone"])   # aucune écriture consentie
        self.assertEqual(fd["shortcut"], "phone")
        self.assertEqual(decode_qr(fd["phone"]), "https://x.com/intent/like?tweet_id=1900000000000000001")
        self.assertEqual(fd["returned"], ["1900000000000000001", "phone", 0])
        self.assertEqual(fd["phoneRequests"], [])
        paths = [e[2] for e in o.api_calls()]
        self.assertEqual(len(paths), 2, paths)
        self.assertEqual(o.mutations(), [])

        # 6. Compte X -> Déconnecter (confirmation, Annuler au focus) -> révocation
        node.send("DISCONNECT")
        g = line("GONE ", timeout=60)
        self.assertEqual(g["steps"][0], "otx-refresh is-focus")
        self.assertEqual(g["steps"][2], "menu")                             # → : « Compte X » de l'en-tête
        self.assertEqual(g["steps"][3], "stay")                             # menu : « Revenir au fil » au focus
        self.assertIn("Compte X relié à cette télé", g["steps"][4])
        self.assertEqual(g["steps"][5], "disconnect")
        self.assertEqual(g["steps"][6], "back")                             # confirmation : « Annuler » au focus
        self.assertEqual(g["steps"][7], "confirm")
        self.assertIn("révoqués chez X", g["confirmText"])
        self.assertNotIn("/api/x/account/disconnect|POST", g["midApi"])     # rien avant le 2e OK confirmé
        self.assertIn("Compte déconnecté", g["text"])
        self.assertEqual((g["focus"], g["videos"]), ("connect", 0))
        self.assertEqual(g["api"].count("/api/x/account/disconnect|POST"), 1)
        self.assertFalse(os.path.exists(tokens))
        self.assertEqual(len(o.x.oauth.revoked), 2)
        node.send("HOME")
        h = line("HOME ", timeout=30)
        self.assertEqual((h["focus"], h["url"]), ("home", "/tv"))

        out = node.finish()
        self.assertEqual(node.leftovers(), [])
        self.assertEqual(out["pageErrors"], [])
        self.assertEqual([x for x in out["aborted"] if not x.startswith("https://img.example/")], [],
                         "aucune requête hors boucle locale (hors CDN vidéo servi localement, affiches de /tv)")
        self.assertEqual(sorted(set(out["twimg"])), ["/g.mp4", "/hi.mp4"])   # vidéo + GIF du fil
        self.assertEqual([r for r in out["requests"]                         # la télé ne contacte jamais X
                          if r.startswith(("https://x.com", "https://api.x.com", "https://twitter.com"))], [])
        stop_host()
        bye = [x for x in hout if x.startswith("BYE ")]
        self.assertEqual(json.loads(bye[0][4:])["outbound"], [])
        # aucun jeton, code, verifier ni secret client : navigateur (requêtes, corps /api/x/*, textes) et journaux
        sec = o.secrets()
        self.assertGreaterEqual(len(sec), 5)
        blobs = {"navigateur": json.dumps(out), "journal service": "".join(hout), "stderr service": "".join(herr),
                 "node": node.stderr()}
        for where, blob in blobs.items():
            for x in sec:
                self.assertNotIn(x, blob, where)
        logged = [json.loads(x[4:]) for x in hout if x.startswith("LOG ")]
        ops = [(e.get("op"), e.get("outcome")) for e in logged if e["event"] == "x_account"]
        self.assertEqual(ops, [("connect", "ok"), ("cancel", "ok"), ("connect", "ok"), ("connect", "already_connected"),
                               ("disconnect", None)])
        print("\n[x-account-link e2e] QR %d modules, %d px/module ; requêtes API=%d ; révocations=%d" % (
            q1["modules"], q1["cell"], len(paths), len(o.x.oauth.revoked)))


if __name__ == "__main__":
    unittest.main()