"""Callback OAuth en mode explicite `tailscale_ipv4` : UNE IPv4 Tailscale d'écoute, UNE IPv4 source admise.

Adresses FICTIVES seulement (tests/loopback.py : 100.64.0.10 « Pi », .20 « téléphone », .30 « autre appareil »), jamais
celles d'un vrai appareil. Trois niveaux :
  - prédicats + chargeur de configuration (partout) : couple exact, refus partiel/hybride, mode historique inchangé ;
  - serveur réel sur 127.0.0.1 (partout) : le filtre de source agit AVANT la poignée de main TLS ;
  - chaîne complète (QR -> faux X -> callback HTTPS depuis la source exacte -> échange PKCE -> fermeture) sur les
    IPv4 fictives : seulement si elles sont LOCALES (conteneur Linux `--network none` qui les ajoute à `lo`), sinon
    sautée AVANT toute connexion. Toute connexion hors boucle locale / adresses fixtures locales fait échouer le module.

Lancer depuis apps/x-tv/account : python3 -I -m unittest tests.test_callback_tailscale
"""
from __future__ import annotations

import ipaddress
import json
import os
import pathlib
import shutil
import socket
import ssl
import tempfile
import threading
import unittest
import urllib.parse

from tests import loopback as lb
from tests.loopback import (CLIENT_ID, TS_ABSENT, TS_FIXTURE, TS_OTHER, TS_PHONE, TS_PI, TV_HOST, FakeXServer, TestPKI,
                            addresses_local, free_port, phone_get, raw_bytes_from, real_transport, sourced_get)

import host as account_host
from x_account import OAuthSettings, minimal_scopes
from x_account.assembly import compose, load_owner_config
from x_account.callback import (PRIVATE_NETS, TAILSCALE_IPV4, CallbackListener, _Rate, _Server, bind_address,
                                peer_allowed, server_tls_context, source_allowed, tailscale_pair)
from x_account.oauth import CONNECTED
from x_account.store import TOKENS_FILE

_real_connect, _real_connect_ex = socket.socket.connect, socket.socket.connect_ex
OUTBOUND = []
PKI = None
TAILNET_LOCAL = False


def _check(addr):
    host = addr[0] if isinstance(addr, tuple) else addr
    try:
        ok = ipaddress.ip_address(host).is_loopback or (TAILNET_LOCAL and host in TS_FIXTURE)
    except ValueError:
        ok = False
    if not ok:
        OUTBOUND.append(host)
        raise PermissionError("connexion hors boucle locale interdite")


def setUpModule():
    global PKI, TAILNET_LOCAL
    TAILNET_LOCAL = addresses_local()             # bind seulement : aucun paquet
    socket.socket.connect = lambda self, a: (_check(a), _real_connect(self, a))[1]
    socket.socket.connect_ex = lambda self, a: (_check(a), _real_connect_ex(self, a))[1]
    PKI = TestPKI()


def tearDownModule():
    socket.socket.connect, socket.socket.connect_ex = _real_connect, _real_connect_ex
    shutil.rmtree(PKI.dir, ignore_errors=True)
    assert not OUTBOUND, OUTBOUND


def _private_dir(tc):
    d = pathlib.Path(tempfile.mkdtemp(prefix="xtv-ts-"))
    os.chmod(d, 0o700)
    tc.addCleanup(shutil.rmtree, d, True)
    return d


# =========================================================================================================== prédicats
class Predicates(unittest.TestCase):
    def test_pair_exact_distinct_device_ipv4(self):
        self.assertEqual(tailscale_pair(TS_PI, TS_PHONE),
                         (ipaddress.IPv4Address(TS_PI), ipaddress.IPv4Address(TS_PHONE)))
        tailscale_pair("100.64.0.1", "100.127.255.254")                        # bornes utilisables
        bad = [
            (TS_PI, TS_PI),                                                    # même adresse
            ("192.168.2.50", TS_PHONE), ("127.0.0.1", TS_PHONE), ("10.0.0.2", TS_PHONE),   # hybride : écoute LAN/boucle
            (TS_PI, "10.99.0.60"), (TS_PI, "127.0.0.1"),                     # source LAN/boucle
            ("fd7a:115c:a1e0::1", TS_PHONE), (TS_PI, "fd7a:115c:a1e0::2"),     # IPv6 (ULA Tailscale) : mode historique
            (TS_PI, "::ffff:100.64.0.20"),                                     # IPv4 mappée
            (TS_PI, "100.64.0.0/10"), (TS_PI, TS_PHONE + "/32"), ("100.64.0.10/32", TS_PHONE),   # CIDR
            (TS_PI, [TS_PHONE]), (TS_PI, [TS_PHONE, TS_OTHER]), ([TS_PI], TS_PHONE),            # groupe
            (TS_PI, 1681915924), (TS_PI, None), (None, TS_PHONE), (TS_PI, True),
            (TS_PI, " 100.64.0.20"), (TS_PI, "100.64.0.20 "), (TS_PI, "100.064.0.20"), (TS_PI, "100.64.20"),
            (TS_PI, "phone.tailnet.ts.net"), (TS_PI, ""),
            (TS_PI, "100.63.255.255"), (TS_PI, "100.128.0.0"),                 # hors 100.64.0.0/10
            (TS_PI, "100.64.0.0"), (TS_PI, "100.127.255.255"),                 # réseau / diffusion
            (TS_PI, "100.100.100.100"), ("100.100.100.100", TS_PHONE),         # MagicDNS (service Tailscale)
            (TS_PI, "100.115.92.1"), (TS_PI, "100.115.93.200"),                # plage réservée ChromeOS VM
            (TS_PI, "0.0.0.0"), ("0.0.0.0", TS_PHONE), (TS_PI, "8.8.8.8"),
        ]
        for b, p in bad:
            with self.subTest(bind=b, peer=p), self.assertRaises(ValueError) as cm:
                tailscale_pair(b, p)
            msg = str(cm.exception).replace("(100.64.0.0/10)", "")             # seul texte fixe : la plage
            for v in (b, p):                                                   # message sans adresse configurée
                if isinstance(v, str) and v:
                    self.assertNotIn(v.strip(), msg)

    def test_peer_allowed_is_one_exact_address(self):
        peer = ipaddress.IPv4Address(TS_PHONE)
        self.assertTrue(peer_allowed(TS_PHONE, peer))
        for host in (TS_OTHER, TS_PI, "127.0.0.1", "10.99.0.60", "::ffff:100.64.0.20", "::1", "100.64.0.21",
                     "100.64.0.2", "100.64.0.200", "", None, peer):
            with self.subTest(host=host):
                self.assertFalse(peer_allowed(host, peer))

    def test_historical_predicates_unchanged(self):
        """Pas d'extension de source_allowed : 100.64.0.0/10 reste refusé en mode historique."""
        self.assertEqual([str(n) for n in PRIVATE_NETS],
                         ["10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8", "169.254.0.0/16",
                          "::1/128", "fc00::/7", "fe80::/10"])
        for h in (TS_PI, TS_PHONE, "100.64.0.1", "::ffff:100.64.0.20"):
            self.assertFalse(source_allowed(h), h)
            with self.assertRaises(ValueError):
                bind_address(h)
        self.assertTrue(source_allowed("10.99.0.60"))
        self.assertTrue(source_allowed("fd7a:115c:a1e0::2"))                  # ULA : déjà admis (inchangé)

    def test_listener_modes(self):
        s = OAuthSettings(CLIENT_ID, "https://tv.example.net:8443/x/oauth/callback")
        hist = CallbackListener("127.0.0.1", 0, lambda: None, s)
        self.assertEqual((str(hist.ip), hist.peer), ("127.0.0.1", None))
        ts = CallbackListener(TS_PI, 0, lambda: None, s, peer_ipv4=TS_PHONE)
        self.assertEqual((str(ts.ip), str(ts.peer)), (TS_PI, TS_PHONE))
        for b, p in (("127.0.0.1", TS_PHONE), ("192.168.2.50", TS_PHONE), ("::1", TS_PHONE), (TS_PI, TS_PI),
                     (TS_PI, "10.99.0.60"), (TS_PI, TS_PHONE + "/32")):
            with self.subTest(bind=b, peer=p), self.assertRaises(ValueError):
                CallbackListener(b, 0, lambda: None, s, peer_ipv4=p)
        with self.assertRaises(ValueError):                                    # historique : toujours refusé
            CallbackListener(TS_PI, 0, lambda: None, s)

    def test_open_hands_the_exact_pair_to_the_server(self):
        """Câblage listener -> serveur (sans ouvrir de socket) : le serveur reçoit l'IPv4 d'écoute ET la source."""
        import x_account.callback as cb
        seen = []

        class Probe:
            def __init__(self, *args):
                seen.append(args)
                raise OSError("sonde : aucun socket")
        s = OAuthSettings(CLIENT_ID, "https://tv.example.net:8443/x/oauth/callback")
        orig, cb._Server = cb._Server, Probe
        try:
            for bind, peer in ((TS_PI, TS_PHONE), ("127.0.0.1", None)):
                lst = CallbackListener(bind, 0, lambda: None, s, peer_ipv4=peer)
                lst.attach(object())
                with self.assertRaises(OSError):
                    lst.open()
                self.assertFalse(lst.is_open)
        finally:
            cb._Server = orig
        self.assertEqual([(str(a[0]), a[-1]) for a in seen],
                         [(TS_PI, ipaddress.IPv4Address(TS_PHONE)), ("127.0.0.1", None)])


# =========================================================================================================== chargeur
class Loader(unittest.TestCase):
    def setUp(self):
        self.d = _private_dir(self)
        self.base = {"version": 1, "client_id": CLIENT_ID, "redirect_uri": "https://tv.example.net:8443/x/oauth/callback",
                     "callback_bind": TS_PI, "callback_port": 8443, "tls_cert_file": str(self.d / "c.pem"),
                     "tls_key_file": str(self.d / "k.pem"), "state_dir": str(self.d), "features": {}}

    def load(self, cfg):
        p = self.d / "x-account.json"
        if p.exists():
            p.unlink()
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(json.dumps(cfg))
        return load_owner_config(p)

    def test_explicit_mode_returns_the_exact_pair(self):
        c = self.load(dict(self.base, callback_mode=TAILSCALE_IPV4, callback_peer_ipv4=TS_PHONE))
        self.assertEqual((c["callback_bind"], c["callback_peer_ipv4"], c["callback_port"]), (TS_PI, TS_PHONE, 8443))
        self.assertEqual(c["settings"].callback_host_header, "tv.example.net:8443")   # même Host/chemin qu'avant
        self.assertEqual(c["settings"].redirect.path, "/x/oauth/callback")

    def test_historical_mode_unchanged(self):
        c = self.load(dict(self.base, callback_bind="192.168.2.50"))
        self.assertEqual((c["callback_bind"], c["callback_peer_ipv4"]), ("192.168.2.50", None))

    def test_partial_hybrid_unknown_refused(self):
        m = {"callback_mode": TAILSCALE_IPV4}
        peer = {"callback_peer_ipv4": TS_PHONE}
        cases = [
            m,                                                                  # partiel : pas de source
            peer,                                                               # partiel : pas de mode
            {"callback_mode": None, **peer}, {"callback_mode": "", **peer},
            {"callback_mode": "tailscale", **peer}, {"callback_mode": "TAILSCALE_IPV4", **peer},
            {"callback_mode": "lan", **peer}, {"callback_mode": ["tailscale_ipv4"], **peer},
            {**m, "callback_peer_ipv4": None}, {**m, "callback_peer_ipv4": [TS_PHONE]},
            {**m, "callback_peer_ipv4": [TS_PHONE, TS_OTHER]}, {**m, "callback_peer_ipv4": "100.64.0.0/10"},
            {**m, "callback_peer_ipv4": TS_PHONE + "/32"}, {**m, "callback_peer_ipv4": TS_PI},
            {**m, **peer, "callback_bind": "192.168.2.50"},                     # hybride : écoute LAN
            {**m, **peer, "callback_bind": "127.0.0.1"},                        # hybride : boucle locale
            {**m, **peer, "callback_bind": "fd7a:115c:a1e0::1"},                # hybride : IPv6
            {**m, **peer, "callback_bind": "0.0.0.0"},
            {**m, **peer, "callback_peers": [TS_PHONE]},                        # clé inconnue (groupe)
            {**m, **peer, "callback_peer_cidr": "100.64.0.0/10"},
        ]
        for extra in cases:
            with self.subTest(extra=extra), self.assertRaises((ValueError, KeyError)):
                self.load(dict(self.base, **extra))
        cfg = dict(self.base, **m, **peer)
        del cfg["callback_bind"]
        with self.assertRaises(ValueError):
            self.load(cfg)

    def test_host_cli_refuses_hybrid_without_printing_addresses(self):
        import contextlib
        import io
        p = self.d / "x-account.json"
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(json.dumps(dict(self.base, callback_bind="192.168.2.50", callback_mode=TAILSCALE_IPV4,
                                    callback_peer_ipv4=TS_PHONE)))
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(account_host.main(["--config", str(p)]), 2)
        self.assertNotIn(TS_PHONE, err.getvalue())
        self.assertNotIn("192.168.2.50", err.getvalue())


# ============================================================================== filtre de source avant la poignée TLS
class _Recorder:
    def __init__(self):
        self.calls = []

    def handle_callback(self, params):
        self.calls.append(params)
        return CONNECTED


class BeforeHandshake(unittest.TestCase):
    """Serveur réel du listener sur 127.0.0.1 ; seule la politique de source varie (le constructeur public refuse
    la boucle locale en mode Tailscale : ce niveau prouve l'ORDRE filtre -> poignée de main, partout)."""

    def serve(self, peer):
        cert, key = PKI.certs[TV_HOST]
        ctx = server_tls_context(cert, key)
        hellos = []
        ctx.sni_callback = lambda sock, name, c: hellos.append(name)          # appelé pendant la poignée de main
        port = free_port()
        settings = OAuthSettings(CLIENT_ID, f"https://{TV_HOST}:{port}/x/oauth/callback")
        rec = _Recorder()
        srv = _Server(ipaddress.ip_address("127.0.0.1"), port, ctx, rec, settings, _Rate(30, lambda: 0.0), peer)
        threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        self.addCleanup(lambda: (srv.shutdown(), srv.server_close()))
        return port, hellos, rec

    def get(self, port, path="/x/oauth/callback?state=s&code=c", host=None):
        pins = {TV_HOST: port}
        return phone_get(f"https://{TV_HOST}:{port}{path}", pins, PKI.client_context(),
                         {"Host": host} if host else None)

    def test_non_peer_source_closed_before_tls(self):
        port, hellos, rec = self.serve(ipaddress.IPv4Address(TS_PHONE))         # 127.0.0.1 n'est pas le téléphone
        self.assertEqual(raw_bytes_from("127.0.0.1", "127.0.0.1", port), b"")   # aucun ServerHello
        with self.assertRaises((ssl.SSLError, ConnectionError, OSError)):
            self.get(port)
        self.assertEqual((hellos, rec.calls), ([], []))                         # poignée jamais commencée

    def test_exact_peer_gets_tls_and_same_guards(self):
        port, hellos, rec = self.serve(ipaddress.IPv4Address("127.0.0.1"))      # politique exacte (niveau interne)
        self.assertTrue(raw_bytes_from("127.0.0.1", "127.0.0.1", port).startswith(b"\x16\x03"))   # ServerHello
        self.assertEqual(self.get(port, host="evil.example")[0], 421)          # Host exact
        self.assertEqual(self.get(port, "/x/oauth/callback/?state=s&code=c")[0], 404)   # chemin exact
        self.assertEqual(self.get(port, "/x/oauth/callback?state=s&code=c&x=1")[0], 400)
        self.assertEqual(rec.calls, [])
        self.assertEqual(self.get(port)[0], 200)
        self.assertEqual(rec.calls, [{"state": "s", "code": "c"}])
        self.assertTrue(hellos)

    def test_historical_policy_still_accepts_loopback(self):
        port, hellos, rec = self.serve(None)
        self.assertEqual(self.get(port)[0], 200)
        self.assertEqual(len(rec.calls), 1)


# ================================================================== chaîne complète sur les IPv4 Tailscale fictives
class TailnetBench:
    def __init__(self, bind=TS_PI, peer=TS_PHONE):
        self.state = pathlib.Path(tempfile.mkdtemp(prefix="xtv-ts-state-"))
        os.chmod(self.state, 0o700)
        self.cbport = free_port()
        self.bind = bind
        self.redirect = f"https://{TV_HOST}:{self.cbport}/x/oauth/callback"
        self.settings = OAuthSettings(CLIENT_ID, self.redirect, scopes=minimal_scopes())
        self.clock = Clock()
        self.x = FakeXServer(PKI, self.clock, callbacks={self.redirect})
        self.cctx = PKI.client_context()
        transport = real_transport({"api.x.com": self.x.port}, self.cctx)
        cert, key = PKI.certs[TV_HOST]
        self.hellos = []

        def ctx_factory():
            ctx = server_tls_context(cert, key)
            ctx.sni_callback = lambda sock, name, c: self.hellos.append(name)
            return ctx
        self.listener = CallbackListener(bind, self.cbport, ctx_factory, self.settings, peer_ipv4=peer)
        self.ctx = compose(self.settings, state_dir=self.state, api_transport=transport, oauth_transport=transport,
                           listener=self.listener)
        self.pins = {"x.com": self.x.port, "api.x.com": self.x.port}

    def close(self):
        self.listener.close()
        self.listener.wait_closed()
        self.x.close()
        shutil.rmtree(self.state, ignore_errors=True)

    def callback_url(self):
        r = self.ctx.manager.begin()
        assert "authorizeUrl" in r, r
        st, h, _ = phone_get(r["authorizeUrl"], self.pins, self.cctx)          # le téléphone chez (faux) X
        assert st == 302, st
        return h["location"]

    def phone(self, url, src, headers=None):
        return sourced_get(url, src, self.bind, self.cctx, headers)


class Clock:
    t = 0.0


@unittest.skipUnless(addresses_local(), "IPv4 Tailscale fictives non locales (conteneur Linux requis)")
class TailnetEndToEnd(unittest.TestCase):
    def setUp(self):
        self.b = TailnetBench()
        self.addCleanup(self.b.close)

    def test_only_the_exact_phone_reaches_the_callback(self):
        loc = self.b.callback_url()
        u = urllib.parse.urlsplit(loc)
        self.assertEqual((u.hostname, u.port, u.path), (TV_HOST, self.b.cbport, "/x/oauth/callback"))
        for src in (TS_OTHER, TS_PI, "127.0.0.1"):                              # autre appareil, la Pi, boucle locale
            with self.subTest(src=src):
                self.assertEqual(raw_bytes_from(src, TS_PI, self.b.cbport), b"")
                with self.assertRaises((ssl.SSLError, ConnectionError, OSError)):
                    self.b.phone(loc, src)
        self.assertEqual((self.b.hellos, self.b.x.oauth.token_calls), ([], []))
        self.assertEqual(self.b.ctx.manager.status()["state"], "pending")      # rien n'a consommé la demande
        # même Host/chemin que le mode historique, pour la source admise
        self.assertEqual(self.b.phone(loc, TS_PHONE, {"Host": "evil.example"})[0], 421)
        self.assertEqual(self.b.phone(loc.replace("/callback?", "/callback/?"), TS_PHONE)[0], 404)
        self.assertEqual(self.b.x.oauth.token_calls, [])
        st, _, body = self.b.phone(loc, TS_PHONE)
        self.assertEqual(st, 200, body)
        self.assertIn("relié".encode(), body)
        self.assertEqual(len(self.b.x.oauth.token_calls), 1)
        call = self.b.x.oauth.token_calls[0]
        self.assertEqual((call["grant_type"], call["redirect_uri"]), ("authorization_code", self.b.redirect))
        self.assertEqual(oct(os.stat(self.b.state / TOKENS_FILE).st_mode & 0o777), "0o600")
        self.assertTrue(self.b.listener.wait_closed())                         # fermé dès la demande consommée
        self.assertFalse(self.b.listener.is_open)
        with self.assertRaises(OSError):
            self.b.phone(loc, TS_PHONE)

    def test_cancel_closes_the_tailnet_port(self):
        loc = self.b.callback_url()
        self.assertTrue(self.b.listener.is_open)
        self.b.ctx.manager.cancel()
        self.assertTrue(self.b.listener.wait_closed())
        with self.assertRaises(OSError):
            self.b.phone(loc, TS_PHONE)
        self.assertEqual(self.b.x.oauth.token_calls, [])

    def test_listens_only_on_the_pi_address(self):
        self.b.callback_url()
        for dst in ("127.0.0.1", TS_PHONE):                                     # aucune autre adresse locale
            s = socket.socket()
            s.settimeout(1)
            try:
                self.assertNotEqual(s.connect_ex((dst, self.b.cbport)), 0, dst)
            finally:
                s.close()


class AbsentAddress(unittest.TestCase):
    """Adresse Tailscale non attribuée à l'hôte (tailscaled arrêté, IP changée) : écoute impossible, rien envoyé."""

    def test_connect_is_callback_unavailable(self):
        b = TailnetBench(bind=TS_ABSENT)
        self.addCleanup(b.close)
        self.assertEqual(b.ctx.manager.begin(), {"error": "callback_unavailable"})
        self.assertFalse(b.listener.is_open)
        self.assertEqual(b.x.log, [])


if __name__ == "__main__":
    unittest.main()
