"""Adaptateur X API v2 OFFICIELLE pour OpenTV : fil « Abonnements » + état/actions J'aime et Enregistrer.

Contrat intégrateur : voir ../README.md. Sources et limites : ../RAPPORT.md.

Principes non négociables :
- identité du compte UNIQUEMENT depuis GET /2/users/me (jamais un ID fourni, deviné ou mis en dur) ;
- au plus UNE requête de mutation par appel à `set_action`, aucune nouvelle tentative, aucun faux succès ;
- « confirmed » exige une LECTURE INDÉPENDANTE (liste liked_tweets / bookmarks du compte) qui montre l'état voulu ;
  la réponse de la mutation seule ne vaut que « accepted » ;
- capacité non autorisée, non démontrée ou non consentie => désactivée et signalée, sans requête ;
- jetons injectés par un `token_source` fourni par un futur composant autorisé ; jamais lus dans l'environnement,
  un fichier ou une configuration par ce module, jamais journalisés, jamais dans un repr/une exception.
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
import urllib.parse
from collections import Counter, OrderedDict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable, Dict, FrozenSet, List, Optional, Tuple

from .transport import API_BASE, HttpRequest, HttpResponse, Transport, TransportError, url_allowed

_ID = re.compile(r"[0-9]{1,19}\Z")

KIND_LIKE = "like"
KIND_BOOKMARK = "bookmark"
KINDS = (KIND_LIKE, KIND_BOOKMARK)

STATUS_CONFIRMED = "confirmed"
STATUS_ACCEPTED = "accepted"
STATUS_DENIED = "denied"
STATUS_UNKNOWN = "unknown"

# Scopes OAuth 2.0 (PKCE, contexte utilisateur) exigés par endpoint — OpenAPI X v2.175, docs.x.com.
SCOPES_IDENTITY = frozenset({"tweet.read", "users.read"})
SCOPES_FEED = frozenset({"tweet.read", "users.read"})
SCOPES = {
    ("read", KIND_LIKE): frozenset({"like.read", "tweet.read", "users.read"}),
    ("read", KIND_BOOKMARK): frozenset({"bookmark.read", "tweet.read", "users.read"}),
    ("write", KIND_LIKE): frozenset({"like.write", "tweet.read", "users.read"}),
    ("write", KIND_BOOKMARK): frozenset({"bookmark.write", "tweet.read", "users.read"}),
}
_FIELD = {KIND_LIKE: "liked", KIND_BOOKMARK: "bookmarked"}
_READ_PATH = {KIND_LIKE: "liked_tweets", KIND_BOOKMARK: "bookmarks"}
_WRITE_PATH = {KIND_LIKE: "likes", KIND_BOOKMARK: "bookmarks"}
_KNOWN_POSTS_MAX = 1000


@dataclass(frozen=True)
class Credential:
    """Jeton utilisateur OAuth 2.0 fourni par le composant autorisé. `scopes` = champ `scope` de la réponse du
    serveur de jetons (None = non déclaré : l'API tranchera par 401/403)."""
    access_token: str = field(repr=False)
    scopes: Optional[FrozenSet[str]] = None


TokenSource = Callable[[], Credential]


@dataclass(frozen=True)
class ProviderConfig:
    feed_page_size: int = 20          # 1..100 (max_results du fil)
    state_page_size: int = 100        # 5..100 (liked_tweets impose min 5)
    state_max_pages: int = 1          # 0..5 ; 0 = ne jamais lire l'état (liked/bookmarked = None)
    enable_bookmark_write: bool = False  # consentement explicite (dépense + action sur le compte)
    enable_like_write: bool = False      # idem, ET entitlement ci-dessous
    like_write_entitled: bool = False    # déclaration d'un accès hors self-serve (Enterprise) ; voir RAPPORT.md
    fields_param: str = "tweet.fields"   # « post.fields » selon l'OpenAPI 2.175 ; à trancher au 1er appel consenti
    timeout_s: float = 10.0

    def __post_init__(self):
        if not (1 <= self.feed_page_size <= 100):
            raise ValueError("feed_page_size hors 1..100")
        if not (5 <= self.state_page_size <= 100):
            raise ValueError("state_page_size hors 5..100")
        if not (0 <= self.state_max_pages <= 5):
            raise ValueError("state_max_pages hors 0..5")
        if self.fields_param not in ("tweet.fields", "post.fields"):
            raise ValueError("fields_param inconnu")
        if not (0 < self.timeout_s <= 60):
            raise ValueError("timeout_s hors ]0,60]")


class ProviderError(Exception):
    """Lecture impossible. `code` est un motif stable ; jamais de jeton ni de corps de réponse dans le message."""

    def __init__(self, code: str, http_status: Optional[int] = None, problem: Optional[str] = None):
        self.code = code
        self.http_status = http_status
        self.problem = problem
        super().__init__(code if http_status is None else f"{code} (HTTP {http_status})")


class CapabilityDisabled(ProviderError):
    pass


@dataclass
class _StateWindow:
    ids: set
    complete: bool  # True seulement si la liste entière a été parcourue (pas de next_token)

    def state(self, post_id: str) -> Optional[bool]:
        if post_id in self.ids:
            return True
        return False if self.complete else None


def _problem_type(resp: HttpResponse) -> Optional[str]:
    try:
        j = json.loads(resp.body.decode("utf-8"))
    except Exception:
        return None
    t = j.get("type") if isinstance(j, dict) else None
    if isinstance(t, str):
        return t.rsplit("/", 1)[-1][:64]
    errs = j.get("errors") if isinstance(j, dict) else None
    if isinstance(errs, list) and errs and isinstance(errs[0], dict) and isinstance(errs[0].get("type"), str):
        return errs[0]["type"].rsplit("/", 1)[-1][:64]
    return None


def _json(resp: HttpResponse):
    try:
        return json.loads(resp.body.decode("utf-8"))
    except Exception:
        return None


def _video_url(media: dict) -> Optional[str]:
    if not isinstance(media, dict) or media.get("type") not in ("video", "animated_gif"):
        return None
    candidates = []
    variants = media.get("variants")
    if not isinstance(variants, list):
        return None
    for v in variants:
        if not isinstance(v, dict) or v.get("content_type") != "video/mp4":
            continue
        url = v.get("url")
        if not isinstance(url, str):
            continue
        try:
            u = urllib.parse.urlsplit(url)
        except ValueError:
            continue
        if (any(ord(ch) <= 32 or ord(ch) == 127 for ch in url)
                or u.scheme != "https" or u.netloc not in ("video.twimg.com", "video.twimg.com:443")
                or not u.path.endswith(".mp4") or u.fragment or "#" in url):
            continue
        rate = v.get("bit_rate")
        if isinstance(rate, int) and not isinstance(rate, bool) and rate >= 0:
            candidates.append((rate, url))
    bounded = [v for v in candidates if v[0] <= 3_000_000]
    if bounded:
        return max(bounded, key=lambda v: v[0])[1]
    return min(candidates, key=lambda v: v[0])[1] if candidates else None


def _photo_url(media: dict) -> Optional[str]:
    if not isinstance(media, dict) or media.get("type") != "photo":
        return None
    url = media.get("url")
    if not isinstance(url, str) or any(ord(ch) <= 32 or ord(ch) == 127 for ch in url):
        return None
    try:
        u = urllib.parse.urlsplit(url)
        pairs = urllib.parse.parse_qsl(u.query, keep_blank_values=True, strict_parsing=True) if u.query else []
    except ValueError:
        return None
    path = re.fullmatch(r"/media/[A-Za-z0-9_-]+(?:\.(jpg|jpeg|png|webp))?", u.path)
    if (u.scheme != "https" or u.netloc != "pbs.twimg.com" or "#" in url or not path
            or len({k for k, _ in pairs}) != len(pairs)):
        return None
    query = dict(pairs)
    if (set(query) - {"format", "name"}
            or ("format" in query and query["format"] not in ("jpg", "jpeg", "png", "webp"))
            or ("name" in query and query["name"] not in
                ("thumb", "small", "medium", "large", "orig", "4096x4096"))
            or (not path.group(1) and "format" not in query)
            or (path.group(1) and "format" in query and path.group(1) != query["format"])):
        return None
    return url


def _created_at(value: object) -> Optional[str]:
    if not isinstance(value, str) or not re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?Z", value):
        return None
    try:
        dt = datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError:
        return None
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _own_post(p: dict) -> bool:
    """Missing references means none only because the timeline explicitly requests the field.

    Never resolve a repost or infer a target from included/quoted posts.
    """
    refs = p.get("referenced_tweets", [])
    if not isinstance(refs, list):
        return False
    seen = set()
    for ref in refs:
        if not isinstance(ref, dict):
            return False
        kind, target = ref.get("type"), ref.get("id")
        if (kind not in ("quoted", "replied_to") or kind in seen
                or not isinstance(target, str) or not _ID.fullmatch(target) or target == p["id"]):
            return False
        seen.add(kind)
    return True


class XOfficialProvider:
    """Adaptateur X API v2 officielle. Ni transport ni jeton par défaut : rien ne part sans injection explicite."""

    def __init__(self, transport: Transport, token_source: TokenSource, config: Optional[ProviderConfig] = None):
        if not callable(transport) or not callable(token_source):
            raise TypeError("transport et token_source doivent être injectés")
        self._transport = transport
        self._token_source = token_source
        self._cfg = config or ProviderConfig()
        self._identity: Optional[Tuple[str, str]] = None  # (empreinte du jeton, user id) — mémoire seulement
        self._known_posts: "OrderedDict[str, None]" = OrderedDict()
        self._busy = threading.Lock()

    # ------------------------------------------------------------------ capacités
    def capabilities(self) -> Dict[str, Dict[str, object]]:
        """Capacités et raisons. Ne fait aucune requête réseau."""
        cred = self._credential_or_none()
        scopes = cred.scopes if cred else None
        cfg = self._cfg

        def scoped(need: FrozenSet[str], enabled: bool, reason: str) -> Dict[str, object]:
            if not enabled:
                return {"enabled": False, "reason": reason, "scopes": sorted(need)}
            if cred is None:
                return {"enabled": False, "reason": "no_credential", "scopes": sorted(need)}
            if scopes is not None and not need <= scopes:
                return {"enabled": False, "reason": "missing_scope:" + ",".join(sorted(need - scopes)),
                        "scopes": sorted(need)}
            return {"enabled": True, "reason": reason if scopes is not None else "scopes_not_declared",
                    "scopes": sorted(need)}

        like_write_reason = "ok"
        if not cfg.like_write_entitled:
            like_write_reason = "like_write_removed_from_self_serve_2026_04_20"
        elif not cfg.enable_like_write:
            like_write_reason = "not_enabled_by_owner"
        return {
            "feed_following": scoped(SCOPES_FEED, True, "ok"),
            "feed_for_you": {"enabled": False, "reason": "no_official_for_you_endpoint", "scopes": []},
            "video_url": {"enabled": True, "reason": "media.variants video/mp4 https video.twimg.com", "scopes": []},
            "like_read": scoped(SCOPES[("read", KIND_LIKE)], cfg.state_max_pages > 0, "ok" if cfg.state_max_pages else
                                "state_reads_disabled"),
            "bookmark_read": scoped(SCOPES[("read", KIND_BOOKMARK)], cfg.state_max_pages > 0,
                                    "ok" if cfg.state_max_pages else "state_reads_disabled"),
            "like_write": scoped(SCOPES[("write", KIND_LIKE)], cfg.like_write_entitled and cfg.enable_like_write,
                                 like_write_reason),
            "bookmark_write": scoped(SCOPES[("write", KIND_BOOKMARK)], cfg.enable_bookmark_write,
                                     "ok" if cfg.enable_bookmark_write else "not_enabled_by_owner"),
        }

    # ------------------------------------------------------------------ fil
    def feed(self, kind: str = "following") -> List[Dict[str, object]]:
        """Fil « Abonnements » (ordre antichronologique) du compte de /users/me. Lève ProviderError si indisponible
        (jamais une liste vide inventée)."""
        if kind != "following":
            raise CapabilityDisabled("for_you_not_in_official_api")
        cred = self._credential_or_none()
        if cred is None:
            raise ProviderError("no_credential")
        if cred.scopes is not None and not SCOPES_FEED <= cred.scopes:
            raise CapabilityDisabled("missing_scope:" + ",".join(sorted(SCOPES_FEED - cred.scopes)))
        uid = self._user_id(cred)
        params = [
            ("max_results", str(self._cfg.feed_page_size)),
            (self._cfg.fields_param, "author_id,attachments,text,referenced_tweets,created_at"),
            ("expansions", "author_id,attachments.media_keys"),
            ("user.fields", "name,username"),
            ("media.fields", "type,variants,preview_image_url,url"),
        ]
        try:
            resp = self._send(cred, "GET", f"/2/users/{uid}/timelines/reverse_chronological", params)
        except TransportError:
            raise ProviderError("transport_error") from None
        if resp.status != 200:
            raise ProviderError("feed_http_error", resp.status, _problem_type(resp))
        j = _json(resp)
        if not isinstance(j, dict):
            raise ProviderError("feed_malformed", 200)
        data = j.get("data")
        if data is None:
            meta = j.get("meta") if isinstance(j.get("meta"), dict) else {}
            if meta.get("result_count") == 0 and not j.get("errors"):
                data = []
            else:
                raise ProviderError("feed_malformed", 200, _problem_type(resp))
        if not isinstance(data, list):
            raise ProviderError("feed_malformed", 200)
        inc = j.get("includes") if isinstance(j.get("includes"), dict) else {}
        users = {u.get("id"): u for u in inc.get("users") or [] if isinstance(u, dict)}
        media = {m.get("media_key"): m for m in inc.get("media") or [] if isinstance(m, dict)}

        windows = {k: (self._read_state(cred, uid, k) if data else None) for k in KINDS}
        counts = Counter(p["id"] for p in data if isinstance(p, dict) and isinstance(p.get("id"), str))
        out: List[Dict[str, object]] = []
        for p in data:
            if not isinstance(p, dict) or not isinstance(p.get("id"), str) or not _ID.match(p["id"]):
                continue
            pid = p["id"]
            own = not j.get("errors") and counts[pid] == 1 and _own_post(p)
            u = users.get(p.get("author_id")) if isinstance(p.get("author_id"), str) else None
            author = None
            if isinstance(u, dict):
                author = {k: (u.get(k) if isinstance(u.get(k), str) else None) for k in ("id", "username", "name")}
            video = None
            photo = None
            att = p.get("attachments") if isinstance(p.get("attachments"), dict) else {}
            for key in (att.get("media_keys") or []) if own else []:
                if not isinstance(key, str):
                    continue
                if video is None:
                    video = _video_url(media.get(key))
                if photo is None:
                    photo = _photo_url(media.get(key))
            out.append({
                "id": pid,
                "author": author,
                "text": p.get("text") if isinstance(p.get("text"), str) else None,
                "liked": windows[KIND_LIKE].state(pid) if own and windows[KIND_LIKE] else None,
                "bookmarked": windows[KIND_BOOKMARK].state(pid) if own and windows[KIND_BOOKMARK] else None,
                "videoUrl": video,
                "photoUrl": photo,
                "createdAt": _created_at(p.get("created_at")) if own else None,
                "likeTarget": pid if own else None,
            })
            if own:
                self._remember(pid)
            else:
                self._known_posts.pop(pid, None)
        return out

    # ------------------------------------------------------------------ action
    def set_action(self, post_id: str, kind: str, desired: bool) -> Dict[str, object]:
        """Une mutation au plus, jamais rejouée. Retour : {status, value?, reason, mutationSent[, retryAfter]}."""
        if (not isinstance(post_id, str) or not _ID.match(post_id) or kind not in KINDS
                or not isinstance(desired, bool)):
            return self._result(STATUS_DENIED, "invalid_request", sent=False)
        if post_id not in self._known_posts:
            return self._result(STATUS_DENIED, "post_not_from_feed", sent=False)
        cap = self.capabilities()[f"{kind}_write"]
        if not cap["enabled"]:
            return self._result(STATUS_DENIED, str(cap["reason"]), sent=False)
        if not self._busy.acquire(blocking=False):
            return self._result(STATUS_DENIED, "busy", sent=False)
        try:
            return self._mutate_once(post_id, kind, desired)
        finally:
            self._busy.release()

    def _mutate_once(self, post_id: str, kind: str, desired: bool) -> Dict[str, object]:
        cred = self._credential_or_none()
        if cred is None:
            return self._result(STATUS_DENIED, "no_credential", sent=False)
        try:
            uid = self._user_id(cred)
        except ProviderError as e:
            return self._result(STATUS_DENIED, "identity_unavailable:" + e.code, sent=False)
        base = f"/2/users/{uid}/{_WRITE_PATH[kind]}"
        try:
            if desired:
                resp = self._send(cred, "POST", base, body={"tweet_id": post_id})
            else:
                resp = self._send(cred, "DELETE", f"{base}/{post_id}")
        except TransportError:
            return self._result(STATUS_UNKNOWN, "transport_error_after_send_attempt", sent=True)
        if 400 <= resp.status < 500:
            reason = {400: "invalid_request", 401: "unauthorized", 403: "forbidden", 404: "not_found",
                      429: "rate_limited"}.get(resp.status, f"http_{resp.status}")
            pt = _problem_type(resp)
            if pt and pt != "about:blank":
                reason += ":" + pt
            extra = {}
            if resp.status == 429:
                ra = (resp.headers or {}).get("retry-after", "")
                if isinstance(ra, str) and ra.isdigit():
                    extra["retryAfter"] = int(ra)
            return self._result(STATUS_DENIED, reason, sent=True, **extra)
        if resp.status != 200:
            return self._result(STATUS_UNKNOWN, f"http_{resp.status}", sent=True)
        j = _json(resp)
        data = j.get("data") if isinstance(j, dict) else None
        claimed = data.get(_FIELD[kind]) if isinstance(data, dict) else None
        if not isinstance(claimed, bool):
            return self._result(STATUS_UNKNOWN, "mutation_response_unreadable", sent=True)
        if claimed is not desired:
            return self._result(STATUS_UNKNOWN, "mutation_response_mismatch", sent=True)
        # Lecture indépendante de l'état côté compte (pas la réponse de la mutation).
        window = self._read_state(cred, uid, kind)
        if window is None:
            return self._result(STATUS_ACCEPTED, "not_independently_verified", sent=True, value=desired)
        seen = window.state(post_id)
        if seen is desired:
            return self._result(STATUS_CONFIRMED, "independent_read", sent=True, value=desired)
        if seen is None:
            return self._result(STATUS_ACCEPTED, "not_in_read_window", sent=True, value=desired)
        return self._result(STATUS_UNKNOWN, "read_contradicts_mutation", sent=True)

    # ------------------------------------------------------------------ interne
    @staticmethod
    def _result(status: str, reason: str, *, sent: bool, value: Optional[bool] = None, **extra) -> Dict[str, object]:
        r: Dict[str, object] = {"status": status, "reason": reason, "mutationSent": sent}
        if value is not None:
            r["value"] = value
        r.update(extra)
        return r

    def _remember(self, pid: str) -> None:
        self._known_posts[pid] = None
        self._known_posts.move_to_end(pid)
        while len(self._known_posts) > _KNOWN_POSTS_MAX:
            self._known_posts.popitem(last=False)

    def _credential_or_none(self) -> Optional[Credential]:
        try:
            c = self._token_source()
        except Exception:
            return None
        if (not isinstance(c, Credential) or not isinstance(c.access_token, str) or not c.access_token
                or any(ch in c.access_token for ch in "\r\n ")):
            return None
        if c.scopes is not None and not (isinstance(c.scopes, frozenset) and all(isinstance(s, str) for s in c.scopes)):
            return None
        return c

    def _user_id(self, cred: Credential) -> str:
        fp = hashlib.sha256(cred.access_token.encode("utf-8")).hexdigest()
        if self._identity and self._identity[0] == fp:
            return self._identity[1]
        self._identity = None
        if cred.scopes is not None and not SCOPES_IDENTITY <= cred.scopes:
            raise ProviderError("missing_scope:" + ",".join(sorted(SCOPES_IDENTITY - cred.scopes)))
        try:
            resp = self._send(cred, "GET", "/2/users/me")
        except TransportError:
            raise ProviderError("identity_transport_error") from None
        if resp.status != 200:
            raise ProviderError("identity_http_error", resp.status, _problem_type(resp))
        j = _json(resp)
        uid = j.get("data", {}).get("id") if isinstance(j, dict) and isinstance(j.get("data"), dict) else None
        if not isinstance(uid, str) or not _ID.match(uid):
            raise ProviderError("identity_malformed", 200)
        self._identity = (fp, uid)
        return uid

    def _read_state(self, cred: Credential, uid: str, kind: str) -> Optional[_StateWindow]:
        need = SCOPES[("read", kind)]
        if self._cfg.state_max_pages == 0 or (cred.scopes is not None and not need <= cred.scopes):
            return None
        ids: set = set()
        token: Optional[str] = None
        for page in range(self._cfg.state_max_pages):
            params = [("max_results", str(self._cfg.state_page_size))]
            if token:
                params.append(("pagination_token", token))
            try:
                resp = self._send(cred, "GET", f"/2/users/{uid}/{_READ_PATH[kind]}", params)
            except TransportError:
                return _StateWindow(ids, False) if page else None
            j = _json(resp) if resp.status == 200 else None
            if not isinstance(j, dict) or j.get("errors") and j.get("data") is None:
                return _StateWindow(ids, False) if page else None
            for p in j.get("data") or []:
                if isinstance(p, dict) and isinstance(p.get("id"), str) and _ID.match(p["id"]):
                    ids.add(p["id"])
            meta = j.get("meta") if isinstance(j.get("meta"), dict) else {}
            nxt = meta.get("next_token")
            if not nxt:
                return _StateWindow(ids, True)
            if not isinstance(nxt, str):
                return _StateWindow(ids, False)
            token = nxt
        return _StateWindow(ids, False)

    def _send(self, cred: Credential, method: str, path: str, params=None, body=None) -> HttpResponse:
        url = API_BASE + path + ("?" + urllib.parse.urlencode(params) if params else "")
        if not url_allowed(url):
            raise TransportError("url_refused")
        headers = [("Authorization", "Bearer " + cred.access_token), ("Accept", "application/json"),
                   ("User-Agent", "OpenTV-x-official/1")]
        data = None
        if body is not None:
            data = json.dumps(body, separators=(",", ":")).encode("utf-8")
            headers.append(("Content-Type", "application/json"))
        resp = self._transport(HttpRequest(method, url, tuple(headers), data, self._cfg.timeout_s))
        if not isinstance(resp, HttpResponse):
            raise TransportError("bad_transport_response")
        return resp
