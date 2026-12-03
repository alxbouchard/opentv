"""OAuth 2.0 X (authorization code + PKCE S256) délégué au téléphone ; jetons gardés côté serveur.

Machine à états (une seule demande à la fois) :
  disconnected --begin()--> pending --callback(state OK)--> exchanging --> connected | disconnected(+raison)
  pending --TTL/cancel()--> disconnected ;  connected --refresh invalid_grant--> disconnected(reconnect_required)
  connected --disconnect()--> disconnected (fichier supprimé d'abord, puis révocation officielle best effort)

- `state` (256 bits) et `code_verifier` (256 bits) ne quittent jamais ce processus, sauf `state` et le défi S256
  dans l'URL d'autorisation affichée en QR sur la télé (c'est leur rôle). Le défi est toujours S256, jamais `plain`.
- Usage unique : le premier callback portant le bon `state` consomme la demande, quel que soit le résultat ;
  un `state` faux ne consomme rien (aucun déni de service par un tiers qui ne voit pas l'écran).
- Échange du code immédiatement dans le callback (le code X expire en 30 s), une seule fois, sans nouvelle tentative.
- `token_source()` ne fait AUCUN appel réseau (contrat de `XOfficialProvider.capabilities`) ; le rafraîchissement
  se fait seulement par `ensure_fresh()`, appelé par l'hôte avant une lecture/action, au plus une tentative / 30 s.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
import threading
import time
import urllib.parse
from dataclasses import dataclass, field
from typing import Callable, Dict, Optional

from x_official import Credential
from x_official.transport import HttpRequest, HttpResponse, TransportError

from .config import AUTHORIZE_URL, REVOKE_URL, SCOPES_FEED, TOKEN_URL, OAuthSettings
from .store import StoreError, TokenSet, TokenStore, parse_scope, valid_token

CONNECTED, DENIED, EXPIRED, INVALID, NO_PENDING, FAILED, INSUFFICIENT_SCOPE = (
    "connected", "denied", "expired", "invalid", "no_pending", "failed", "insufficient_scope")

REFRESH_SKEW_S = 300.0        # rafraîchir 5 min avant l'expiration annoncée
REFRESH_MIN_INTERVAL_S = 30.0  # borne d'egress : une tentative de refresh au plus toutes les 30 s
_CODE = re.compile(r"^[A-Za-z0-9._~\-]{1,1024}$")
_STATE = re.compile(r"^[A-Za-z0-9_\-]{43}$")
CALLBACK_KEYS_OK = frozenset({"state", "code"})
CALLBACK_KEYS_ERR = frozenset({"state", "error"})
CALLBACK_KEYS_OPTIONAL = frozenset({"error_description", "error_uri"})


def b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def s256(verifier: str) -> str:
    """RFC 7636 §4.2 : BASE64URL(SHA256(ASCII(code_verifier)))."""
    return b64url(hashlib.sha256(verifier.encode("ascii")).digest())


@dataclass
class _Pending:
    state: str = field(repr=False)
    verifier: str = field(repr=False)
    deadline: float = 0.0
    authorize_url: str = field(default="", repr=False)


class AccountManager:
    def __init__(self, settings: OAuthSettings, store: TokenStore, oauth_transport, *,
                 monotonic: Callable[[], float] = time.monotonic, wallclock: Callable[[], float] = time.time,
                 listener=None, timeout_s: float = 10.0):
        self.settings = settings
        self.store = store
        self._transport = oauth_transport
        self._mono, self._wall = monotonic, wallclock
        self._listener = listener          # objet avec open()/close() idempotents (callback HTTPS) ou None
        self._timeout = timeout_s
        self._lock = threading.Lock()
        self._refresh_lock = threading.Lock()
        self._pending: Optional[_Pending] = None
        self._exchanging = False
        self._last_refresh_attempt: Optional[float] = None
        self._reason: Optional[str] = None
        self._tokens: Optional[TokenSet] = store.load()   # StoreError => refus de démarrer (permissions à corriger)

    # ------------------------------------------------------------------ état
    @property
    def connected(self) -> bool:
        with self._lock:
            return self._tokens is not None

    def _expire_locked(self) -> bool:
        if self._pending is not None and self._mono() >= self._pending.deadline:
            self._pending = None
            self._reason = EXPIRED
            return True
        return False

    def _maybe_close(self) -> None:
        with self._lock:
            idle = self._pending is None and not self._exchanging
        if idle and self._listener is not None:
            self._listener.close()

    def status(self) -> Dict[str, object]:
        """Vue pour la télé : jamais de jeton, de verifier ni de code."""
        with self._lock:
            expired = self._expire_locked()
            if self._tokens is not None:
                out = {"state": "connected", "scopes": sorted(self._tokens.scopes),
                       "offline": self._tokens.refresh_token is not None}
            elif self._exchanging:
                out = {"state": "exchanging"}
            elif self._pending is not None:
                out = {"state": "pending", "authorizeUrl": self._pending.authorize_url,
                       "expiresIn": max(0, int(self._pending.deadline - self._mono())),
                       "scopes": sorted(self.settings.scopes)}
            else:
                out = {"state": "disconnected", "reason": self._reason}
        if expired:
            self._maybe_close()
        return out

    # ------------------------------------------------------------------ autorisation
    def authorize_url(self, state: str, challenge: str) -> str:
        q = [("response_type", "code"), ("client_id", self.settings.client_id),
             ("redirect_uri", self.settings.redirect_uri), ("scope", " ".join(sorted(self.settings.scopes))),
             ("state", state), ("code_challenge", challenge), ("code_challenge_method", "S256")]
        return AUTHORIZE_URL + "?" + urllib.parse.urlencode(q, quote_via=urllib.parse.quote, safe="")

    def begin(self) -> Dict[str, object]:
        with self._lock:
            self._expire_locked()
            if self._tokens is not None:
                return {"error": "already_connected"}
            if self._exchanging:
                return {"error": "busy"}
        if self._listener is not None:
            try:
                self._listener.open()
            except Exception:
                return {"error": "callback_unavailable"}
        state, verifier = b64url(secrets.token_bytes(32)), b64url(secrets.token_bytes(32))
        with self._lock:
            if self._tokens is not None or self._exchanging:
                return {"error": "busy"}
            p = _Pending(state, verifier, self._mono() + self.settings.pending_ttl_s)
            p.authorize_url = self.authorize_url(state, s256(verifier))
            self._pending = p        # remplace (et invalide) toute demande précédente
            self._reason = None
            return {"authorizeUrl": p.authorize_url, "expiresIn": int(self.settings.pending_ttl_s)}

    def cancel(self) -> None:
        with self._lock:
            if self._pending is not None:
                self._pending = None
                self._reason = "cancelled"
        self._maybe_close()

    def handle_callback(self, params: Dict[str, str]) -> str:
        """Appelé par le listener HTTPS avec la requête déjà analysée (clés uniques). Retourne un résultat."""
        with self._lock:
            p = self._pending
            if p is None:
                return NO_PENDING
            st = params.get("state") if isinstance(params, dict) else None
            if not isinstance(st, str) or not _STATE.match(st) or not hmac.compare_digest(st, p.state):
                return INVALID                        # ne consomme pas la demande
            self._pending = None                      # usage unique, quel que soit le résultat
            keys = frozenset(params) - CALLBACK_KEYS_OPTIONAL
            code = params.get("code")
            if self._mono() >= p.deadline:
                outcome = EXPIRED
            elif keys == CALLBACK_KEYS_ERR:
                outcome = DENIED
            elif keys != CALLBACK_KEYS_OK or not isinstance(code, str) or not _CODE.match(code):
                outcome = FAILED
            else:
                outcome = None
                self._exchanging = True
            if outcome is not None:
                self._reason = outcome
        if outcome is not None:
            self._maybe_close()
            return outcome
        try:
            outcome, tokens = self._exchange(code, p.verifier)
        except Exception:
            outcome, tokens = FAILED, None
        with self._lock:
            self._exchanging = False
            if tokens is not None:
                self._tokens = tokens
                self._reason = None
            else:
                self._reason = outcome
        self._maybe_close()
        return outcome

    # ------------------------------------------------------------------ requêtes OAuth
    def _post(self, url: str, form) -> HttpResponse:
        s = self.settings
        headers = [("Content-Type", "application/x-www-form-urlencoded"), ("Accept", "application/json"),
                   ("User-Agent", "OpenTV-x-account/1")]
        if s.confidential:
            basic = base64.b64encode(f"{s.client_id}:{s.client_secret}".encode("utf-8")).decode("ascii")
            headers.append(("Authorization", "Basic " + basic))
        else:
            form = list(form) + [("client_id", s.client_id)]
        body = urllib.parse.urlencode(form).encode("ascii")
        resp = self._transport(HttpRequest("POST", url, tuple(headers), body, self._timeout))
        if not isinstance(resp, HttpResponse):
            raise TransportError("bad_transport_response")
        return resp

    def _parse_tokens(self, resp: HttpResponse, previous: Optional[TokenSet] = None) -> Optional[TokenSet]:
        if resp.status != 200:
            return None
        try:
            j = json.loads(resp.body.decode("utf-8"))
        except Exception:
            return None
        if not isinstance(j, dict) or not isinstance(j.get("token_type"), str) or j["token_type"].lower() != "bearer":
            return None
        exp = j.get("expires_in")
        if type(exp) is not int or not (1 <= exp <= 86400) or not valid_token(j.get("access_token")):
            return None
        scopes = parse_scope(j.get("scope"))
        if scopes is None:
            return None                                  # on ne devine jamais les droits accordés
        refresh = j.get("refresh_token")
        if refresh is None and previous is not None:
            refresh = previous.refresh_token
        if refresh is not None and not valid_token(refresh):
            return None
        return TokenSet(j["access_token"], self._wall() + exp, scopes, refresh)

    def _exchange(self, code: str, verifier: str):
        form = [("code", code), ("grant_type", "authorization_code"), ("redirect_uri", self.settings.redirect_uri),
                ("code_verifier", verifier)]
        try:
            resp = self._post(TOKEN_URL, form)
        except TransportError:
            return FAILED, None
        tokens = self._parse_tokens(resp)
        if tokens is None:
            return FAILED, None
        if not SCOPES_FEED <= tokens.scopes:
            self._revoke_all(tokens)                     # droits insuffisants : rien n'est gardé
            return INSUFFICIENT_SCOPE, None
        try:
            self.store.save(tokens)
        except (OSError, StoreError):
            self._revoke_all(tokens)
            return FAILED, None
        return CONNECTED, tokens

    def _revoke(self, token: str) -> bool:
        try:
            return self._post(REVOKE_URL, [("token", token)]).status == 200
        except TransportError:
            return False

    def _revoke_all(self, t: TokenSet) -> bool:
        ok = True
        for tok in (t.refresh_token, t.access_token):
            if tok is not None:
                ok = self._revoke(tok) and ok
        return ok

    # ------------------------------------------------------------------ jetons
    def token_source(self) -> Optional[Credential]:
        """Pour XOfficialProvider : mémoire seulement, aucun réseau. None si absent ou expiré."""
        with self._lock:
            t = self._tokens
        if t is None or self._wall() >= t.expires_at - 5:
            return None
        return Credential(t.access_token, t.scopes)

    def _drop_locked(self, reason: str) -> None:
        self._tokens = None
        self._reason = reason
        try:
            self.store.clear()
        except OSError:
            pass

    def ensure_fresh(self) -> bool:
        """Jeton utilisable après l'appel ? Au plus UNE requête de refresh, et pas plus d'une par 30 s."""
        with self._refresh_lock:
            with self._lock:
                t = self._tokens
            if t is None:
                return False
            now = self._wall()
            if t.expires_at - now > REFRESH_SKEW_S:
                return True
            usable = now < t.expires_at - 5
            if t.refresh_token is None:
                if not usable:
                    with self._lock:
                        self._drop_locked("reconnect_required")
                return usable
            mono = self._mono()
            if self._last_refresh_attempt is not None and mono - self._last_refresh_attempt < REFRESH_MIN_INTERVAL_S:
                return usable
            self._last_refresh_attempt = mono
            try:
                resp = self._post(TOKEN_URL, [("refresh_token", t.refresh_token), ("grant_type", "refresh_token")])
            except TransportError:
                return usable
            if resp.status in (400, 401):
                with self._lock:
                    if self._tokens is t:
                        self._drop_locked("reconnect_required")
                return False
            new = self._parse_tokens(resp, previous=t)
            if new is None or not SCOPES_FEED <= new.scopes:
                return usable
            try:
                self.store.save(new)
            except (OSError, StoreError):
                # Refresh token probablement tourné et non persisté : garder en mémoire, signaler.
                with self._lock:
                    self._reason = "store_write_failed"
            with self._lock:
                if self._tokens is t:
                    self._tokens = new
            return True

    def disconnect(self) -> Dict[str, object]:
        with self._refresh_lock:
            with self._lock:
                t, self._tokens = self._tokens, None
                self._pending = None
                self._reason = "disconnected"
                self.store.clear()                   # local d'abord : rien ne reste même si X ne répond pas
        self._maybe_close()
        if t is None:
            return {"state": "disconnected", "remoteRevoked": None}
        return {"state": "disconnected", "remoteRevoked": self._revoke_all(t)}
