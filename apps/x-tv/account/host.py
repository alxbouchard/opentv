"""Hôte compte X d'OpenTV : serveur de dev (boucle locale) + routes de compte + callback HTTPS + transport officiel.

Compose, sans modifier `../server/devserver.py`, `../gateway.py` ni l'adaptateur :
  télé (Chromium, 127.0.0.1) --HTTP loopback--> AccountHandler (gardes devserver) --> AccountGateway
      --> XOfficialProvider --> BudgetedTransport (endpoints + budget) --> UrllibTransport (HTTPS api.x.com:443)
  téléphone --HTTPS LAN, redirect_uri exacte--> CallbackListener --> AccountManager --> OAuthTransport
      --> UrllibTransport (POST api.x.com/2/oauth2/token|revoke)

Routes ajoutées (même origine que le client web, mêmes gardes Host/Origin/Sec-Fetch que devserver) :
  GET  /api/x/account             -> 200 {"account": {...}, "api": {...}}
  POST /api/x/account/connect     -> 200 {"state":"pending","authorizeUrl","expiresIn"} | 409 | 503
  POST /api/x/account/cancel      -> 200 {"account": {...}}
  POST /api/x/account/disconnect  -> 200 {"state":"disconnected","remoteRevoked": bool|null}
Corps POST : exactement `{}` en application/json.

Lancement réel (configuration propriétaire hors dépôt, voir README) :
  python3 -I apps/x-tv/account/host.py --config /chemin/hors/depot/x-account.json
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys
import time
from dataclasses import dataclass
from typing import Callable, Optional

_HERE = pathlib.Path(__file__).resolve().parent            # apps/x-tv/account
for _p in (str(_HERE), str(_HERE.parent / "server")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import devserver                                             # noqa: E402  (insère apps/x-tv et provider)
from devserver import ACTION_PATH, Account, DevServer, Handler, _Reject, parse_action_body  # noqa: E402
from x_account import (AccountManager, ApiBudget, BudgetedTransport, OAuthSettings, OAuthTransport,  # noqa: E402
                       TokenStore, minimal_scopes)
from x_account.callback import CallbackListener, server_tls_context  # noqa: E402
from x_account.securefile import read_private_path, require_outside_repo  # noqa: E402
from x_official import ProviderConfig, UrllibTransport, XOfficialProvider  # noqa: E402

ACCOUNT_PATH = "/api/x/account"
CONNECT_PATH = ACCOUNT_PATH + "/connect"
CANCEL_PATH = ACCOUNT_PATH + "/cancel"
DISCONNECT_PATH = ACCOUNT_PATH + "/disconnect"
ACCOUNT_POSTS = (CONNECT_PATH, CANCEL_PATH, DISCONNECT_PATH)
MAX_ACCOUNT_BODY = 64
ACTION_REQUESTS = 2            # mutation + relecture indépendante


def provider_config_for(scopes) -> ProviderConfig:
    """Lectures d'état seulement si un scope de lecture a été demandé ; écriture Enregistrer seulement si
    `bookmark.write` a été choisi par le propriétaire ; J'aime en écriture jamais (retiré du self-serve)."""
    reads = bool({"like.read", "bookmark.read"} & set(scopes))
    return ProviderConfig(state_max_pages=1 if reads else 0, enable_bookmark_write="bookmark.write" in scopes)


@dataclass
class HostContext:
    manager: AccountManager
    budget: ApiBudget
    provider: XOfficialProvider
    listener: Optional[CallbackListener]

    def public_status(self) -> dict:
        b = self.budget.status()
        return {"account": self.manager.status(), "feed": "following",
                "api": {k: b[k] for k in ("enabled", "reason", "limit", "used", "remaining")}}

    def account_post(self, route: str):
        if route == CONNECT_PATH:
            r = self.manager.begin()
            err = r.get("error")
            if err in ("already_connected", "busy"):
                return 409, {"error": err}
            if err:
                return 503, {"error": err}
            return 200, {"state": "pending", "authorizeUrl": r["authorizeUrl"], "expiresIn": r["expiresIn"]}
        if route == CANCEL_PATH:
            self.manager.cancel()
            return 200, {"account": self.manager.status()}
        return 200, self.manager.disconnect()

    def action_ready(self) -> bool:
        if not self.manager.connected:
            return False
        b = self.budget.status()
        if not b["enabled"] or b["remaining"] < ACTION_REQUESTS:
            return False
        return self.manager.ensure_fresh()


def compose(settings: OAuthSettings, *, state_dir, api_transport, oauth_transport,
            listener: Optional[CallbackListener], provider_config: Optional[ProviderConfig] = None,
            monotonic: Callable[[], float] = time.monotonic, wallclock: Callable[[], float] = time.time) -> HostContext:
    store = TokenStore(state_dir)
    budget = ApiBudget(store.dir, wallclock=wallclock)
    manager = AccountManager(settings, store, OAuthTransport(oauth_transport), monotonic=monotonic,
                             wallclock=wallclock, listener=listener)
    if listener is not None:
        listener.attach(manager)
    provider = XOfficialProvider(BudgetedTransport(api_transport, budget), manager.token_source,
                                 provider_config or provider_config_for(settings.scopes))
    return HostContext(manager, budget, provider, listener)


class AccountHandler(Handler):
    server: DevServer

    def _get(self):
        route = self.path.split("?", 1)[0] if isinstance(self.path, str) else ""
        if route == ACCOUNT_PATH:
            host = self._guard_common()
            self._guard_api(host, write=False)
            return self._json(200, self.server.host_ctx.public_status())
        if route in ACCOUNT_POSTS:
            self._guard_common()
            raise _Reject(405, "method_not_allowed")
        return super()._get()

    def _empty_json_body(self):
        ctype = (self.headers.get("Content-Type") or "").replace(" ", "").lower()
        if ctype not in ("application/json", "application/json;charset=utf-8"):
            raise _Reject(415, "json_required")
        if self.headers.get("Transfer-Encoding") is not None:
            raise _Reject(411, "length_required")
        lengths = self.headers.get_all("Content-Length") or []
        if len(lengths) != 1 or not lengths[0].isdigit() or int(lengths[0]) > MAX_ACCOUNT_BODY:
            self.close_connection = True
            raise _Reject(411 if len(lengths) != 1 or not lengths[0].isdigit() else 413, "bad_length")
        raw = self.rfile.read(int(lengths[0]))
        try:
            body = parse_action_body(raw)
        except (ValueError, RecursionError):
            raise _Reject(400, "bad_json") from None
        if body != {}:
            raise _Reject(400, "empty_object_required")

    def _post(self):
        route = self.path.split("?", 1)[0] if isinstance(self.path, str) else ""
        if route in ACCOUNT_POSTS:
            host = self._guard_common()
            self._guard_api(host, write=True)
            self._empty_json_body()
            code, body = self.server.host_ctx.account_post(route)
            return self._json(code, body)
        if route == ACTION_PATH:
            host = self._guard_common()
            self._guard_api(host, write=True)
            if not self.server.host_ctx.action_ready():
                self.close_connection = True
                return self._json(200, {"status": "denied"})   # ni gateway, ni adaptateur, ni réseau
        return super()._post()

    def _feed(self):
        ctx = self.server.host_ctx
        if not ctx.manager.connected:
            raise _Reject(401, "no_account")
        b = ctx.budget.status()
        if not b["enabled"]:
            raise _Reject(403, "api_disabled")          # zéro requête API sans autorisation du propriétaire
        if b["remaining"] < 1:
            raise _Reject(429, "api_budget_exhausted")
        if not ctx.manager.ensure_fresh():
            raise _Reject(401, "no_account")
        return super()._feed()


def build_account_host(ctx: HostContext, *, host: str = "127.0.0.1", port: int = 0, **kw) -> DevServer:
    srv = DevServer(host, port, Account(ctx.provider), **kw)
    srv.RequestHandlerClass = AccountHandler
    srv.host_ctx = ctx
    return srv


# ---------------------------------------------------------------------------------------------------- CLI réelle
_CONFIG_KEYS = {"version", "client_id", "client_secret_file", "redirect_uri", "callback_bind", "callback_port",
                "tls_cert_file", "tls_key_file", "state_dir", "features", "pending_ttl_s"}
_FEATURES = {"offline_access", "like_read", "bookmark_read", "bookmark_write"}


def load_owner_config(path) -> dict:
    """Configuration du propriétaire : fichier 0600 hors dépôt, clés strictes, chemins absolus hors dépôt."""
    raw = read_private_path(pathlib.Path(path), 16 * 1024)
    cfg = json.loads(raw.decode("utf-8"), object_pairs_hook=devserver._no_dupes)
    if not isinstance(cfg, dict) or set(cfg) - _CONFIG_KEYS or cfg.get("version") != 1:
        raise ValueError("configuration : clés inconnues ou version != 1")
    feats = cfg.get("features", {})
    if not isinstance(feats, dict) or set(feats) - _FEATURES or not all(type(v) is bool for v in feats.values()):
        raise ValueError("configuration : features invalides")
    secret = None
    if cfg.get("client_secret_file") is not None:
        secret = read_private_path(pathlib.Path(cfg["client_secret_file"]), 1024).decode("utf-8").strip()
    settings = OAuthSettings(client_id=cfg["client_id"], redirect_uri=cfg["redirect_uri"],
                             scopes=minimal_scopes(**feats), client_secret=secret,
                             pending_ttl_s=float(cfg.get("pending_ttl_s", 600)))
    for k in ("tls_cert_file", "tls_key_file", "state_dir"):
        require_outside_repo(pathlib.Path(cfg[k]))
    port = cfg["callback_port"]
    if type(port) is not int or not (1 <= port <= 65535):
        raise ValueError("configuration : callback_port invalide")
    return {"settings": settings, "callback_bind": cfg["callback_bind"], "callback_port": port,
            "tls_cert_file": cfg["tls_cert_file"], "tls_key_file": cfg["tls_key_file"], "state_dir": cfg["state_dir"]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Hôte compte X d'OpenTV (boucle locale + callback HTTPS).")
    ap.add_argument("--config", required=True, help="configuration propriétaire (0600, hors dépôt)")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8790)
    args = ap.parse_args(argv)
    try:
        c = load_owner_config(args.config)
        tls = (c["tls_cert_file"], c["tls_key_file"])
        server_tls_context(*tls)                              # échoue tôt si certificat/clé invalides
        listener = CallbackListener(c["callback_bind"], c["callback_port"], lambda: server_tls_context(*tls),
                                    c["settings"])
        real = UrllibTransport()                              # HTTPS api.x.com:443 seulement, sans proxy/redirection
        ctx = compose(c["settings"], state_dir=c["state_dir"], api_transport=real, oauth_transport=real,
                      listener=listener)
        srv = build_account_host(ctx, host=args.host, port=args.port,
                                 log=lambda line: print(line, file=sys.stderr, flush=True))
    except Exception as e:  # message court, jamais de secret
        print(f"refus de démarrer : {type(e).__name__}: {e}", file=sys.stderr)
        return 2
    print(f"OpenTV X (compte) : http://{args.host}:{srv.port}/ — API "
          f"{'autorisée' if ctx.budget.status()['enabled'] else 'désactivée'}", file=sys.stderr, flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
        listener.close()
        listener.wait_closed()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
