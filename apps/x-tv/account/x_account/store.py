"""Stockage des jetons OAuth X côté serveur uniquement (jamais renvoyés au client web, jamais dans le dépôt)."""
from __future__ import annotations

import json
import pathlib
import re
from dataclasses import dataclass, field
from typing import FrozenSet, Optional

from .securefile import InsecurePath, check_private_dir, read_private, remove_private, write_private_atomic

TOKENS_FILE = "x-oauth-tokens.json"
_TOKEN = re.compile(r"^[\x21-\x7e]{1,4096}$")   # ASCII visible, sans espace ni retour ligne
_SCOPE = re.compile(r"^[a-z.]{1,64}$")


class StoreError(Exception):
    pass


def valid_token(t) -> bool:
    return isinstance(t, str) and bool(_TOKEN.match(t))


def parse_scope(s) -> Optional[FrozenSet[str]]:
    if not isinstance(s, str):
        return None
    parts = s.split(" ")
    if not parts or not all(_SCOPE.match(p) for p in parts):
        return None
    return frozenset(parts)


@dataclass(frozen=True)
class TokenSet:
    access_token: str = field(repr=False)
    expires_at: float                         # horloge murale (epoch s) : survit au redémarrage
    scopes: FrozenSet[str]
    refresh_token: Optional[str] = field(default=None, repr=False)

    def __post_init__(self):
        if not valid_token(self.access_token):
            raise StoreError("access_token invalide")
        if self.refresh_token is not None and not valid_token(self.refresh_token):
            raise StoreError("refresh_token invalide")
        if not isinstance(self.expires_at, (int, float)) or isinstance(self.expires_at, bool):
            raise StoreError("expires_at invalide")
        if not isinstance(self.scopes, frozenset) or not all(isinstance(s, str) and _SCOPE.match(s)
                                                              for s in self.scopes):
            raise StoreError("scopes invalides")


class TokenStore:
    """Un fichier JSON 0600 dans un répertoire 0700 hors dépôt, écrit atomiquement."""

    def __init__(self, state_dir):
        self.dir: pathlib.Path = check_private_dir(state_dir)

    def load(self) -> Optional[TokenSet]:
        try:
            raw = read_private(self.dir / TOKENS_FILE, 16 * 1024)
        except FileNotFoundError:
            return None
        except (OSError, InsecurePath) as e:
            raise StoreError(f"jetons illisibles ({type(e).__name__})") from None
        try:
            j = json.loads(raw.decode("utf-8"))
            if not isinstance(j, dict) or j.get("version") != 1:
                raise ValueError
            scopes = parse_scope(j.get("scope"))
            if scopes is None:
                raise ValueError
            return TokenSet(j["access_token"], float(j["expires_at"]), scopes, j.get("refresh_token"))
        except (ValueError, KeyError, TypeError, StoreError):
            raise StoreError("fichier de jetons invalide") from None

    def save(self, t: TokenSet) -> None:
        body = {"version": 1, "access_token": t.access_token, "expires_at": t.expires_at,
                "scope": " ".join(sorted(t.scopes))}
        if t.refresh_token is not None:
            body["refresh_token"] = t.refresh_token
        write_private_atomic(self.dir, TOKENS_FILE, json.dumps(body, separators=(",", ":")).encode("utf-8"))

    def clear(self) -> None:
        remove_private(self.dir, TOKENS_FILE)
