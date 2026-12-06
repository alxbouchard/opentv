"""Raccord de PRODUCTION de la tuile X en mode compte (xaccount) au compte X officiel d'apps/x-tv/account.

`build(cfg, log)` est appelé UNE fois par `App` au démarrage du service. Il ne fait rien (None, « not_configured »)
tant que OPENTV_X_TV=1 + OPENTV_X_ACCOUNT=1 ne sont pas posés ET que la configuration du propriétaire n'existe pas
(OPENTV_X_ACCOUNT_CONFIG, défaut /etc/opentv/x-account/x-account.json). Sinon il compose, sans les modifier :
  AccountManager (OAuth 2.0 PKCE S256, QR -> téléphone -> callback HTTPS sur le LAN, ou en mode explicite
  `tailscale_ipv4` sur UNE IPv4 Tailscale de la Pi pour UNE IPv4 source exacte, ouvert SEULEMENT pendant une
  demande) + ApiBudget (ZÉRO requête API sans x-api-budget.json du propriétaire) + XOfficialProvider sur
  BudgetedTransport -> UrllibTransport (HTTPS api.x.com:443) + AccountGateway, derrière `x_account.tv.TvAccount`.
Toute configuration inexacte (droits, propriétaire, dépôt Git, certificat, clés JSON) => aucun adaptateur, état
« config_refused » ; seul le NOM du type d'erreur est journalisé (jamais un chemin de secret, un jeton ou une URL).

Seule couture de test : `transport` (le VRAI UrllibTransport avec une résolution épinglée sur la boucle locale) ;
la production n'en passe jamais et aucune variable d'environnement ne permet d'en injecter un.

Modules : installés à plat dans /opt/opentv/lib (x_account/, x_official/, xtv_gateway.py = apps/x-tv/gateway.py
tel quel) ; dans le dépôt, lus depuis apps/x-tv (ajoutés EN FIN de sys.path : jamais d'ombre sur un module installé).
"""
import os
import sys

from . import xaccount

NOT_CONFIGURED, CONFIG_REFUSED, READY = "not_configured", "config_refused", "ready"


def _modules():
    try:
        from xtv_gateway import AccountGateway          # disposition installée (/opt/opentv/lib)
    except ImportError:
        apps = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))))), "apps", "x-tv")
        for p in (apps, os.path.join(apps, "account"), os.path.join(apps, "provider")):
            if os.path.isdir(p) and p not in sys.path:
                sys.path.append(p)
        from gateway import AccountGateway              # dépôt : apps/x-tv/gateway.py
    from x_account.assembly import compose, load_owner_config
    from x_account.callback import CallbackListener, server_tls_context
    from x_account.tv import FeedRefused, TvAccount
    from x_official import UrllibTransport
    return {"AccountGateway": AccountGateway, "compose": compose, "load_owner_config": load_owner_config,
            "CallbackListener": CallbackListener, "server_tls_context": server_tls_context,
            "FeedRefused": FeedRefused, "TvAccount": TvAccount, "UrllibTransport": UrllibTransport}


class Adapter:
    """Contrat de xaccount (status/capabilities/feed/set_action) + compte (view/connect/cancel/disconnect/close)."""

    def __init__(self, tv, refused_cls):
        self.tv, self._refused = tv, refused_cls

    def status(self):
        return self.tv.status()

    def capabilities(self):
        return self.tv.capabilities()

    def feed(self):
        try:
            return self.tv.feed()
        except self._refused as e:
            if e.code == "no_account":
                raise xaccount.AuthRequired() from None
            raise xaccount.Refused(e.code) from None

    def set_action(self, post_id, kind, desired):
        return self.tv.set_action(post_id, kind, desired)

    def view(self):
        return self.tv.view()

    def connect(self):
        return self.tv.connect()

    def cancel(self):
        self.tv.cancel()

    def disconnect(self):
        return self.tv.disconnect()

    def close(self):
        self.tv.close()


def build(cfg, log, transport=None, require_flags=True):
    """-> (adaptateur | None, raison). Jamais d'exception : le service démarre même si X est mal configuré.
    `require_flags=False` : commande d'administration seulement (le fichier env root 0640 n'est pas lisible par opentv)."""
    if require_flags and not (cfg.x_tv and getattr(cfg, "x_account", False)):
        return None, NOT_CONFIGURED
    path = cfg.x_account_config
    if not os.path.lexists(path):
        log("x_account_link", state=NOT_CONFIGURED)
        return None, NOT_CONFIGURED
    try:
        m = _modules()
        c = m["load_owner_config"](path)
        tls = (c["tls_cert_file"], c["tls_key_file"])
        m["server_tls_context"](*tls)                   # échoue tôt : certificat/clé absents, mal protégés
        listener = m["CallbackListener"](c["callback_bind"], c["callback_port"],
                                         lambda: m["server_tls_context"](*tls), c["settings"],
                                         peer_ipv4=c["callback_peer_ipv4"])
        real = transport if transport is not None else m["UrllibTransport"]()
        ctx = m["compose"](c["settings"], state_dir=c["state_dir"], api_transport=real, oauth_transport=real,
                           listener=listener)
        tv = m["TvAccount"](ctx, m["AccountGateway"])
    except Exception as e:   # noqa: BLE001 - type seulement : le message peut citer un chemin
        log("x_account_link", state=CONFIG_REFUSED, error=type(e).__name__)
        return None, CONFIG_REFUSED
    log("x_account_link", state=READY, account=tv.status(), api=bool(ctx.budget.status()["enabled"]))
    return Adapter(tv, m["FeedRefused"]), READY


def cli(cfg, action, value=None):
    """`opentv-pi x-account status|budget` -> (rapport sans secret, code de sortie). À lancer sous le compte du
    service (sudo -u opentv) : les fichiers privés exigent ce propriétaire. Aucun réseau, aucun port ouvert."""
    quiet = lambda *a, **k: None   # noqa: E731
    adapter, reason = build(cfg, quiet, require_flags=False)
    if adapter is None:
        return {"ok": False, "configured": False, "reason": reason, "config": cfg.x_account_config}, 1
    try:
        if action == "budget":
            from x_account.budget import BUDGET_FILE
            from x_account.securefile import remove_private, write_private_atomic
            d = adapter.tv.ctx.budget.dir
            if value == "off":
                remove_private(d, BUDGET_FILE)
            elif value and value.isdigit() and 1 <= int(value) <= 1000:
                body = '{"version": 1, "api_enabled": true, "max_requests_per_utc_day": %d}' % int(value)
                write_private_atomic(d, BUDGET_FILE, body.encode("ascii"))
            else:
                return {"ok": False, "error": "budget : N entre 1 et 1000, ou off"}, 2
        v = adapter.view()
    finally:
        adapter.close()
    acc = {k: val for k, val in v["account"].items() if k != "authorizeUrl"}
    return {"ok": True, "configured": True, "account": acc, "api": v["api"], "feed": v.get("feed")}, 0
