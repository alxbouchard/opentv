"""Tuile « X · Compte » (OPENTV_X_ACCOUNT, défaut 0) : client X autonome (apps/x-tv/web, inchangé) relié au compte
X officiel, sur une route locale distincte, dans une tuile SÉPARÉE. La tuile principale « X » ouvre TOUJOURS x.com.

Drapeau (exige OPENTV_X_TV=1) :
- 0 (défaut) : tuile X -> https://x.com/home seule ; route /x-account/ et /api/x/* -> 404.
- 1 (0.7.37) : tuile X -> https://x.com/home INCHANGÉE, plus une tuile « xaccount » (« X · Compte ») juste à côté ;
  tv.js l'ouvre sur /x-account/ (même témoin « X ouvert » que x.com : Retour physique relayé à la page, filet
  inchangé). « X · Essai » (démo, OPENTV_X_TRIAL) reste une troisième tuile distincte.
Retirer la tuile = remettre 0 et relancer opentv.service : rien d'autre à défaire. Cette route ne pose AUCUN cookie, le
client n'utilise aucun stockage (static-testé) et ne navigue jamais vers x.com : le profil Chromium du kiosque (session
x.com d'Alex comprise) n'est ni lu ni modifié par « X · Compte » ; la tuile X l'utilise comme avant.

Route statique GET /x-account/ : mêmes portes que /tv (loopback, Host, UID du kiosque), liste FERMÉE de fichiers sous
<share_dir>/x-account/ (aucun chemin dérivé de la requête, aucun clip de démo), sa propre CSP. index.html porte la clé
TV de la page (comme tv.html) : le transport ci-dessous l'exige.

Transport local contractuel (même origine, portes TV + clé TV `X-OpenTV-TV`), contrat du client web
(apps/x-tv/web/README.md) inchangé :
- GET  /api/x/status -> {ok, mode:"compte", state: "not_configured" | "disconnected" | "connected"} (jamais de faux
  « connected » : sans adaptateur injecté, toujours « not_configured ») ;
- GET  /api/x/feed   -> {posts:[…], capabilities?:{like, bookmark}} ; 503 not_configured, 401 auth, 502 upstream ;
- POST /api/x/action {postId, kind, desired} -> {status: confirmed|accepted|unknown|denied, value?}.
Adaptation INJECTABLE (`app.x_account_adapter`, None par défaut) — objet Python fourni par le code qui assemble le
service, jamais chargé depuis une configuration :
    status() -> "connected" | "disconnected"
    capabilities() -> {"like": bool, "bookmark": bool}          (droit COURANT d'écrire, relu à chaque action)
    feed() -> {"posts": [...], "capabilities": {...}}          (lève AuthRequired / Unavailable)
    set_action(post_id, kind, desired) -> {"status": ..., "value"?: bool}
L'adaptateur RÉEL est construit au démarrage par `xaccountlink.build` (compte X officiel d'apps/x-tv/account :
OAuth PKCE approuvé sur le téléphone + fil HTTPS sous budget explicite) SEULEMENT si la configuration du propriétaire
existe ; sinon None et la page le dit. Un adaptateur réel ajoute la gestion du compte (sans jeton vers la page) :
    view() -> {"account": {...}, "api": {...}} ; connect() -> {"authorizeUrl", "expiresIn"} | {"error"} ;
    cancel() ; disconnect() -> {"state", "remoteRevoked"}
Routes du compte (mêmes portes, POST = corps JSON exact `{}`) :
- GET  /api/x/account -> {ok, mode, configured, reason?, account?, api?, feed?} (liste FERMÉE de clés, jamais de jeton) ;
- POST /api/x/account/connect -> 200 vue (QR de l'URL officielle x.com/i/oauth2/authorize, dessiné par la page) |
  409 already_connected/busy | 503 callback_unavailable ;  POST /api/x/account/cancel|disconnect -> 200 vue.
Refus du fil par le compte (aucune requête API dans les quatre premiers cas) : 401 auth, 403 api_disabled,
429 budget_exhausted, 402 credits, 503 rate_limited, 403 forbidden, 502 upstream.

Portes d'action côté service (en plus de `=== true` côté client) : post de premier niveau servi au DERNIER fil, capacité
`True` à ce fil ET maintenant, état connu servi (bool) et opposé à `desired`, une seule action à la fois. Refus = statut
« denied » sans appel à l'adaptateur. Jamais d'identifiant, de texte ni de jeton journalisé ici.

Retour PHYSIQUE Samsung (KEY_EXIT 174, jamais livré à la page) : la page locale attend l'appui relayé par le MÊME
RemoteRelay que l'extension x.com (xescape : jeton par document, jamais un appui antérieur rejoué, un seul accusé par
appui, filet de relance de l'aide sans accusé), par ses propres routes et portes : POST /api/x/remote {since, page} et
/api/x/remote/ack {id, result, page} — drapeau, clé TV, Sec-Fetch-Site same-origin, Origin = la page, JSON fermé
≤ REMOTE_BODY_MAX. Les routes de l'extension (/api/tv/x/remote*, Origin de l'extension) sont inchangées.
"""
import json
import os
import threading

from . import xescape

PREFIX = "/x-account/"
DIRNAME = "x-account"
STATUS_PATH = "/api/x/status"
FEED_PATH = "/api/x/feed"
ACTION_PATH = "/api/x/action"
ACCOUNT_PATH = "/api/x/account"
CONNECT_PATH, CANCEL_PATH, DISCONNECT_PATH = (ACCOUNT_PATH + "/connect", ACCOUNT_PATH + "/cancel",
                                              ACCOUNT_PATH + "/disconnect")
AUTHORIZE_PREFIX = "https://x.com/i/oauth2/authorize?"
ACCOUNT_KEYS = frozenset(("state", "reason", "authorizeUrl", "expiresIn", "scopes", "offline"))
API_KEYS = ("enabled", "reason", "limit", "used", "remaining")
# refus du fil par l'adaptateur -> (statut HTTP, code) ; jamais de détail de X transmis à la page
REFUSALS = {"api_disabled": 403, "budget_exhausted": 429, "credits": 402, "rate_limited": 503, "forbidden": 403,
            "upstream": 502}
ACCOUNT_BODY_MAX = 64
REMOTE_PATH = "/api/x/remote"            # Retour physique relayé (remote.mjs), voir xescape.RemoteRelay
REMOTE_ACK_PATH = "/api/x/remote/ack"
GETS = (STATUS_PATH, FEED_PATH, ACCOUNT_PATH)
KINDS = ("like", "bookmark")
STATE_FIELD = {"like": "liked", "bookmark": "bookmarked"}
STATUSES = frozenset(("confirmed", "accepted", "unknown", "denied"))
JS = "text/javascript; charset=utf-8"
FILES = {"": ("index.html", "text/html; charset=utf-8"), "index.html": ("index.html", "text/html; charset=utf-8"),
         "account.mjs": ("account.mjs", JS), "account.css": ("account.css", "text/css; charset=utf-8"),
         "app.mjs": ("app.mjs", JS), "data.mjs": ("data.mjs", JS), "media.mjs": ("media.mjs", JS),
         "model.mjs": ("model.mjs", JS), "nav.mjs": ("nav.mjs", JS), "styles.css": ("styles.css", "text/css; charset=utf-8"),
         # QR LOCAL de l'URL d'autorisation : le générateur déjà livré pour /tv (cfg.qrcode_js), aucun service externe
         "qrcode.js": ("qrcode.js", JS), "remote.mjs": ("remote.mjs", JS)}
# médias : même origine ou le CDN vidéo de X (aligné sur MEDIA_ORIGINS d'account.mjs et la CSP du client web)
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data: https://pbs.twimg.com; connect-src 'self'; "
       "media-src 'self' https://video.twimg.com; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
MAX_BYTES = 1024 * 1024
ACTION_BODY_MAX = 512
FEED_POSTS_MAX = 200
FEED_BYTES_MAX = 2 * 1024 * 1024
KEY_PLACEHOLDER = "{{TV_KEY}}"


class AuthRequired(Exception):
    """L'adaptateur n'a pas (ou plus) d'autorisation de compte valide."""


class Unavailable(Exception):
    """Service X injoignable ou réponse inexploitable (aucun détail transmis à la page)."""


class Refused(Exception):
    """Fil refusé par le compte : code de REFUSALS (budget, crédits, limite, droits) ; aucun détail de X."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code if code in REFUSALS else "upstream"


def enabled(app):
    return bool(app.cfg.x_tv and getattr(app.cfg, "x_account", False))


def home_apps(cfg):
    """Tuiles « Applications » annoncées à /tv (OPENTV_X_TV) : « X » vise TOUJOURS x.com (« x ») ; en mode compte,
    « X · Compte » (« xaccount », client autonome) s'ajoute juste à côté ; « X · Essai » (démo, OPENTV_X_TRIAL) reste
    une tuile distincte."""
    if not cfg.x_tv:
        return []
    return [{"id": "x", "title": "X"}] + \
        ([{"id": "xaccount", "title": "X · Compte"}] if getattr(cfg, "x_account", False) else []) + \
        ([{"id": "xtrial", "title": "X · Essai"}] if cfg.x_trial else [])


def handles(path):
    """Route statique /x-account/ ou transport GET /api/x/status|feed (POST : POSTS)."""
    return path == PREFIX.rstrip("/") or path.startswith(PREFIX) or path in GETS


def _text(handler, code, msg):
    return handler.send(code, msg, "text/plain; charset=utf-8")


def serve(handler, app, path):
    """GET (portes TV déjà passées). Drapeau à 0 ou nom hors liste : 404, rien lu sur disque."""
    if path in GETS:
        return handler.send_json(*handle_get(handler, app, path))
    if not enabled(app):
        return _text(handler, 404, "introuvable")
    if path == PREFIX.rstrip("/"):
        return handler.send(308, "", "text/plain; charset=utf-8", {"Location": PREFIX})
    entry = FILES.get(path[len(PREFIX):])
    if entry is None:
        return _text(handler, 404, "introuvable")
    try:
        src = app.cfg.qrcode_js if entry[0] == "qrcode.js" else os.path.join(app.cfg.share_dir, DIRNAME, entry[0])
        with open(src, "rb") as f:
            data = f.read(MAX_BYTES + 1)
    except OSError:
        return _text(handler, 404, "introuvable")
    if len(data) > MAX_BYTES:
        return _text(handler, 500, "fichier trop gros")
    if entry[0] == "index.html":   # clé TV de CE démarrage (comme tv.html) ; jamais dans un autre fichier
        data = data.replace(KEY_PLACEHOLDER.encode(), app.tv_key.encode("utf-8"))
    handler.csp = CSP   # attribut de CETTE requête seulement, jamais la CSP de /tv
    return handler.send(200, data, entry[1])


# --------------------------------------------------------------------------- transport /api/x/*
class Bridge:
    """État serveur du mode compte : dernier fil servi (identités, capacités, états connus) et action unique en vol.
    Mémoire seule ; jamais le texte des posts conservé."""

    def __init__(self):
        self.lock = threading.Lock()
        self.inflight = threading.Lock()
        self.account_op = threading.Lock()
        self.ids = frozenset()
        self.caps = {}
        self.states = {}   # id -> {"like": bool|None, "bookmark": bool|None}

    def remember(self, posts, caps):
        with self.lock:
            self.ids = frozenset(p["id"] for p in posts)
            self.caps = {k: caps.get(k) is True for k in KINDS} if isinstance(caps, dict) else {k: False for k in KINDS}
            self.states = {p["id"]: {k: p.get(STATE_FIELD[k]) if isinstance(p.get(STATE_FIELD[k]), bool) else None
                                     for k in KINDS} for p in posts}

    def gate(self, post_id, kind, desired):
        """None si l'action peut partir ; sinon la raison du refus (aucun appel à l'adaptateur)."""
        with self.lock:
            if post_id not in self.ids:
                return "unknown_post"
            if self.caps.get(kind) is not True:
                return "capability"
            st = self.states.get(post_id, {}).get(kind)
            if not isinstance(st, bool):
                return "unknown_state"
            if st == desired:
                return "already"
            return None

    def settle(self, post_id, kind, reply):
        with self.lock:
            if post_id in self.states:
                self.states[post_id][kind] = reply["value"] if reply["status"] == "confirmed" else (
                    self.states[post_id][kind] if reply["status"] == "denied" else None)


_BRIDGE_LOCK = threading.Lock()


def _bridge(app):
    with _BRIDGE_LOCK:
        b = getattr(app, "x_account_bridge", None)
        if b is None:
            b = app.x_account_bridge = Bridge()
        return b


def _adapter(app):
    return getattr(app, "x_account_adapter", None)


def _status(adapter):
    if adapter is None:
        return "not_configured"
    try:
        s = adapter.status()
    except Exception:   # adaptateur en panne : jamais « connected »
        return "disconnected"
    return "connected" if s == "connected" else "disconnected"


def _api_gates(handler, app, post):
    """Portes propres du transport (après loopback, Host, UID kiosque). -> None ou (code, corps)."""
    if not enabled(app):
        return 404, {"ok": False, "error": "not_found"}
    if not handler._key_ok():
        return 403, {"ok": False, "error": "tv_key"}
    site = handler.headers.get("Sec-Fetch-Site")
    if site is not None and site != "same-origin":
        return 403, {"ok": False, "error": "origin"}
    if post:
        host = handler.headers.get("Host") or ""
        if handler.headers.get("Origin") != "http://" + host:
            return 403, {"ok": False, "error": "origin"}
        if (handler.headers.get("Content-Type") or "").split(";")[0].strip() != "application/json":
            return 415, {"ok": False, "error": "content_type"}
    return None


def _clean_feed(raw):
    """Forme minimale exigée avant de servir (le client normalise ensuite) ; None = réponse inexploitable."""
    if not isinstance(raw, dict) or not isinstance(raw.get("posts"), list) or len(raw["posts"]) > FEED_POSTS_MAX:
        return None
    seen = set()
    for p in raw["posts"]:
        if not isinstance(p, dict):
            return None
        pid = p.get("id")
        if not isinstance(pid, str) or not pid or len(pid) > 200 or pid in seen:
            return None
        seen.add(pid)
    out = {"posts": raw["posts"]}
    if "capabilities" in raw:
        out["capabilities"] = raw["capabilities"]
    try:
        if len(json.dumps(out, ensure_ascii=False)) > FEED_BYTES_MAX:
            return None
    except (TypeError, ValueError):
        return None
    return out


def handle_get(handler, app, path):
    err = _api_gates(handler, app, False)
    if err:
        return err
    adapter = _adapter(app)
    if path == ACCOUNT_PATH:
        return 200, _account_view(app, adapter)
    state = _status(adapter)
    if path == STATUS_PATH:
        return 200, {"ok": True, "mode": "compte", "state": state}
    if state == "not_configured" or adapter is None:
        return 503, {"ok": False, "error": "not_configured"}
    try:
        raw = adapter.feed()
    except AuthRequired:
        return 401, {"ok": False, "error": "auth"}
    except Refused as e:
        return REFUSALS[e.code], {"ok": False, "error": e.code}
    except Exception:
        return 502, {"ok": False, "error": "upstream"}
    feed = _clean_feed(raw)
    if feed is None:
        return 502, {"ok": False, "error": "upstream"}
    _bridge(app).remember(feed["posts"], feed.get("capabilities"))
    return 200, feed


def handle_action(handler, app):
    err = _api_gates(handler, app, True)
    if err:
        return err
    raw = handler.read_body(ACTION_BODY_MAX)
    if raw is None:
        return 413, {"ok": False, "error": "too_large"}
    try:
        body = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError, RecursionError):
        body = None
    if not isinstance(body, dict) or set(body) != {"postId", "kind", "desired"} or \
            not isinstance(body["postId"], str) or not body["postId"] or body["kind"] not in KINDS or \
            not isinstance(body["desired"], bool):
        return 400, {"ok": False, "error": "bad_request"}
    adapter, bridge = _adapter(app), _bridge(app)
    if adapter is None or _status(adapter) != "connected":
        return 200, {"status": "denied", "reason": "not_connected"}
    pid, kind, desired = body["postId"], body["kind"], body["desired"]
    why = bridge.gate(pid, kind, desired)
    if why is None:
        try:
            now = adapter.capabilities()
        except Exception:
            now = None
        if not isinstance(now, dict) or now.get(kind) is not True:   # droit COURANT, pas seulement celui du fil
            why = "capability"
    if why is not None:
        app.log("x_account_action", kind=kind, outcome="refused", reason=why)
        return 200, {"status": "denied", "reason": why}
    if not bridge.inflight.acquire(blocking=False):   # une seule écriture à la fois (OK tenu, double OK)
        return 200, {"status": "denied", "reason": "busy"}
    try:
        if bridge.gate(pid, kind, desired) is not None:   # revérifié sous le verrou : jamais deux écritures
            return 200, {"status": "denied", "reason": "already"}
        try:
            r = adapter.set_action(pid, kind, desired)
        except Exception:
            r = None
        if not isinstance(r, dict) or r.get("status") not in STATUSES:
            reply = {"status": "unknown"}
        elif r["status"] == "confirmed":
            reply = {"status": "confirmed", "value": r["value"]} if isinstance(r.get("value"), bool) \
                else {"status": "unknown"}
        else:
            reply = {"status": r["status"]}
        bridge.settle(pid, kind, reply)
    finally:
        bridge.inflight.release()
    app.log("x_account_action", kind=kind, outcome=reply["status"])
    return 200, reply


# --------------------------------------------------------------------------- compte (QR, annuler, déconnecter)
def _account_view(app, adapter):
    """Vue du compte pour la page : clés FERMÉES (jamais jeton, code, verifier ni chemin) ; URL d'autorisation
    seulement si c'est l'URL officielle de X."""
    out = {"ok": True, "mode": "compte", "configured": adapter is not None}
    if adapter is None:
        out["reason"] = getattr(app, "x_account_reason", None) or "not_configured"
        return out
    try:
        v = adapter.view()
        acc, api = v["account"], v["api"]
    except Exception:
        acc, api = {"state": "disconnected", "reason": "failed"}, {}
    acc = {k: acc[k] for k in ACCOUNT_KEYS if isinstance(acc, dict) and k in acc}
    if acc.get("state") not in ("disconnected", "pending", "exchanging", "connected"):
        acc = {"state": "disconnected", "reason": "failed"}
    url = acc.get("authorizeUrl")
    if url is not None and (not isinstance(url, str) or not url.startswith(AUTHORIZE_PREFIX) or len(url) > 2048):
        acc = {"state": "disconnected", "reason": "failed"}
    api = {k: api.get(k) for k in API_KEYS} if isinstance(api, dict) else {}
    if api.get("enabled") is not True:
        api["enabled"] = False
    out.update(account=acc, api=api, feed="following")
    return out


def handle_account(handler, app, path):
    """POST connect/cancel/disconnect : portes du transport + corps JSON exact `{}`, une opération à la fois."""
    err = _api_gates(handler, app, True)
    if err:
        return err
    raw = handler.read_body(ACCOUNT_BODY_MAX)
    if raw is None:
        return 413, {"ok": False, "error": "too_large"}
    if raw != b"{}":
        return 400, {"ok": False, "error": "empty_object_required"}
    adapter = _adapter(app)
    if adapter is None or not callable(getattr(adapter, "connect", None)):
        return 503, {"ok": False, "error": "not_configured"}
    bridge = _bridge(app)
    if not bridge.account_op.acquire(blocking=False):   # double OK / OK tenu : une seule opération
        return 409, {"ok": False, "error": "busy"}
    try:
        code = 200
        if path == CONNECT_PATH:
            r = adapter.connect()
            e = r.get("error") if isinstance(r, dict) else "failed"
            if e:
                code = 409 if e in ("already_connected", "busy") else 503
                app.log("x_account", op="connect", outcome=e)
                return code, {"ok": False, "error": e if e in ("already_connected", "busy") else
                              "callback_unavailable"}
        elif path == CANCEL_PATH:
            adapter.cancel()
        else:
            r = adapter.disconnect()
            bridge.remember([], {})                          # aucun post de l'ancien compte reste actionnable
            revoked = r.get("remoteRevoked") if isinstance(r, dict) else None
            app.log("x_account", op="disconnect", revoked=revoked)
            out = _account_view(app, adapter)
            out["remoteRevoked"] = revoked if isinstance(revoked, bool) else None
            return 200, out
    except Exception as e:   # noqa: BLE001 - type seulement
        app.log("x_account", op=path.rsplit("/", 1)[-1], outcome="error", error=type(e).__name__)
        return 503, {"ok": False, "error": "failed"}
    finally:
        bridge.account_op.release()
    app.log("x_account", op=path.rsplit("/", 1)[-1], outcome="ok")
    return code, _account_view(app, adapter)


def _remote_body(handler, app, fields):
    """Portes du Retour relayé (mêmes que l'action : drapeau, clé TV, même origine, JSON) + corps fermé, borné."""
    err = _api_gates(handler, app, True)
    if err:
        return None, err
    raw = handler.read_body(xescape.REMOTE_BODY_MAX)
    if raw is None:
        return None, (413, {"ok": False, "error": "too_large"})
    try:
        body = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError, RecursionError):
        body = None
    if not isinstance(body, dict) or set(body) != fields or not xescape._rid(body["page"]):
        return None, (400, {"ok": False, "error": "bad_request"})
    return body, None


def handle_remote(handler, app):
    """POST REMOTE_PATH {"since": id|null, "page": jeton} : attente bornée du prochain Retour de CE document."""
    body, err = _remote_body(handler, app, {"since", "page"})
    if body is None:
        return err
    if body["since"] is not None and not xescape._rid(body["since"]):
        return 400, {"ok": False, "error": "bad_request"}
    return xescape._relay(app).wait(body["since"], body["page"])


def handle_remote_ack(handler, app):
    """POST REMOTE_ACK_PATH {"id", "result", "page"} : la page n'agit QUE sur un 200 (premier accusé, document receveur)."""
    body, err = _remote_body(handler, app, {"id", "result", "page"})
    if body is None:
        return err
    if not xescape._rid(body["id"]) or body["result"] not in xescape.REMOTE_PAGE_RESULTS:
        return 400, {"ok": False, "error": "bad_request"}
    return xescape._relay(app).ack(body["id"], body["result"], body["page"])


POSTS = {ACTION_PATH: handle_action, CONNECT_PATH: lambda h, a: handle_account(h, a, CONNECT_PATH),
         CANCEL_PATH: lambda h, a: handle_account(h, a, CANCEL_PATH),
         DISCONNECT_PATH: lambda h, a: handle_account(h, a, DISCONNECT_PATH),
         REMOTE_PATH: handle_remote, REMOTE_ACK_PATH: handle_remote_ack}
