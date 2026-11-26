"""X TV — sortie « appareil » de x.com vers /tv par la touche Retour Samsung (KEY_EXIT 174), sans JavaScript de page.

Terrain (Pi 0.7.7) : la touche Retour de la télécommande Samsung arrive en KEY_EXIT (174) sur le périphérique d'entrée
CEC du noyau (vc4-hdmi), mais Chromium/Wayland ne délivre AUCUN keydown à la page : nav.js ne peut rien et Alex reste
coincé sur x.com. Relancer opentv-kiosk.service ramène toujours /tv (prouvé terrain). Chaîne bornée, trois comptes :

1. opentv.service (compte opentv) tient le témoin « X ouvert » `/run/opentv/x-active` (0644, JSON {v, boot_id}) :
   posé SEULEMENT par POST /api/tv/x/presence {"active": true} (portes TV complètes : loopback, Host, UID kiosque, clé
   TV) juste avant que /tv n'ouvre X ; retiré à chaque chargement de /tv et au démarrage du service.
2. opentv-x-escape.service (compte opentv-keys, groupe input par l'unité seulement, sans réseau ni capacité) : lit le
   témoin toutes les POLL_S ; evdev armé SEULEMENT pendant que le témoin est valide, et SEULEMENT sur les périphériques
   CEC `vc4-hdmi*` exposant KEY_EXIT (choisis dynamiquement, rebalayés : débranchement/rebranchement) — jamais un
   clavier : la saisie privée d'Alex n'est jamais lue. Seul KEY_EXIT appui (value=1) compte : répétitions/relâchés
   ignorés, au plus une demande par HELPER_MIN_INTERVAL_S. Demande = fichier `request` au contenu fixe, posé
   atomiquement dans /run/opentv-x-escape (son dossier d'exécution).
3. opentv-x-escape.path -> opentv-x-escape-action.service (root, oneshot, sans réseau, sans périphérique) : demande
   vérifiée (régulier, lien unique, propriétaire opentv-keys, contenu exact) puis TOUJOURS retirée ; témoin revérifié
   (propriétaire opentv, même boot) ; au plus une relance par ACTION_MIN_INTERVAL_S ; puis UNE commande exacte
   RESTART_ARGV. Témoin absent (page /tv) : rien, jamais de relance inconditionnelle.

Canari 0.7.8 (preuve côté evdev, jamais une action) : pendant que le témoin est valide, l'aide compte aussi les APPUIS
(value=1, jamais les répétitions : comparables 1:1 aux appuis physiques comptés par la page) de navigation du MÊME
périphérique CEC par CLASSE seulement — `move` (↑ ↓ ← →, sans direction) et `ok` (OK/Entrée). Ces compteurs restent
en MÉMOIRE de l'aide : jamais journalisés (aucune trace d'activité ni de rythme dans journald), jamais écrits sur
disque. Lecture root seulement par NavServer : socket Unix NAV_SOCK dans le dossier d'exécution de l'aide (tmpfs /run,
0600), pair vérifié par SO_PEERCRED (UID 0 ; contrôle indisponible = refus), une ligne JSON fermée, rien lu du client ;
vivants NAV_TTL_S après le dernier armement/appui/désarmement, puis oubliés. `sudo opentv-pi x-probe` (read_nav :
socket du compte de l'aide, jamais un lien, UID du processus SERVEUR vérifié par SO_PEERCRED avant toute lecture,
vue revalidée ; contrôle indisponible = refus) les joint à la sonde de l'extension : ils séparent « la touche n'arrive
pas au Pi » de « elle n'atteint pas la page ». Seule KEY_EXIT produit une demande.

Fail-safe : tout doute (témoin illisible, lien, propriétaire, boot_id, demande invalide) = aucune action. Rien de
saisi n'est lu, journalisé ni transmis ; aucun code de touche n'est journalisé.

Retour COURT dans X (OPENTV_X_BACK=1, défaut ; 0 = ancien contrat : chaque appui relance le kiosque). Cause terrain :
chaque appui KEY_EXIT relançait le kiosque, donc un Retour depuis un post ou une fenêtre quittait X. Désormais :
- appui (value=1) : l'aide pose l'événement `remote` {op:"back", id aléatoire, t monotone, boot_id} (0644, son dossier)
  et attend un accusé ACK_S ; opentv.service (RemoteRelay) le livre au plus DELIVER_S après l'appui à l'attente bornée
  de l'extension (POST REMOTE_PATH, portes TV + Origin de l'extension) ; xremote.js décide (page précédente, fil,
  focus sur Fermer d'une fenêtre, bandeau de confirmation au fil, ou OpenTV) et l'accuse (POST REMOTE_ACK_PATH ->
  `/run/opentv/x-remote-ack`, propriétaire opentv) ; elle n'agit QUE si cet accusé est accepté (premier, par un document
  qui l'a reçu, document visible et inchangé) ; un appui antérieur au document n'est jamais rejoué (accusé « stale »
  par le service : page vivante, rien fait) ; aucun accusé à temps (page en erreur, extension ou service en panne) :
  la relance bornée ci-dessus, inchangée (filet) ;
- tenue ≥ HOLD_S (répétition ou relâché du MÊME appui, jamais déduite d'une minuterie) : op « exit » (OpenTV) ; témoin
  toujours là après EXIT_GRACE_S (accusé « exit » compris) : relance du kiosque. Aucune touche injectée, aucun clic.
"""
import collections
import fcntl
import json
import os
import re
import socket
import stat
import struct
import subprocess
import threading
import time

from . import bootid, evkeys, xcontext

MARKER = "x-active"
REMOTE = "remote"                       # événement de l'aide (REQUEST_DIR), lu par opentv.service
REMOTE_ACK = "x-remote-ack"             # accusé d'opentv.service (son dossier d'exécution), lu par l'aide
REMOTE_PATH = "/api/tv/x/remote"
REMOTE_ACK_PATH = "/api/tv/x/remote/ack"
REMOTE_OPS = frozenset(("back", "exit"))
REMOTE_PAGE_RESULTS = frozenset(("back", "feed", "modal", "confirm", "exit", "busy"))   # décisions de la page
REMOTE_RESULTS = REMOTE_PAGE_RESULTS | {"stale"}   # + « stale » : écrit par le service seul (appui antérieur à la page)
REMOTE_ID_RE = re.compile(r"[0-9a-f]{16}")
REMOTE_BODY_MAX = 256
REMOTE_WAIT_S = 8.0                     # < échéance d'une connexion (bounded.DEADLINE_S), < 30 s (service MV3)
REMOTE_POLL_S = 0.05
REMOTE_WAITERS_MAX = 2                  # attentes simultanées (un seul onglet au kiosque) : jamais les 16 emplacements
REMOTE_PAGES_MAX = 8                    # documents connus (jeton aléatoire par document) : naissance, livraisons
BACK_MIN_INTERVAL_S = 0.3               # anti-rebond d'un appui court (deux appuis voulus restent possibles)
HOLD_S = 1.0
DELIVER_S = 1.5                         # âge max d'un événement livré à la page (< ACK_S : jamais page ET relance)
ACK_S = 3.0
EXIT_GRACE_S = 4.0
CLOCK_SLACK_S = 0.05                    # même horloge monotone (aide/service) : tolérance de lecture seulement
PRESENCE_PATH = "/api/tv/x/presence"
REQUEST = "request"
REQUEST_BODY = '{"op":"x_exit","v":1}\n'
REQUEST_DIR = "/run/opentv-x-escape"
STAMP_DIR = "/run/opentv-x-escape-action"
STAMP = "last"
MAX_FILE = 256
KEY_EXIT = 174
NAV_MOVE_CODES = frozenset((103, 105, 106, 108))   # KEY_UP, KEY_LEFT, KEY_RIGHT, KEY_DOWN
NAV_OK_CODES = frozenset((28, 352, 353))            # KEY_ENTER (Select CEC remappé), KEY_OK, KEY_SELECT
NAV_COUNT_MAX = 1000000
NAV_TTL_S = 120.0                                   # même TTL que la sonde de l'extension (xprobe.TTL_S)
NAV_SOCK = "nav.sock"                               # dans REQUEST_DIR (RuntimeDirectory de l'aide, tmpfs)
NAV_SOCK_UIDS = frozenset({0})                      # lecture opérateur : root seulement
NAV_SOCK_TIMEOUT_S = 1.0
NAV_VIEW_MAX = 512
POLL_S = 0.5
NAV_STOP_JOIN_S = NAV_SOCK_TIMEOUT_S + 4 * POLL_S   # arrêt : > une connexion servie + deux délais de accept
HELPER_MIN_INTERVAL_S = 3.0
ACTION_MIN_INTERVAL_S = 10.0
RESTART_TIMEOUT_S = 15
RESTART_ARGV = ("systemctl", "restart", "--no-block", "opentv-kiosk.service")
DEVICE_NAME_RE = re.compile(r"vc4-hdmi(-[0-9])?")
_DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
_READ_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
# Témoin lu par l'aide (opentv-keys) dans /run/opentv 0751 : « autres » = exécution SEULE (traversée, pas de listing).
# open(O_RDONLY) du dossier exige la lecture -> EACCES terrain, l'aide ne s'armait jamais. Linux : fd de CHEMIN
# (O_PATH) = aucune lecture/écriture/listing possible par ce fd, seulement openat du nom connu (exécution suffit).
# Hors Linux (tests macOS) : repli O_RDONLY, comportement inchangé. Jamais d'élargissement du mode ni du groupe.
def _marker_dir_flags(o_path):
    return (o_path if o_path else os.O_RDONLY) | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC


_MARKER_DIR_FLAGS = _marker_dir_flags(getattr(os, "O_PATH", 0))


def _noop(event, **fields):
    pass


def _boot_id():
    return bootid.read()


def _read_small(dfd, name, owner_uid):
    """Contenu d'un petit fichier régulier, lien unique, propriétaire attendu (None = non vérifié) ; None sinon."""
    try:
        fd = os.open(name, _READ_FLAGS, dir_fd=dfd)
    except OSError:
        return None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_size > MAX_FILE:
            return None
        if owner_uid is not None and st.st_uid != owner_uid:
            return None
        data = os.read(fd, MAX_FILE + 1)
        return data if len(data) <= MAX_FILE else None
    except OSError:
        return None
    finally:
        os.close(fd)


def _write_atomic(dfd, name, data, exclusive=False):
    """Écrit `name` (0644) par un brouillon puis rename dans le MÊME dossier ouvert (aucun lien suivi)."""
    tmp = name + ".tmp"
    try:
        os.unlink(tmp, dir_fd=dfd)
    except FileNotFoundError:
        pass
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o644, dir_fd=dfd)
    try:
        os.fchmod(fd, 0o644)   # UMask=0077 des unités : lisible par le compte de l'aide / root
        os.write(fd, data)
    finally:
        os.close(fd)
    if exclusive:
        try:
            os.stat(name, dir_fd=dfd, follow_symlinks=False)
            os.unlink(tmp, dir_fd=dfd)
            return False   # une demande attend déjà : jamais réécrite
        except FileNotFoundError:
            pass
    os.rename(tmp, name, src_dir_fd=dfd, dst_dir_fd=dfd)
    return True


# --------------------------------------------------------------------------------------------- témoin (opentv)
def set_marker(run_dir, active, boot_id=None):
    """opentv.service : pose (active) ou retire le témoin « X ouvert ». -> True si l'état demandé est en place."""
    try:
        dfd = os.open(run_dir, _DIR_FLAGS)
    except OSError:
        return False
    try:
        if not active:
            try:
                os.unlink(MARKER, dir_fd=dfd)
            except FileNotFoundError:
                pass
            return True
        b = _boot_id() if boot_id is None else boot_id
        body = json.dumps({"v": 1, "boot_id": b}, sort_keys=True).encode("utf-8")
        return _write_atomic(dfd, MARKER, body)
    except OSError:
        return False
    finally:
        os.close(dfd)


def read_marker(run_dir, owner_uid, boot_id=None):
    """Témoin valide ? (régulier, lien unique, propriétaire `owner_uid`, ≤ MAX_FILE, JSON v=1, même boot_id)."""
    try:
        dfd = os.open(run_dir, _MARKER_DIR_FLAGS)
    except OSError:
        return False
    try:
        try:
            if not stat.S_ISDIR(os.fstat(dfd).st_mode):   # O_PATH|O_NOFOLLOW : un lien ne passe jamais
                return False
        except OSError:
            return False
        data = _read_small(dfd, MARKER, owner_uid)   # openat O_RDONLY du nom connu ; rien n'est écrit via dfd
    finally:
        os.close(dfd)
    if data is None:
        return False
    try:
        doc = json.loads(data.decode("utf-8"))
    except (ValueError, UnicodeDecodeError, RecursionError):
        return False
    if not isinstance(doc, dict) or doc.get("v") != 1 or not isinstance(doc.get("boot_id"), str):
        return False
    b = _boot_id() if boot_id is None else boot_id
    return doc["boot_id"] == b


# --------------------------------------------------------------------------------------------- aide (opentv-keys)
class ExitDecoder:
    """Seul KEY_EXIT appuyé (value=1) produit « exit » ; tout autre code, répétition ou relâché : rien."""

    def feed(self, data):
        out = []
        for off in range(0, len(data) - evkeys.EVENT_SIZE + 1, evkeys.EVENT_SIZE):
            _, _, typ, code, value = struct.unpack_from(evkeys.EVENT_FMT, data, off)
            if typ == evkeys.EV_KEY and code == KEY_EXIT and value == 1:
                out.append("exit")
        return out


class NavClassDecoder(ExitDecoder):
    """KEY_EXIT appuyé -> « exit » (exactement comme ExitDecoder) ; appui (value=1) d'une flèche -> « move », d'OK/Entrée
    -> « ok » (classes seulement, jamais la direction) ; tout autre code, répétition ou relâché : rien."""

    def feed(self, data):
        out = []
        for off in range(0, len(data) - evkeys.EVENT_SIZE + 1, evkeys.EVENT_SIZE):
            _, _, typ, code, value = struct.unpack_from(evkeys.EVENT_FMT, data, off)
            if typ != evkeys.EV_KEY or value != 1:
                continue
            if code == KEY_EXIT:
                out.append("exit")
            elif code in NAV_MOVE_CODES:
                out.append("move")
            elif code in NAV_OK_CODES:
                out.append("ok")
        return out


class ReturnDecoder(NavClassDecoder):
    """NavClassDecoder + TENUE de KEY_EXIT seulement : répétition (value=2) -> « exit_repeat », relâché (0) ->
    « exit_up » (preuves que le MÊME appui dure). Flèches/OK : appuis seulement, comme NavClassDecoder."""

    def feed(self, data):
        out = []
        for off in range(0, len(data) - evkeys.EVENT_SIZE + 1, evkeys.EVENT_SIZE):
            _, _, typ, code, value = struct.unpack_from(evkeys.EVENT_FMT, data, off)
            if typ != evkeys.EV_KEY:
                continue
            if code == KEY_EXIT and value in (0, 1, 2):
                out.append(("exit_up", "exit", "exit_repeat")[value])
            elif value == 1 and code in NAV_MOVE_CODES:
                out.append("move")
            elif value == 1 and code in NAV_OK_CODES:
                out.append("ok")
        return out


def _eviocgname(length=256):
    return (2 << 30) | (length << 16) | (ord("E") << 8) | 0x06


def device_name(fd):
    buf = bytearray(256)
    try:
        n = fcntl.ioctl(fd, _eviocgname(len(buf)), buf, True)
    except OSError:
        return None
    raw = bytes(buf[:n if isinstance(n, int) and 0 < n <= len(buf) else len(buf)]).split(b"\0", 1)[0]
    return raw.decode("utf-8", "replace")


def make_device_filter(name_fn=device_name, keys_fn=evkeys._has_any_key):
    """Périphérique retenu SEULEMENT si son nom est exactement `vc4-hdmi[-N]` (adaptateur CEC du Pi) et qu'il expose
    KEY_EXIT : jamais un clavier, une souris ou une télécommande USB (aucune saisie lue)."""
    def ok(fd):
        name = name_fn(fd)
        return isinstance(name, str) and bool(DEVICE_NAME_RE.fullmatch(name)) and bool(keys_fn(fd, (KEY_EXIT,)))
    return ok


def _watcher(on_key, decoder_factory):
    return evkeys.KeyWatcher(on_key, has_key=make_device_filter(), decoder_factory=decoder_factory)


def write_request(request_dir):
    """-> "written" | "pending" | "failed" (dossier absent, lien, écriture impossible)."""
    try:
        dfd = os.open(request_dir, _DIR_FLAGS)
    except OSError:
        return "failed"
    try:
        return "written" if _write_atomic(dfd, REQUEST, REQUEST_BODY.encode("utf-8"), exclusive=True) else "pending"
    except OSError:
        return "failed"
    finally:
        os.close(dfd)


# --------------------------------------------------------------------------------------------- Retour court (pont)
def _doc_json(dfd, name, owner_uid):
    data = _read_small(dfd, name, owner_uid)
    try:
        doc = json.loads(data.decode("utf-8")) if data is not None else None
    except (ValueError, UnicodeDecodeError, RecursionError):
        return None
    return doc if isinstance(doc, dict) else None


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and abs(v) < 1e12


def write_remote(request_dir, op, rid, t, boot_id):
    """(aide) Événement `remote` remplacé atomiquement (0644). -> True si posé."""
    body = json.dumps({"v": 1, "op": op, "id": rid, "t": t, "boot_id": boot_id}, sort_keys=True)   # jamais arrondi
    try:
        dfd = os.open(request_dir, _DIR_FLAGS)
    except OSError:
        return False
    try:
        return _write_atomic(dfd, REMOTE, body.encode("utf-8"))
    except OSError:
        return False
    finally:
        os.close(dfd)


def read_remote(request_dir, keys_uid, boot_id, now, ttl):
    """(opentv.service) Événement valide (régulier, lien unique, propriétaire `keys_uid` — None jamais accepté —, champs
    FERMÉS, même boot, âge monotone dans [0, ttl]) -> {"id", "op"} ; sinon None."""
    if not isinstance(keys_uid, int) or not boot_id:
        return None
    try:
        dfd = os.open(request_dir, _DIR_FLAGS)
    except OSError:
        return None
    try:
        doc = _doc_json(dfd, REMOTE, keys_uid)
    finally:
        os.close(dfd)
    if not doc or set(doc) != {"v", "op", "id", "t", "boot_id"} or doc["v"] != 1 or doc["op"] not in REMOTE_OPS or \
            not isinstance(doc["id"], str) or not REMOTE_ID_RE.fullmatch(doc["id"]) or doc["boot_id"] != boot_id or \
            not _num(doc["t"]) or not -CLOCK_SLACK_S <= now - doc["t"] <= ttl:
        return None
    return {"id": doc["id"], "op": doc["op"], "t": float(doc["t"])}


def write_ack(run_dir, rid, result, boot_id):
    """(opentv.service) Accusé de la page (0644, son dossier d'exécution). -> True si posé."""
    body = json.dumps({"v": 1, "id": rid, "result": result, "boot_id": boot_id}, sort_keys=True)
    try:
        dfd = os.open(run_dir, _DIR_FLAGS)
    except OSError:
        return False
    try:
        return _write_atomic(dfd, REMOTE_ACK, body.encode("utf-8"))
    except OSError:
        return False
    finally:
        os.close(dfd)


def read_ack(run_dir, service_uid, boot_id):
    """(aide) Accusé valide (propriétaire `service_uid`, champs fermés, même boot) -> {"id", "result"} ; sinon None.
    Dossier lu comme le témoin (O_PATH : exécution seule suffit, jamais un listing)."""
    try:
        dfd = os.open(run_dir, _MARKER_DIR_FLAGS)
    except OSError:
        return None
    try:
        doc = _doc_json(dfd, REMOTE_ACK, service_uid) if stat.S_ISDIR(os.fstat(dfd).st_mode) else None
    except OSError:
        doc = None
    finally:
        os.close(dfd)
    if not doc or set(doc) != {"v", "id", "result", "boot_id"} or doc["v"] != 1 or doc["boot_id"] != boot_id or \
            doc["result"] not in REMOTE_RESULTS or not isinstance(doc["id"], str) or \
            not REMOTE_ID_RE.fullmatch(doc["id"]):
        return None
    return {"id": doc["id"], "result": doc["result"]}


class RemoteRelay:
    """(opentv.service) Relais de l'événement de l'aide vers l'attente bornée de l'extension, puis de son accusé.
    Chaque DOCUMENT x.com attend avec son jeton aléatoire `page` ; sa naissance = sa première attente (horloge monotone
    du système, commune à l'aide). Un appui ANTÉRIEUR à un document ne lui est jamais livré (jamais rejoué d'une page à
    l'autre) : s'il n'est pas accusé, le service l'accuse « stale » (page vivante : aucune relance, rien fait). Un
    événement n'est accusé qu'UNE fois, et seulement par un document qui l'a reçu (jamais deux actions pour un appui).
    Mémoire bornée ; jamais une action ni une touche ; aucun contenu de page reçu."""

    def __init__(self, request_dir, run_dir, keys_uid, boot_id, mono=time.monotonic, sleep=time.sleep,
                 wait_s=REMOTE_WAIT_S):
        self.request_dir, self.run_dir, self.keys_uid, self.boot_id = request_dir, run_dir, keys_uid, boot_id
        self.mono, self.sleep, self.wait_s = mono, sleep, wait_s
        self.lock = threading.Lock()
        self.acked = collections.deque(maxlen=16)
        self.pages = collections.OrderedDict()       # jeton -> naissance (monotone)
        self.delivered = collections.OrderedDict()   # id -> jetons des documents qui l'ont reçu
        self.waiters = 0

    def _event(self, ttl):
        return read_remote(self.request_dir, self.keys_uid, self.boot_id, self.mono(), ttl)

    def _born(self, page):
        with self.lock:
            if page not in self.pages:
                self.pages[page] = self.mono()
                while len(self.pages) > REMOTE_PAGES_MAX:
                    self.pages.popitem(last=False)
            self.pages.move_to_end(page)
            return self.pages[page]

    def _stale(self, rid):
        with self.lock:
            if rid in self.acked:
                return
            self.acked.append(rid)
        write_ack(self.run_dir, rid, "stale", self.boot_id)

    def wait(self, since, page):
        with self.lock:
            if self.waiters >= REMOTE_WAITERS_MAX:
                return 429, {"ok": False, "error": "busy"}
            self.waiters += 1
        try:
            born = self._born(page)
            end = self.mono() + self.wait_s
            while True:
                e = self._event(DELIVER_S)
                if e and e["id"] != since:
                    with self.lock:
                        done = e["id"] in self.acked
                    if not done and e["t"] < born:   # appui d'AVANT ce document : jamais rejoué ici
                        self._stale(e["id"])
                    elif not done:
                        with self.lock:
                            self.delivered.setdefault(e["id"], set()).add(page)
                            while len(self.delivered) > 16:
                                self.delivered.popitem(last=False)
                        return 200, {"ok": True, "id": e["id"], "op": e["op"]}
                if self.mono() >= end:
                    return 200, {"ok": True, "id": None, "op": None}
                self.sleep(REMOTE_POLL_S)
        finally:
            with self.lock:
                self.waiters -= 1

    def ack(self, rid, result, page):
        e = self._event(ACK_S)
        if not e or e["id"] != rid or (e["op"] == "exit" and result != "exit"):
            return 409, {"ok": False, "error": "stale"}
        with self.lock:
            if page not in self.delivered.get(rid, ()):
                return 409, {"ok": False, "error": "not_delivered"}
            if rid in self.acked:   # déjà décidé (autre document, rejeu) : cette page n'agit pas
                return 409, {"ok": False, "error": "duplicate"}
            self.acked.append(rid)
        if not write_ack(self.run_dir, rid, result, self.boot_id):
            return 503, {"ok": False, "error": "ack"}
        return 200, {"ok": True}


_RELAY_LOCK = threading.Lock()


def _relay(app):
    with _RELAY_LOCK:
        r = getattr(app, "x_remote", None)
        if r is None:
            import pwd
            try:
                keys = pwd.getpwnam(app.cfg.player_keys_user).pw_uid
            except KeyError:
                keys = None   # compte de l'aide absent : aucun événement jamais accepté
            r = app.x_remote = RemoteRelay(REQUEST_DIR, app.cfg.run_dir, keys, app.boot_id)
        return r


def _remote_body(handler, app, fields):
    """Portes propres (après loopback, Host, UID kiosque, clé TV) -> (corps, None) ou (None, (code, réponse))."""
    if not app.cfg.x_tv:
        return None, (404, {"ok": False, "error": "not_found"})
    if (handler.headers.get("Content-Type") or "").split(";")[0].strip() != "application/json":
        return None, (415, {"ok": False, "error": "content_type"})
    ref = handler.headers.get("Referer")
    if handler.headers.get("Origin") != xcontext.EXTENSION_ORIGIN or \
            not (ref is None or ref.startswith(xcontext.EXTENSION_ORIGIN + "/")):
        return None, (403, {"ok": False, "error": "origin"})
    raw = handler.read_body(REMOTE_BODY_MAX)
    if raw is None:
        return None, (413, {"ok": False, "error": "too_large"})
    try:
        body = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError, RecursionError):
        body = None
    if not isinstance(body, dict) or set(body) != fields:
        return None, (400, {"ok": False, "error": "bad_request"})
    return body, None


def _rid(v):
    return isinstance(v, str) and bool(REMOTE_ID_RE.fullmatch(v))


def handle_remote(handler, app):
    """POST REMOTE_PATH {"since": id|null, "page": jeton} : attente bornée du prochain Retour non accusé, appuyé
    pendant la vie de CE document."""
    body, err = _remote_body(handler, app, {"since", "page"})
    if body is None:
        return err
    if (body["since"] is not None and not _rid(body["since"])) or not _rid(body["page"]):
        return 400, {"ok": False, "error": "bad_request"}
    return _relay(app).wait(body["since"], body["page"])


def handle_remote_ack(handler, app):
    """POST REMOTE_ACK_PATH {"id", "result", "page"} : décision de la page, qui n'agit QUE sur un 200 (premier accusé
    de cet appui, par un document qui l'a reçu) ; l'aide annule alors son filet."""
    body, err = _remote_body(handler, app, {"id", "result", "page"})
    if body is None:
        return err
    if not _rid(body["id"]) or not _rid(body["page"]) or body["result"] not in REMOTE_PAGE_RESULTS:
        return 400, {"ok": False, "error": "bad_request"}
    return _relay(app).ack(body["id"], body["result"], body["page"])


TV_POSTS = {REMOTE_PATH: handle_remote, REMOTE_ACK_PATH: handle_remote_ack}


class Helper:
    """Arme la surveillance evdev (vc4-hdmi, KEY_EXIT seul) uniquement pendant que le témoin « X ouvert » est valide.
    `back` (OPENTV_X_BACK) : appui court -> événement « back » pour la page, filet de relance sans accusé ; tenue ->
    « exit ». Sinon (ancien contrat) : chaque appui -> demande de relance du kiosque."""

    def __init__(self, marker_dir, request_dir, service_uid, watcher_factory=_watcher, mono=time.monotonic,
                 log=_noop, boot_id=_boot_id, min_interval_s=HELPER_MIN_INTERVAL_S, back=True, hold_s=HOLD_S,
                 ack_s=ACK_S, exit_grace_s=EXIT_GRACE_S, rid=lambda: os.urandom(8).hex()):
        self.marker_dir, self.request_dir, self.service_uid = marker_dir, request_dir, service_uid
        self.factory, self.mono, self.log, self.boot_id = watcher_factory, mono, log, boot_id
        self.min_interval_s = min_interval_s
        self.back, self.hold_s, self.ack_s, self.exit_grace_s, self.rid = back, hold_s, ack_s, exit_grace_s, rid
        self.lock = threading.Lock()
        self.watcher = None
        self.last = None
        self.nav = {"move": 0, "ok": 0}      # appuis par classe depuis l'armement : MÉMOIRE seulement, jamais journalisés
        self.nav_at = None                   # horloge du dernier armement/appui/désarmement (TTL de la vue) ; None = rien
        self.down_at = None                  # appui KEY_EXIT en cours (horloge) ; None = relâché/inconnu
        self.held = False                    # cet appui a déjà produit « exit »
        self.last_back = None
        self.pending = None                  # {"id", "op", "deadline"} : événement dont l'issue est attendue

    def nav_view(self):
        """Vue opérateur (NavServer, root) : compteurs de classe depuis l'armement, présents tant que l'aide est armée
        et NAV_TTL_S après le dernier armement/appui/désarmement ; au-delà : oubliés. Jamais une direction ni un code."""
        with self.lock:
            armed = self.watcher is not None
            age = None if self.nav_at is None else self.mono() - self.nav_at
            if not armed and (age is None or not 0 <= age < NAV_TTL_S):
                self.nav, self.nav_at = {"move": 0, "ok": 0}, None
                return {"present": False, "armed": False}
            return {"present": True, "armed": armed, "move": self.nav["move"], "ok": self.nav["ok"],
                    "age_s": round(age, 1) if age is not None and age >= 0 else 0.0}

    def active(self):
        return read_marker(self.marker_dir, self.service_uid, boot_id=self.boot_id())

    def tick(self):
        on = self.active()
        w = None
        with self.lock:
            if on and self.watcher is None:
                self.nav, self.nav_at = {"move": 0, "ok": 0}, self.mono()
                dec = ReturnDecoder if self.back else NavClassDecoder
                self.watcher = self.factory(self._on_key, decoder_factory=dec).start()
                self.log("x_escape_armed")
            elif not on and self.watcher is not None:
                w, self.watcher, self.nav_at = self.watcher, None, self.mono()
            if not on:   # /tv : plus rien n'est attendu
                self.pending, self.down_at = None, None
        if w is not None:   # /tv rechargée : périphériques refermés par le thread de surveillance
            w.stop()
            self.log("x_escape_disarmed")
        if on:
            self._check_pending()

    def _check_pending(self):
        """Accusé de la page ou échéance : « back » accusé -> fini (accusé « exit » : attendre /tv) ; échéance sans
        accusé, ou X toujours ouvert après « exit » : relance bornée (filet inchangé)."""
        with self.lock:
            p = self.pending
        if p is None:
            return
        ack = read_ack(self.marker_dir, self.service_uid, self.boot_id()) if p["op"] == "back" else None
        now = self.mono()
        with self.lock:
            if self.pending is not p:
                return
            if ack is not None and ack["id"] == p["id"]:
                self.pending = None if ack["result"] != "exit" else \
                    {"id": p["id"], "op": "exit", "deadline": now + self.exit_grace_s}
                return
            if now < p["deadline"]:
                return
            self.pending = None
        self.log("x_escape_fallback", reason="unacked" if p["op"] == "back" else "still_x")
        self._request_restart()

    def _send(self, op, now):
        """Pose l'événement `op` ; échec d'écriture : relance tout de suite (jamais un Retour sans effet)."""
        rid = self.rid()
        if not write_remote(self.request_dir, op, rid, now, self.boot_id()):
            self.log("x_escape_remote_failed")
            self._request_restart()
            return
        with self.lock:
            p = self.pending
            if p is not None and p["op"] == "exit" and op == "back":   # sortie déjà demandée : son filet reste
                return
            keep = p is not None and op == "back"   # rafale : jamais d'échéance repoussée
            limit = self.ack_s if op == "back" else self.exit_grace_s
            self.pending = {"id": rid, "op": op, "deadline": min(p["deadline"], now + limit) if keep else now + limit}
        self.log("x_escape_" + op)

    def _on_key(self, why):
        if why in ("move", "ok"):   # canari : compteur de classe seulement, jamais une action ni une demande
            with self.lock:
                if self.watcher is not None:
                    self.nav[why], self.nav_at = min(self.nav[why] + 1, NAV_COUNT_MAX), self.mono()
            return
        if why not in ("exit", "exit_repeat", "exit_up"):
            return
        if not self.active():   # /tv rechargée entre-temps : jamais de demande
            return
        if not self.back:
            if why == "exit":
                self._request_restart()
            return
        now = self.mono()
        with self.lock:
            if why == "exit":
                self.down_at, self.held = now, False
                bounce = self.last_back is not None and 0 <= now - self.last_back < BACK_MIN_INTERVAL_S
                if not bounce:
                    self.last_back = now
                op = None if bounce else "back"
            else:   # preuve que le MÊME appui dure (répétition ou relâché), jamais une minuterie
                long = self.down_at is not None and not self.held and now - self.down_at >= self.hold_s
                if long:
                    self.held = True
                if why == "exit_up":
                    self.down_at = None
                op = "exit" if long else None
        if op:
            self._send(op, now)

    def _request_restart(self):
        with self.lock:
            now = self.mono()
            if self.last is not None and now - self.last < self.min_interval_s:
                self.log("x_escape_rate_limited")
                return
            self.last = now
        r = write_request(self.request_dir)
        if r == "written":
            self.log("x_escape_requested")
        elif r == "pending":
            self.log("x_escape_pending")
        else:
            self.log("x_escape_request_failed")

    def close(self):
        with self.lock:
            w, self.watcher = self.watcher, None
        if w is not None:
            w.stop()

    def run(self, stop, poll_s=POLL_S):
        try:
            while not stop.is_set():
                try:
                    self.tick()
                except Exception as e:   # jamais une sortie silencieuse : l'unité redémarre (Restart=always)
                    self.log("x_escape_tick_error", reason=type(e).__name__)
                stop.wait(poll_s)
        finally:
            self.close()


def _peer_uid(conn):
    """UID du pair d'un socket Unix (SO_PEERCRED, Linux) ; None si indisponible (hors Linux) : refus."""
    so = getattr(socket, "SO_PEERCRED", None)
    if so is None:
        return None
    try:
        _, uid, _ = struct.unpack("3i", conn.getsockopt(socket.SOL_SOCKET, so, struct.calcsize("3i")))
    except (OSError, struct.error):
        return None
    return uid


class NavServer:
    """Lecture opérateur des compteurs canari de l'aide, sans disque ni journal : socket Unix `sock_dir/NAV_SOCK`
    (0600 ; /run est un tmpfs), pair vérifié par SO_PEERCRED (UID dans `allowed`, root ; inconnu = refus). Une ligne
    JSON (`view()`, champs fermés) par connexion, rien n'est lu du client, délai NAV_SOCK_TIMEOUT_S ; jamais une action.
    Une panne ici n'empêche jamais KEY_EXIT (l'aide continue sans lecture opérateur).

    Cycle de vie : start() lie, restreint (0600), écoute puis lance UN thread ; tout échec partiel (chmod, listen,
    thread refusé par TasksMax de l'unité) ferme le socket, retire le fichier lié par CE serveur et lève OSError.
    stop() est ordonné et idempotent : signal -> réveil de accept -> join borné -> fermeture -> retrait du fichier
    SEULEMENT s'il est encore celui lié par ce serveur (même dev/inode : jamais celui d'un successeur)."""

    def __init__(self, sock_dir, view, allowed=NAV_SOCK_UIDS, peer_uid=_peer_uid):
        self.path, self.view, self.allowed, self.peer_uid = os.path.join(sock_dir, NAV_SOCK), view, allowed, peer_uid
        self.sock, self.thread, self.stopping = None, None, threading.Event()
        self._ident = None   # (st_dev, st_ino) du socket lié par CE serveur

    def start(self):
        if self.sock is not None or self.stopping.is_set():
            raise OSError("NavServer : démarrage unique")
        try:
            if stat.S_ISSOCK(os.lstat(self.path).st_mode):   # socket d'un démarrage précédent : remplacé
                os.unlink(self.path)
        except FileNotFoundError:
            pass
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            s.bind(self.path)   # fichier régulier ou autre déjà là : EADDRINUSE, jamais retiré
            st = os.lstat(self.path)
            self._ident = (st.st_dev, st.st_ino)
            os.chmod(self.path, 0o600)
            s.listen(2)
            s.settimeout(POLL_S)
            t = threading.Thread(target=self._serve, args=(s,), daemon=True, name="x-escape-nav")
            t.start()   # TasksMax de l'unité atteint : RuntimeError
        except (OSError, RuntimeError) as e:
            s.close()
            self._unlink_own()
            if isinstance(e, OSError):
                raise
            raise OSError("NavServer : thread refusé (%s)" % type(e).__name__) from e
        self.sock, self.thread = s, t
        return self

    def _serve(self, s):
        while not self.stopping.is_set():
            try:
                conn, _ = s.accept()
            except socket.timeout:
                continue
            except OSError:
                if self.stopping.is_set():
                    return
                self.stopping.wait(POLL_S)
                continue
            try:
                conn.settimeout(NAV_SOCK_TIMEOUT_S)
                uid = self.peer_uid(conn)
                out = self.view() if uid is not None and uid in self.allowed else {"ok": False, "error": "operator_only"}
                conn.sendall(json.dumps(out, sort_keys=True).encode("utf-8") + b"\n")
            except Exception:   # client parti, vue en échec : connexion fermée, jamais une sortie du thread
                pass
            finally:
                conn.close()

    def _unlink_own(self):
        ident, self._ident = self._ident, None
        if ident is None:
            return
        try:
            st = os.lstat(self.path)
            if stat.S_ISSOCK(st.st_mode) and (st.st_dev, st.st_ino) == ident:
                os.unlink(self.path)
        except OSError:
            pass

    def _wake(self, s):
        """Réveille accept : Linux, tout de suite (EINVAL) ; ailleurs, au plus POLL_S (délai de accept)."""
        try:
            s.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

    def stop(self):
        self.stopping.set()
        s, t = self.sock, self.thread
        self.sock = self.thread = None
        if s is not None:
            self._wake(s)
        if t is not None and t is not threading.current_thread():
            t.join(NAV_STOP_JOIN_S)
        if s is not None:
            s.close()   # APRÈS le join : jamais un descripteur fermé sous un accept en cours
        self._unlink_own()


def _nav_ok(doc):
    def n(v):
        return isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= NAV_COUNT_MAX
    if doc == {"present": False, "armed": False}:
        return True
    return isinstance(doc, dict) and set(doc) == {"present", "armed", "move", "ok", "age_s"} and \
        doc["present"] is True and isinstance(doc["armed"], bool) and n(doc["move"]) and n(doc["ok"]) and \
        isinstance(doc["age_s"], (int, float)) and not isinstance(doc["age_s"], bool) and 0 <= doc["age_s"] < 1e9


def read_nav(sock_dir, keys_uid, timeout=NAV_SOCK_TIMEOUT_S, peer_uid=None):
    """(root, `opentv-pi x-probe`) vue de NavServer, revalidée sur une liste fermée -> dict ; sinon
    {"present": False, "error": ...}. Le socket doit être un socket appartenant au compte de l'aide (jamais un lien) ;
    après connexion, AVANT toute lecture, le processus SERVEUR doit être le compte de l'aide (SO_PEERCRED du côté
    client = UID de celui qui écoute ; indisponible ou autre compte : refus `peer`, rien lu). Rien n'est envoyé,
    ≤ NAV_VIEW_MAX octets lus."""
    path = os.path.join(sock_dir, NAV_SOCK)
    try:
        st = os.lstat(path)
        if not stat.S_ISSOCK(st.st_mode) or st.st_uid != keys_uid:
            return {"present": False, "error": "unsafe"}
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as c:
            c.settimeout(timeout)
            c.connect(path)
            server = (peer_uid or _peer_uid)(c)   # résolu à l'appel (jamais figé à l'import)
            if server is None or server != keys_uid:   # fail closed : hors Linux, jamais une vue non vérifiée
                return {"present": False, "error": "peer"}
            data = b""
            while len(data) <= NAV_VIEW_MAX:
                chunk = c.recv(NAV_VIEW_MAX + 1)
                if not chunk:
                    break
                data += chunk
        doc = json.loads(data.decode("utf-8")) if len(data) <= NAV_VIEW_MAX else None
    except (OSError, ValueError, UnicodeDecodeError, RecursionError):
        return {"present": False, "error": "unavailable"}
    if isinstance(doc, dict) and doc.get("error") == "operator_only" and set(doc) == {"ok", "error"}:
        return {"present": False, "error": "operator_only"}
    return doc if _nav_ok(doc) else {"present": False, "error": "invalid"}


# --------------------------------------------------------------------------------------------- action (root)
def take_request(request_dir, keys_uid):
    """-> None (aucune demande), True (valide), False (invalide). Toute demande trouvée est retirée."""
    try:
        dfd = os.open(request_dir, _DIR_FLAGS)
    except OSError:
        return None
    try:
        try:
            os.stat(REQUEST, dir_fd=dfd, follow_symlinks=False)
        except FileNotFoundError:
            return None
        except OSError:
            return False
        data = _read_small(dfd, REQUEST, keys_uid)
        try:
            os.unlink(REQUEST, dir_fd=dfd)   # nom seul, jamais suivi
        except OSError:
            pass
        return data == REQUEST_BODY.encode("utf-8")
    finally:
        os.close(dfd)


def default_restart():
    try:
        p = subprocess.run(list(RESTART_ARGV), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=RESTART_TIMEOUT_S)
        return p.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _rate_ok(stamp_dir, now, min_interval_s):
    """Horloge monotone du système (commune aux processus d'un même démarrage). Dossier illisible : refus."""
    try:
        dfd = os.open(stamp_dir, _DIR_FLAGS)
    except OSError:
        return False
    try:
        data = _read_small(dfd, STAMP, os.getuid())
        try:
            last = float(data.decode("ascii")) if data else None
        except (ValueError, UnicodeDecodeError):
            last = None
        if last is not None and 0 <= now - last < min_interval_s:
            return False
        _write_atomic(dfd, STAMP, ("%.3f" % now).encode("ascii"))
        return True
    except OSError:
        return False
    finally:
        os.close(dfd)


def run_action(request_dir, marker_dir, stamp_dir, keys_uid, service_uid, restart=default_restart,
               mono=time.monotonic, log=_noop, boot_id=_boot_id, min_interval_s=ACTION_MIN_INTERVAL_S):
    req = take_request(request_dir, keys_uid)
    if req is None:
        return {"ok": True, "action": "none"}
    if not req:
        log("x_escape_refused", reason="request")
        return {"ok": False, "action": "refused", "reason": "request"}
    if not read_marker(marker_dir, service_uid, boot_id=boot_id()):
        log("x_escape_skipped", reason="not_x")
        return {"ok": True, "action": "skipped", "reason": "not_x"}
    if not _rate_ok(stamp_dir, mono(), min_interval_s):
        log("x_escape_skipped", reason="rate_limited")
        return {"ok": True, "action": "skipped", "reason": "rate_limited"}
    ok = bool(restart())
    log("x_escape_kiosk_restart", reason="ok" if ok else "failed")
    return {"ok": ok, "action": "restart"}
