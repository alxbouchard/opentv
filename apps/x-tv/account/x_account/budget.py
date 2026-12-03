"""Consommation X API : DÉSACTIVÉE tant que le propriétaire n'a pas écrit une autorisation explicite.

- `x-api-budget.json` (0600, écrit par le propriétaire, relu à CHAQUE requête : le supprimer coupe aussitôt) :
  `{"version": 1, "api_enabled": true, "max_requests_per_utc_day": N}` avec 1 <= N <= 1000.
- `x-api-usage.json` (0600, tenu par ce module) : requêtes comptées par jour UTC, persistées AVANT l'envoi (une
  requête en échec compte quand même : borne conservatrice).
- `BudgetedTransport` : liste POSITIVE (méthode, chemin) des endpoints de l'adaptateur ; tout le reste est refusé
  avant le réseau. Les endpoints OAuth (/2/oauth2/*) n'y figurent pas : ils passent par `OAuthTransport`.
"""
from __future__ import annotations

import datetime
import json
import re
import threading
import time
import urllib.parse
from typing import Callable, Dict, Optional

from x_official.transport import HttpRequest, HttpResponse, TransportError, url_allowed

from .securefile import InsecurePath, read_private, write_private_atomic

BUDGET_FILE = "x-api-budget.json"
USAGE_FILE = "x-api-usage.json"
MAX_DAILY = 1000

_ID = r"[0-9]{1,19}"
API_ENDPOINTS = (
    ("GET", re.compile(r"/2/users/me")),
    ("GET", re.compile(rf"/2/users/{_ID}/timelines/reverse_chronological")),
    ("GET", re.compile(rf"/2/users/{_ID}/liked_tweets")),
    ("GET", re.compile(rf"/2/users/{_ID}/bookmarks")),
    ("POST", re.compile(rf"/2/users/{_ID}/bookmarks")),
    ("DELETE", re.compile(rf"/2/users/{_ID}/bookmarks/{_ID}")),
    ("POST", re.compile(rf"/2/users/{_ID}/likes")),
    ("DELETE", re.compile(rf"/2/users/{_ID}/likes/{_ID}")),
)
OAUTH_ENDPOINTS = (("POST", re.compile(r"/2/oauth2/token")), ("POST", re.compile(r"/2/oauth2/revoke")))


def endpoint_allowed(req: HttpRequest, table) -> bool:
    if not url_allowed(req.url):
        return False
    path = urllib.parse.urlsplit(req.url).path
    return any(req.method == m and rx.fullmatch(path) for m, rx in table)


class ApiBudget:
    def __init__(self, state_dir, *, wallclock: Callable[[], float] = time.time):
        self.dir = state_dir
        self.wallclock = wallclock
        self._lock = threading.Lock()

    def _day(self) -> str:
        return datetime.datetime.fromtimestamp(self.wallclock(), datetime.timezone.utc).strftime("%Y-%m-%d")

    def _limit(self) -> Optional[int]:
        """Limite quotidienne autorisée, ou None (désactivé, fichier absent/invalide/non privé)."""
        try:
            j = json.loads(read_private(self.dir / BUDGET_FILE, 4096).decode("utf-8"))
        except (OSError, InsecurePath, ValueError):
            return None
        if not isinstance(j, dict) or j.get("version") != 1 or j.get("api_enabled") is not True:
            return None
        n = j.get("max_requests_per_utc_day")
        if type(n) is not int or not (1 <= n <= MAX_DAILY):
            return None
        return n

    def _used(self, day: str) -> Optional[int]:
        try:
            j = json.loads(read_private(self.dir / USAGE_FILE, 4096).decode("utf-8"))
        except FileNotFoundError:
            return 0
        except (OSError, InsecurePath, ValueError):
            return None   # compteur illisible : on ne devine pas, on refuse
        if not isinstance(j, dict) or type(j.get("requests")) is not int or j["requests"] < 0:
            return None
        return j["requests"] if j.get("day") == day else 0

    def status(self) -> Dict[str, object]:
        with self._lock:
            limit = self._limit()
            if limit is None:
                return {"enabled": False, "reason": "api_not_authorized_by_owner", "limit": 0, "used": 0,
                        "remaining": 0}
            used = self._used(self._day())
            if used is None:
                return {"enabled": False, "reason": "usage_counter_unreadable", "limit": limit, "used": 0,
                        "remaining": 0}
            return {"enabled": True, "reason": "ok", "limit": limit, "used": used, "remaining": max(0, limit - used)}

    def take(self) -> bool:
        """Réserve UNE requête (persistée avant l'envoi). False = refus, rien ne doit partir."""
        with self._lock:
            limit = self._limit()
            if limit is None:
                return False
            day = self._day()
            used = self._used(day)
            if used is None or used >= limit:
                return False
            try:
                write_private_atomic(self.dir, USAGE_FILE, json.dumps({"day": day, "requests": used + 1}).encode())
            except OSError:
                return False
            return True


class BudgetedTransport:
    """Transport de l'adaptateur : liste positive d'endpoints + budget, puis transport HTTPS réel injecté."""

    def __init__(self, inner, budget: ApiBudget):
        self.inner, self.budget = inner, budget

    def __call__(self, req: HttpRequest) -> HttpResponse:
        if not endpoint_allowed(req, API_ENDPOINTS):
            raise TransportError("endpoint_refused")
        if not self.budget.take():
            raise TransportError("api_budget_refused")
        return self.inner(req)


class OAuthTransport:
    """Transport des seuls endpoints OAuth officiels (jeton, révocation). Hors budget API, borné par l'état."""

    def __init__(self, inner):
        self.inner = inner

    def __call__(self, req: HttpRequest) -> HttpResponse:
        auth = req.header("Authorization")
        if not endpoint_allowed(req, OAUTH_ENDPOINTS) or (auth is not None and not auth.startswith("Basic ")):
            raise TransportError("endpoint_refused")   # jamais de jeton Bearer vers les endpoints OAuth
        return self.inner(req)
