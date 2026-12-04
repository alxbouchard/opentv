"""Compte X d'OpenTV (stdlib) : OAuth 2.0 PKCE délégué au téléphone, jetons côté serveur, budget API explicite.

Contrat d'intégration : ../README.md.
"""
import pathlib as _pathlib
import sys as _sys

# Dépôt : apps/x-tv/provider (x_official). Installé (/opt/opentv/lib) : x_official est déjà voisin, rien n'est ajouté.
_PROVIDER = str(_pathlib.Path(__file__).resolve().parents[2] / "provider")
if _pathlib.Path(_PROVIDER, "x_official").is_dir() and _PROVIDER not in _sys.path:
    _sys.path.insert(0, _PROVIDER)

from .budget import ApiBudget, BudgetedTransport, OAuthTransport  # noqa: E402
from .config import OAuthSettings, minimal_scopes, validate_redirect_uri  # noqa: E402
from .oauth import AccountManager, s256  # noqa: E402
from .securefile import InsecurePath  # noqa: E402
from .store import StoreError, TokenSet, TokenStore  # noqa: E402

__all__ = ["AccountManager", "ApiBudget", "BudgetedTransport", "OAuthTransport", "OAuthSettings", "minimal_scopes",
           "validate_redirect_uri", "s256", "InsecurePath", "StoreError", "TokenSet", "TokenStore"]
