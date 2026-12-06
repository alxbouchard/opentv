"""Assemblage du compte X SANS serveur HTTP : réutilisé tel quel par l'hôte de dev (`../host.py`) et par le service
OpenTV Pi (`scripts/pi4/opentv_pi/xaccountlink.py`, via `tv.TvAccount`).

  compose() : TokenStore (0600/0700) + ApiBudget (zéro requête sans x-api-budget.json du propriétaire)
              + AccountManager (PKCE S256, callback HTTPS à la demande) + XOfficialProvider sur BudgetedTransport.
  load_owner_config() : configuration du propriétaire (0600, hors dépôt, clés strictes) -> réglages + chemins.

Aucun secret n'est journalisé ni rendu par ce module ; les messages d'erreur ne contiennent ni jeton ni secret.
"""
from __future__ import annotations

import json
import pathlib
import time
from dataclasses import dataclass
from typing import Callable, Optional

from x_official import ProviderConfig, XOfficialProvider

from .budget import ApiBudget, BudgetedTransport, OAuthTransport
from .callback import TAILSCALE_IPV4, tailscale_pair
from .config import OAuthSettings, minimal_scopes
from .oauth import AccountManager
from .securefile import read_private_path, require_outside_repo
from .store import TokenStore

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
    listener: Optional[object]

    def public_status(self) -> dict:
        b = self.budget.status()
        return {"account": self.manager.status(), "feed": "following",
                "api": {k: b[k] for k in ("enabled", "reason", "limit", "used", "remaining")}}

    def action_ready(self) -> bool:
        if not self.manager.connected:
            return False
        b = self.budget.status()
        if not b["enabled"] or b["remaining"] < ACTION_REQUESTS:
            return False
        return self.manager.ensure_fresh()


def compose(settings: OAuthSettings, *, state_dir, api_transport, oauth_transport,
            listener=None, provider_config: Optional[ProviderConfig] = None,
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


# ---------------------------------------------------------------------------------------------- configuration
CONFIG_KEYS = frozenset({"version", "client_id", "client_secret_file", "redirect_uri", "callback_bind", "callback_port",
                         "tls_cert_file", "tls_key_file", "state_dir", "features", "pending_ttl_s",
                         "callback_mode", "callback_peer_ipv4"})
TAILSCALE_KEYS = frozenset({"callback_mode", "callback_peer_ipv4"})   # mode optionnel : les deux, ou aucune
FEATURES = frozenset({"offline_access", "like_read", "bookmark_read", "bookmark_write"})


def _no_dupes(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise ValueError("clé dupliquée")
        out[k] = v
    return out


def load_owner_config(path) -> dict:
    """Configuration du propriétaire : fichier 0600 du processus, hors dépôt, clés strictes, chemins absolus hors
    dépôt. Lève une exception (sans secret dans le message) si quoi que ce soit est inexact."""
    raw = read_private_path(pathlib.Path(path), 16 * 1024)
    cfg = json.loads(raw.decode("utf-8"), object_pairs_hook=_no_dupes)
    if not isinstance(cfg, dict) or set(cfg) - CONFIG_KEYS or cfg.get("version") != 1:
        raise ValueError("configuration : clés inconnues ou version != 1")
    feats = cfg.get("features", {})
    if not isinstance(feats, dict) or set(feats) - FEATURES or not all(type(v) is bool for v in feats.values()):
        raise ValueError("configuration : features invalides")
    secret = None
    if cfg.get("client_secret_file") is not None:
        secret = read_private_path(pathlib.Path(cfg["client_secret_file"]), 1024).decode("utf-8").strip()
    settings = OAuthSettings(client_id=cfg["client_id"], redirect_uri=cfg["redirect_uri"],
                             scopes=minimal_scopes(**feats), client_secret=secret,
                             pending_ttl_s=float(cfg.get("pending_ttl_s", 600)))
    for k in ("tls_cert_file", "tls_key_file", "state_dir"):
        if not isinstance(cfg.get(k), str):
            raise ValueError("configuration : %s manquant" % k)
        require_outside_repo(pathlib.Path(cfg[k]))
    port = cfg["callback_port"]
    if type(port) is not int or not (1 <= port <= 65535):
        raise ValueError("configuration : callback_port invalide")
    peer = None
    if TAILSCALE_KEYS & set(cfg):
        # Mode explicite : callback_mode exact ET l'IPv4 du téléphone ; partiel, inconnu ou hybride (écoute LAN,
        # IPv6, boucle locale, même adresse) => refus. Aucun repli silencieux sur le mode historique.
        if cfg.get("callback_mode") != TAILSCALE_IPV4 or "callback_peer_ipv4" not in cfg:
            raise ValueError("configuration : mode tailscale_ipv4 partiel ou inconnu")
        tailscale_pair(cfg.get("callback_bind"), cfg["callback_peer_ipv4"])
        peer = cfg["callback_peer_ipv4"]
    return {"settings": settings, "callback_bind": cfg["callback_bind"], "callback_port": port,
            "callback_peer_ipv4": peer,
            "tls_cert_file": cfg["tls_cert_file"], "tls_key_file": cfg["tls_key_file"], "state_dir": cfg["state_dir"]}
