"""Banc HERMÉTIQUE du compte X de la tuile X (mode compte) : propriétaire fictif, faux X en TLS sur 127.0.0.1.

Réutilise le banc d'apps/x-tv/account/tests/loopback.py (AC de test openssl, FakeX TLS : x.com/i/oauth2/authorize
avec consentement FIXTURE, api.x.com/2/oauth2/token|revoke, routes v2 du FakeX de l'adaptateur). Rien ne quitte la
machine : chaque nom est épinglé sur 127.0.0.1 et le certificat est vérifié pour CE nom (SNI réel). Le transport du
service est le VRAI UrllibTransport (seule la résolution change). Aucun compte, jeton, consentement ni coût réels.

`Owner` écrit, comme le ferait Alex sur la Pi, les fichiers privés (0600/0700, hors dépôt) que lit la fabrique de
production (xaccountlink.build) : x-account.json, secret client, certificat + clé TLS de tv.opentv.test, state_dir.
"""
import importlib.util
import json
import os
import shutil
import socket
import tempfile
import time

from tests._common import ROOT

ACCOUNT_TESTS = os.path.join(ROOT, "apps", "x-tv", "account", "tests")
LOOPBACK_PY = os.path.join(ACCOUNT_TESTS, "loopback.py")


def loopback():
    """Module loopback.py du banc du compte (chargé par chemin : il insère apps/x-tv/provider dans sys.path)."""
    spec = importlib.util.spec_from_file_location("xtv_account_loopback", LOOPBACK_PY)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class MonoClock:
    @property
    def t(self):
        return time.monotonic()


class Owner:
    """Fichiers du propriétaire + faux X. `secret` : client confidentiel (Basic) comme l'app « Web App » conseillée."""

    def __init__(self, tc, lb, pki, *, features=None, secret=True, tailnet=None):
        """`tailnet=(IPv4 Pi, IPv4 téléphone)` FICTIVES (lb.TS_*) : mode explicite `tailscale_ipv4`."""
        self.lb, self.pki = lb, pki
        self.dir = tempfile.mkdtemp(prefix="otvxown", dir="/tmp")
        os.chmod(self.dir, 0o700)
        tc.addCleanup(shutil.rmtree, self.dir, True)
        self.state = os.path.join(self.dir, "state")
        os.mkdir(self.state, 0o700)
        self.cbport = lb.free_port()
        self.redirect = "https://%s:%d/x/oauth/callback" % (lb.TV_HOST, self.cbport)
        self.x = lb.FakeXServer(pki, MonoClock(), callbacks={self.redirect},
                                secret=lb.CLIENT_SECRET if secret else None)
        tc.addCleanup(self.x.close)
        self.issued = []                                   # tout jeton émis par le faux X (recherche de fuite)
        real_issue = self.x.oauth._issue

        def issue(scopes):
            body = real_issue(scopes)
            self.issued += [body["access_token"]] + ([body["refresh_token"]] if "refresh_token" in body else [])
            return body
        self.x.oauth._issue = issue
        cert, key = pki.certs[lb.TV_HOST]
        self.cert, self.key = self._copy(cert, "tls.pem"), self._copy(key, "tls.key")
        self.bind = tailnet[0] if tailnet else "127.0.0.1"
        cfg = {"version": 1, "client_id": lb.CLIENT_ID, "redirect_uri": self.redirect, "callback_bind": self.bind,
               "callback_port": self.cbport, "tls_cert_file": self.cert, "tls_key_file": self.key,
               "state_dir": self.state, "features": dict(features or {"offline_access": True})}
        if tailnet:
            cfg.update(callback_mode="tailscale_ipv4", callback_peer_ipv4=tailnet[1])
        if secret:
            cfg["client_secret_file"] = self._write("client-secret", lb.CLIENT_SECRET.encode())
        self.cfg = cfg
        self.config = self._write("x-account.json", json.dumps(cfg).encode())
        self.pins = {"x.com": self.x.port, "api.x.com": self.x.port, lb.TV_HOST: self.cbport}
        self.cctx = pki.client_context()

    def _write(self, name, data, mode=0o600):
        p = os.path.join(self.dir, name)
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        return p

    def _copy(self, src, name):
        with open(src, "rb") as f:
            return self._write(name, f.read())

    def rewrite(self, cfg):
        """Remplace x-account.json (0600) par `cfg` (refus de configuration)."""
        os.unlink(self.config)
        self.config = self._write("x-account.json", json.dumps(cfg).encode())

    def transport(self):
        """Le VRAI UrllibTransport, résolution épinglée sur la boucle locale (seule couture de test)."""
        return self.lb.real_transport({"api.x.com": self.x.port}, self.cctx)

    def budget(self, n):
        p = os.path.join(self.state, "x-api-budget.json")
        if os.path.exists(p):
            os.unlink(p)
        if n is not None:
            self._write(os.path.join("state", "x-api-budget.json"),
                        json.dumps({"version": 1, "api_enabled": True, "max_requests_per_utc_day": n}).encode())

    # ------------------------------------------------------------------ le téléphone
    def phone(self, authorize_url, src=None):
        """Le navigateur du téléphone : ouvre l'URL du QR chez (le faux) X, suit la redirection vers le callback.
        `src` : IPv4 source du téléphone sur le tailnet fictif (callback vers `self.bind`).
        -> (statut X, statut callback | exception, texte de la page du callback)."""
        st, h, _ = self.lb.phone_get(authorize_url, self.pins, self.cctx)
        if st != 302:
            return st, None, ""
        try:
            if src is None:
                st2, _, body = self.lb.phone_get(h["location"], self.pins, self.cctx)
            else:
                st2, _, body = self.lb.sourced_get(h["location"], src, self.bind, self.cctx)
        except OSError as e:
            return st, e, ""
        return st, st2, body.decode("utf-8", "replace")

    def listener_open(self):
        s = socket.socket()
        s.settimeout(1)
        try:
            return s.connect_ex((self.bind, self.cbport)) == 0
        finally:
            s.close()

    def secrets(self):
        """Valeurs qui ne doivent JAMAIS apparaître côté télé ni dans un journal."""
        out = set(self.issued) | {self.lb.CLIENT_SECRET}
        for c in self.x.oauth.token_calls:
            for k in ("code", "code_verifier", "refresh_token"):
                if c.get(k):
                    out.add(c[k])
        return {s for s in out if s and len(s) >= 8}

    def api_calls(self):
        return self.x.api_calls()

    def mutations(self):
        return [e for e in self.api_calls() if e[0] in ("POST", "DELETE")]
