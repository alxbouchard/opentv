"""Transport HTTP de l'adaptateur X officiel : types neutres + implémentation stdlib (urllib).

Le fournisseur ne connaît que `Transport = Callable[[HttpRequest], HttpResponse]`. Les tests injectent un faux
transport ; seul un futur composant autorisé (consentement et budget d'Alex) peut injecter `UrllibTransport`.

Garanties de `UrllibTransport` :
- HTTPS vers `api.x.com` uniquement (port 443), sans identifiants dans l'URL ; tout le reste est refusé AVANT envoi ;
- aucune redirection suivie (un 3xx remonte tel quel), aucun proxy lu dans l'environnement ;
- vérification TLS par défaut de Python ; corps de réponse borné ;
- aucune journalisation ; `HttpRequest.__repr__` masque l'en-tête Authorization.
"""
from __future__ import annotations

import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Callable, Mapping, Optional, Tuple

API_HOST = "api.x.com"
API_BASE = "https://" + API_HOST
MAX_BODY_BYTES = 4 * 1024 * 1024


class TransportError(Exception):
    """Échec réseau/transport : on ne sait pas si le serveur a reçu ou appliqué la requête."""


@dataclass(frozen=True)
class HttpRequest:
    method: str
    url: str
    headers: Tuple[Tuple[str, str], ...] = ()
    body: Optional[bytes] = None
    timeout: float = 10.0

    def header(self, name: str) -> Optional[str]:
        low = name.lower()
        for k, v in self.headers:
            if k.lower() == low:
                return v
        return None

    def __repr__(self) -> str:  # jamais le jeton
        shown = tuple((k, "<masqué>" if k.lower() == "authorization" else v) for k, v in self.headers)
        return f"HttpRequest(method={self.method!r}, url={self.url!r}, headers={shown!r}, body_len={len(self.body or b'')})"


@dataclass(frozen=True)
class HttpResponse:
    status: int
    headers: Mapping[str, str] = field(default_factory=dict)  # clés en minuscules
    body: bytes = b""


Transport = Callable[[HttpRequest], HttpResponse]


def url_allowed(url: str) -> bool:
    try:
        u = urllib.parse.urlsplit(url)
        port = u.port
    except ValueError:
        return False
    return (u.scheme == "https" and u.hostname == API_HOST and port in (None, 443)
            and u.username is None and u.password is None and not u.fragment)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401 - API urllib
        return None  # urllib lève alors HTTPError(3xx) : remonté comme statut, jamais suivi


class UrllibTransport:
    """Transport réel (stdlib). N'est jamais instancié par l'adaptateur lui-même."""

    def __init__(self, opener=None):
        self._opener = opener or urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())

    def __call__(self, req: HttpRequest) -> HttpResponse:
        if not url_allowed(req.url):
            raise TransportError("url_refused")
        if req.method not in ("GET", "POST", "DELETE"):
            raise TransportError("method_refused")
        r = urllib.request.Request(req.url, data=req.body, method=req.method, headers=dict(req.headers))
        try:
            resp = self._opener.open(r, timeout=req.timeout)
            try:
                status = int(getattr(resp, "status", None) or resp.getcode())
                headers = {k.lower(): v for k, v in resp.headers.items()}
                body = resp.read(MAX_BODY_BYTES + 1)
            finally:
                resp.close()
        except urllib.error.HTTPError as e:
            status = int(e.code)
            headers = {k.lower(): v for k, v in (e.headers.items() if e.headers else [])}
            try:
                body = e.read(MAX_BODY_BYTES + 1)
            except Exception:  # corps illisible : statut seul
                body = b""
            finally:
                e.close()
        except (urllib.error.URLError, OSError, ValueError) as e:
            raise TransportError(type(e).__name__) from None
        if len(body) > MAX_BODY_BYTES:
            raise TransportError("response_too_large")
        return HttpResponse(status=status, headers=headers, body=body)
