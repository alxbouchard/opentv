"""Façade TÉLÉ du compte X (sans HTTP) pour le service OpenTV Pi : un seul objet derrière la tuile X en mode compte.

Réutilise tels quels `assembly.compose` (AccountManager + ApiBudget + XOfficialProvider sur BudgetedTransport) et
`AccountGateway` (../../gateway.py, injecté : son chemin d'import diffère entre dépôt et installation).

Contrat consommé par `scripts/pi4/opentv_pi/xaccount.py` (via `xaccountlink.py`) :
  status() -> "connected" | "disconnected"                          (mémoire, aucun réseau)
  capabilities() -> {"like": bool, "bookmark": bool}                  (droit COURANT d'écrire, aucun réseau)
  feed() -> {"posts": [...], "capabilities": {...}}                  lève FeedRefused(code)
  set_action(post_id, kind, desired) -> {"status", "value"?}          « denied » sans requête si non prêt
  view() -> {"account": {...}, "feed": "following", "api": {...}}     jamais de jeton, code ni verifier
  connect() -> dict de AccountManager.begin() ; cancel() ; disconnect() -> {"state", "remoteRevoked"} ; close()

Budget : `feed()` n'envoie RIEN sans `x-api-budget.json` du propriétaire (api_disabled) ni au-delà du plafond
(budget_exhausted). Les refus de X (401, 402/usage-capped, 403, 429) sont rendus comme des états lisibles, sans
nouvelle tentative et sans rien facturer de plus.
"""
from __future__ import annotations

import threading
import time
from typing import Callable, Dict

from x_official import ProviderError

from .assembly import ACTION_REQUESTS, HostContext

KINDS = ("like", "bookmark")
# QR abandonné (page partie par le Retour physique, kiosque relancé…) : la télé interroge view() toutes les ~2 s pendant
# un QR ; sans nouvelle d'elle pendant WATCH_S, la demande est annulée et le port LAN refermé (au lieu de 10 min).
WATCH_S = 15.0
FEED_REFUSALS = ("no_account", "api_disabled", "budget_exhausted", "credits", "rate_limited", "forbidden", "upstream")
# Problem JSON de X signalant un refus de CONSOMMATION (crédits épuisés, plafond d'usage/dépense) : hypothèse
# documentée (RAPPORT.md : « solde <= 0 => requêtes bloquées ») ; 402 couvre la forme HTTP standard.
_CREDIT_PROBLEMS = frozenset({"usage-capped", "credits-depleted", "payment-required"})


class FeedRefused(Exception):
    """Fil non servi. `code` ∈ FEED_REFUSALS ; jamais de jeton ni de corps de réponse."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code if code in FEED_REFUSALS else "upstream"


def refusal_for(exc: ProviderError) -> str:
    status = getattr(exc, "http_status", None)
    problem = getattr(exc, "problem", None) or ""
    code = getattr(exc, "code", "") or ""
    if code == "no_credential" or status == 401:
        return "no_account"
    if status == 402 or problem in _CREDIT_PROBLEMS:
        return "credits"
    if status == 429:
        return "rate_limited"
    if status == 403 or code.startswith("missing_scope"):
        return "forbidden"
    return "upstream"


class TvAccount:
    def __init__(self, ctx: HostContext, gateway_factory: Callable[[object], object]):
        self.ctx = ctx
        self._gateway_factory = gateway_factory
        self._gateway = gateway_factory(ctx.provider)
        self._lock = threading.Lock()
        self.watch_s = WATCH_S
        self._seen = time.monotonic()
        self._watcher = None
        self._stop = threading.Event()

    # ------------------------------------------------------------------ état (aucun réseau)
    def status(self) -> str:
        return "connected" if self.ctx.manager.connected else "disconnected"

    def view(self) -> Dict[str, object]:
        self._seen = time.monotonic()
        return self.ctx.public_status()

    def capabilities(self) -> Dict[str, bool]:
        closed = {k: False for k in KINDS}
        if not self.ctx.manager.connected:
            return closed
        b = self.ctx.budget.status()
        if not b["enabled"] or b["remaining"] < ACTION_REQUESTS:
            return closed
        try:
            caps = self.ctx.provider.capabilities()
        except Exception:
            return closed
        out = {}
        for k in KINDS:
            entry = caps.get(f"{k}_write") if isinstance(caps, dict) else None
            out[k] = isinstance(entry, dict) and entry.get("enabled") is True
        return out

    # ------------------------------------------------------------------ fil (budget avant tout envoi)
    def _budget_refusal(self):
        b = self.ctx.budget.status()
        if not b["enabled"]:
            return "api_disabled"
        if b["remaining"] < 1:
            return "budget_exhausted"
        return None

    def feed(self) -> Dict[str, object]:
        m = self.ctx.manager
        if not m.connected:
            raise FeedRefused("no_account")
        why = self._budget_refusal()
        if why:
            raise FeedRefused(why)                    # zéro requête API, zéro refresh
        if not m.ensure_fresh():
            raise FeedRefused("no_account")
        with self._lock:
            gw = self._gateway
        try:
            result = gw.feed()
        except PermissionError:
            raise FeedRefused("no_account") from None
        except ProviderError as e:
            raise FeedRefused(self._budget_refusal() or refusal_for(e)) from None
        except Exception:
            raise FeedRefused(self._budget_refusal() or "upstream") from None
        return {"posts": result["posts"], "capabilities": self.capabilities()}

    def set_action(self, post_id, kind, desired) -> Dict[str, object]:
        if not self.ctx.action_ready():               # compte, budget >= 2 (mutation + relecture), jeton frais
            return {"status": "denied"}
        with self._lock:
            gw = self._gateway
        return gw.action({"postId": post_id, "kind": kind, "desired": desired})

    # ------------------------------------------------------------------ compte
    def connect(self) -> Dict[str, object]:
        r = self.ctx.manager.begin()
        if isinstance(r, dict) and not r.get("error"):
            self._seen = time.monotonic()
            with self._lock:
                if self._watcher is None or not self._watcher.is_alive():
                    self._watcher = threading.Thread(target=self._watch, daemon=True, name="xtv-qr-watch")
                    self._watcher.start()
        return r

    def _watch(self) -> None:
        """Tant qu'un QR est en attente : annule la demande si la télé ne l'affiche plus (aucune vue depuis watch_s)."""
        while not self._stop.wait(min(1.0, self.watch_s / 4)):
            if self.ctx.manager.status().get("state") != "pending":    # consommée, annulée ou expirée
                return
            if time.monotonic() - self._seen > self.watch_s:
                self.ctx.manager.cancel()                              # referme aussi le retour HTTPS
                return

    def cancel(self) -> None:
        self.ctx.manager.cancel()

    def disconnect(self) -> Dict[str, object]:
        out = self.ctx.manager.disconnect()
        with self._lock:                              # aucun post du compte précédent ne reste actionnable
            self._gateway = self._gateway_factory(self.ctx.provider)
        return out

    def close(self) -> None:
        self._stop.set()
        self.ctx.manager.cancel()
        lst = self.ctx.listener
        if lst is not None:
            lst.close()
            lst.wait_closed()
