"""Réglages OAuth 2.0 (X) du compte OpenTV : client, redirection exacte, scopes minimaux.

Faits (docs.x.com, lus le 2026-12-03) : autorisation `https://x.com/i/oauth2/authorize`, jeton
`https://api.x.com/2/oauth2/token`, révocation `https://api.x.com/2/oauth2/revoke` ; grants = authorization code + PKCE
et refresh token (aucun device code) ; redirect_uri en correspondance EXACTE avec une Callback URL de l'app
(barre oblique finale comprise) ; `https://` en production (`http://127.0.0.1` seulement pour du développement local :
inutilisable depuis un téléphone, donc refusé ici) ; code d'autorisation valable 30 s ; jeton d'accès 2 h ;
`offline.access` => refresh token.
"""
from __future__ import annotations

import ipaddress
import re
import urllib.parse
from dataclasses import dataclass, field
from typing import FrozenSet, Optional

AUTHORIZE_URL = "https://x.com/i/oauth2/authorize"
TOKEN_URL = "https://api.x.com/2/oauth2/token"
REVOKE_URL = "https://api.x.com/2/oauth2/revoke"

SCOPES_FEED = frozenset({"tweet.read", "users.read"})   # /2/users/me + timeline antichronologique
_CLIENT_ID = re.compile(r"^[A-Za-z0-9_\-:.]{1,128}$")
_HOST = re.compile(r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
_PATH = re.compile(r"^/[A-Za-z0-9_\-./~]{0,200}$")


def minimal_scopes(*, offline_access: bool = True, like_read: bool = False, bookmark_read: bool = False,
                   bookmark_write: bool = False) -> FrozenSet[str]:
    """Scopes demandés = strict nécessaire aux fonctions activées. Jamais like.write (retiré du self-serve),
    jamais tweet.write, dm.*, follows.*, users.email…"""
    s = set(SCOPES_FEED)
    if offline_access:
        s.add("offline.access")   # sinon reconnexion par QR toutes les 2 h
    if like_read:
        s.add("like.read")
    if bookmark_read:
        s.add("bookmark.read")
    if bookmark_write:
        s.add("bookmark.write")
    return frozenset(s)


def validate_redirect_uri(uri: str) -> urllib.parse.SplitResult:
    """HTTPS, nom DNS (pas d'IP, pas de localhost), sans identifiants, requête ni fragment, chemin explicite."""
    if not isinstance(uri, str) or len(uri) > 300:
        raise ValueError("redirect_uri invalide")
    u = urllib.parse.urlsplit(uri)
    try:
        port = u.port
    except ValueError:
        raise ValueError("redirect_uri : port invalide") from None
    host = u.hostname or ""
    if u.scheme != "https":
        raise ValueError("redirect_uri : https exigé (jamais de HTTP sur le réseau local)")
    if u.username is not None or u.password is not None or u.query or u.fragment or "#" in uri or "?" in uri:
        raise ValueError("redirect_uri : ni identifiants, ni requête, ni fragment")
    try:
        ipaddress.ip_address(host.strip("[]"))
        is_ip = True
    except ValueError:
        is_ip = False
    if is_ip:
        raise ValueError("redirect_uri : nom DNS exigé (IP non supposée acceptée par X ni couverte par un certificat)")
    if host != u.netloc.split(":")[0] or not _HOST.match(host) or host == "localhost" or host.endswith(".local"):
        raise ValueError("redirect_uri : nom DNS public en minuscules exigé")
    if port is not None and not (1 <= port <= 65535):
        raise ValueError("redirect_uri : port invalide")
    if not _PATH.match(u.path) or "//" in u.path or "/../" in u.path + "/" or "/./" in u.path + "/":
        raise ValueError("redirect_uri : chemin explicite et normalisé exigé")
    return u


@dataclass(frozen=True)
class OAuthSettings:
    client_id: str
    redirect_uri: str
    scopes: FrozenSet[str] = field(default_factory=minimal_scopes)
    client_secret: Optional[str] = field(default=None, repr=False)   # client confidentiel (Web App) ; None = public
    pending_ttl_s: float = 600.0    # fenêtre pour consentir sur le téléphone (le code X, lui, vit 30 s)

    def __post_init__(self):
        if not isinstance(self.client_id, str) or not _CLIENT_ID.match(self.client_id):
            raise ValueError("client_id invalide")
        validate_redirect_uri(self.redirect_uri)
        if not isinstance(self.scopes, frozenset) or not SCOPES_FEED <= self.scopes:
            raise ValueError("scopes : tweet.read et users.read requis")
        allowed = minimal_scopes(offline_access=True, like_read=True, bookmark_read=True, bookmark_write=True)
        if not self.scopes <= allowed:
            raise ValueError("scopes hors du strict nécessaire : " + ",".join(sorted(self.scopes - allowed)))
        if self.client_secret is not None and (not isinstance(self.client_secret, str) or not self.client_secret
                                               or any(c in self.client_secret for c in "\r\n")):
            raise ValueError("client_secret invalide")
        if not (60 <= self.pending_ttl_s <= 900):
            raise ValueError("pending_ttl_s hors 60..900")

    @property
    def redirect(self) -> urllib.parse.SplitResult:
        return urllib.parse.urlsplit(self.redirect_uri)

    @property
    def callback_host_header(self) -> str:
        """Valeur exacte attendue de l'en-tête Host sur le callback (port omis si 443)."""
        r = self.redirect
        return r.hostname if r.port in (None, 443) else f"{r.hostname}:{r.port}"

    @property
    def confidential(self) -> bool:
        return self.client_secret is not None
