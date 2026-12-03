"""« Regarder » : porte de mise en production (fail-closed), distincte de l'approbation de la source.

`/etc/opentv/source.env` dit QUELLE source est autorisée ; il ne suffit jamais à montrer « Regarder ». La lecture
n'est disponible que si un témoin de promotion terrain existe aussi :

  /etc/opentv/playback-promoted   root:root 0644, jamais livré, jamais listé dans le manifeste, jamais écrit par
                                  install.sh ; écrit seulement par `sudo opentv-pi playback promote --field-validated`
                                  APRÈS la validation HDMI réelle (Regarder → lecture visible → Retour même carte),
                                  retiré par `opentv-pi playback demote` (qui ferme aussi toute séance en cours) et par
                                  uninstall.sh.

Le témoin est lié à la version ET à l'empreinte de la LIVRAISON ENTIÈRE (`code_digest`) : SHA-256 du manifeste installé
/opt/opentv/MANIFEST.sha256 (root:root, non inscriptible par un autre compte), après vérification que CHAQUE fichier
qu'il liste a toujours l'empreinte annoncée et que tous les fichiers dont dépend la lecture y figurent (modules de
lecture et du service, page /tv — tv.js/tv.html/tv.css/keys.js/canvas.js —, modules OpenTV Canvas, unités systemd,
politique Chromium du lecteur, lanceurs, résolveur NanoPi). Toute livraison (tv.js, unité, politique, module…) ou toute modification locale d'un
fichier livré referme donc la porte jusqu'à une nouvelle promotion terrain.

Propriété : root SEULEMENT (TRUSTED_UIDS), partout — service, contrôleur du lecteur et CLI. Fichier absent, lien,
FIFO, lien dur, propriétaire ou mode inattendu, JSON invalide/trop profond, version ou empreinte différente,
manifeste absent/peu sûr/incomplet ou fichier livré modifié : non promu.

Sortie HDMI (OPENTV_KIOSK_HDMI_AUDIO=1) : une promotion est aussi liée à l'opt-in (`hdmi_audio`, absent = false pour
un témoin d'avant) ; un témoin d'une autre configuration ⇒ « hdmi_mismatch » (fermé).

Essai terrain HDMI borné (0.7.30), formellement DISTINCT de la promotion :

  /etc/opentv/playback-field-trial  root:root 0644, jamais livré/manifesté/écrit par install.sh ; écrit seulement par
                                    `sudo opentv-pi playback trial --hours N` (N ≤ 24) ; `field_validated:false`.

Il n'ouvre « Regarder » (état de porte « trial », jamais « promoted ») que si TOUT est vrai : même version, même
empreinte de livraison entière vérifiée, opt-in HDMI actif, émis dans le passé (horloge en avance ⇒ « future »),
non échu (« expired », durée ≤ 24 h), champs exacts et bien typés, ET témoin de promotion terrain ANTÉRIEUR toujours
présent, sûr et identique octet pour octet (`base` = son SHA-256) — sans vraie promotion antérieure, aucun essai.
Le témoin de base n'est jamais modifié par l'essai : réinstaller la livraison qu'il promeut le rouvre (rollback).
`promote --field-validated` avec l'opt-in HDMI exige un essai actif ; `demote` retire les deux témoins.
"""
import hashlib
import json
import os
import re
import stat
import threading
import time

from . import VERSION

MARKER = "/etc/opentv/playback-promoted"
MANIFEST = "/opt/opentv/MANIFEST.sha256"
CAP = 4096
MANIFEST_CAP = 1 << 20
TRUSTED_UIDS = (0,)   # propriétaire admis du témoin et du manifeste : root seulement (les tests remplacent ce tuple)
# fichiers livrés dont dépend la promesse « lecteur seul, jamais la page du site, retour même carte » : tous doivent
# figurer dans le manifeste (suffixe de chemin), sinon la livraison est jugée incomplète
REQUIRED = ("opentv_pi/assist.py", "opentv_pi/cdp.py", "opentv_pi/evkeys.py", "opentv_pi/playback.py",
            "opentv_pi/playerclient.py", "opentv_pi/playerd.py", "opentv_pi/playerkeys.py", "opentv_pi/promotion.py",
            "opentv_pi/source.py", "opentv_pi/app.py", "opentv_pi/web.py", "opentv_pi/cli.py", "opentv_pi/config.py",
            "opentv_pi/__init__.py", "ui/tv.js", "ui/tv.html", "ui/tv.css", "ui/keys.js",
            "opentv-player.service", "opentv-player-keys.service", "opentv-kiosk.service", "opentv.service",
            "chromium-player-policy/opentv-player.json", "bin/opentv-player", "bin/opentv-player-keys",
            "opentv_bridge.py",
            # OpenTV Canvas : canvas.js est chargé par tv.html et fige/coupe l'ambiance pendant le chargement, la lecture
            # et le retour ; ses modules (routes TV, occupation, aperçu d'agent, magasin) partagent les portes de
            # l'interface avec « Regarder » — une livraison Canvas incomplète n'est jamais promue.
            "ui/canvas.js", "opentv_pi/canvas.py", "opentv_pi/canvas_schema.py", "opentv_pi/canvas_storage.py",
            "opentv_pi/canvas_activity.py", "opentv_pi/canvas_roles.py", "opentv_pi/canvas_tv.py",
            "opentv_pi/canvas_tools.py",
            # attente bornée de la sortie HDMI par le contrôleur avant le lancement du lecteur (0.7.30)
            "opentv_pi/hdmi_handoff.py")
PLAYBACK_MODULES = tuple(r.split("/", 1)[1] for r in REQUIRED if r.startswith("opentv_pi/"))
STATUSES = ("promoted", "missing", "unsafe", "invalid", "stale", "hdmi_mismatch")
TRIAL_NAME = "playback-field-trial"    # à côté du témoin de promotion (même dossier root)
TRIAL_KIND = "hdmi-field-trial"
TRIAL_MAX_S = 24 * 3600
TRIAL_KEYS = frozenset(("kind", "trial", "promoted", "field_validated", "hdmi_audio", "version", "code", "base",
                        "at", "expires"))
TRIAL_STATUSES = ("active", "missing", "unsafe", "invalid", "stale", "expired", "future", "hdmi_off", "base_changed")
OPEN = ("promoted", "trial")           # seuls états de porte qui ouvrent « Regarder »
HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
LINE_RE = re.compile(r"^([0-9a-f]{64})  (/[^\0\n]{1,1024})$")

_cache_lock = threading.Lock()
_cache = {}   # chemin -> (signature stat, sha256) : un fichier inchangé n'est pas relu à chaque sondage


def _trusted(uid_ok):
    return tuple(TRUSTED_UIDS if uid_ok is None else uid_ok)


def _open_checked(path, uid_ok, cap):
    """Lecture sans suivre de lien : régulier, nlink 1, propriétaire admis, non inscriptible groupe/autres, borné."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    except FileNotFoundError:
        return None, "missing"
    except OSError:
        return None, "unsafe"
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_uid not in uid_ok or st.st_mode & 0o022 \
                or st.st_size > cap:
            return None, "unsafe"
        data = os.read(fd, cap + 1)
    finally:
        os.close(fd)
    if len(data) > cap:
        return None, "unsafe"
    return data, None


def _sha_file(path):
    try:
        st = os.stat(path)
    except OSError:
        return None
    if not stat.S_ISREG(st.st_mode):
        return None
    sig = (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)
    with _cache_lock:
        hit = _cache.get(path)
    if hit and hit[0] == sig:
        return hit[1]
    h = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 16), b""):
                h.update(chunk)
    except OSError:
        return None
    d = h.hexdigest()
    with _cache_lock:
        if len(_cache) > 512:
            _cache.clear()
        _cache[path] = (sig, d)
    return d


def code_digest(manifest=MANIFEST, uid_ok=None, root="/", verify_files=True):
    """Empreinte de la livraison installée : SHA-256 du manifeste, seulement si le manifeste est sûr, liste tous les
    fichiers REQUIRED et si chaque fichier listé a toujours l'empreinte annoncée. Sinon None (=> « stale »)."""
    data, err = _open_checked(manifest, _trusted(uid_ok), MANIFEST_CAP)
    if err or not data:
        return None
    try:
        lines = data.decode("utf-8").splitlines()
    except UnicodeDecodeError:
        return None
    entries = []
    for line in lines:
        if not line.strip():
            continue
        m = LINE_RE.fullmatch(line.rstrip("\r"))
        if not m:
            return None
        entries.append((m.group(1), m.group(2)))
    if not entries:
        return None
    for req in REQUIRED:
        if not any(p.endswith("/" + req) for _, p in entries):
            return None
    if verify_files:
        for want, p in entries:
            if _sha_file(os.path.join(root, p.lstrip("/"))) != want:
                return None
    return hashlib.sha256(b"opentv-delivery\0" + data).hexdigest()


def check(path=MARKER, uid_ok=None, manifest=MANIFEST, version=VERSION, root="/", verify_files=True, hdmi_audio=False):
    """-> statut ∈ STATUSES ; seul « promoted » ouvre la lecture. `hdmi_audio` = opt-in HDMI courant."""
    data, err = _open_checked(path, _trusted(uid_ok), CAP)
    if err or data is None:
        return err or "missing"
    try:
        doc = json.loads(data.decode("utf-8"))
    except (ValueError, UnicodeDecodeError, RecursionError):
        return "invalid"
    if not isinstance(doc, dict) or doc.get("promoted") is not True or doc.get("field_validated") is not True or \
            not isinstance(doc.get("hdmi_audio", False), bool):
        return "invalid"
    want = code_digest(manifest, uid_ok, root, verify_files=verify_files)
    if want is None or doc.get("version") != version or doc.get("code") != want:
        return "stale"
    if doc.get("hdmi_audio", False) is not bool(hdmi_audio):   # témoin d'avant (sans champ) = validé sans HDMI
        return "hdmi_mismatch"
    return "promoted"


def promoted(path=MARKER, uid_ok=None, manifest=MANIFEST, verify_files=True):
    return check(path, uid_ok, manifest, verify_files=verify_files) == "promoted"


def document(manifest=MANIFEST, now=None, version=VERSION, uid_ok=None, root="/", hdmi_audio=False):
    code = code_digest(manifest, uid_ok, root)
    if code is None:
        raise ValueError("delivery_unverified")
    return {"promoted": True, "field_validated": True, "version": version, "code": code,
            "hdmi_audio": bool(hdmi_audio), "at": int(time.time() if now is None else now)}


def write(path=MARKER, manifest=MANIFEST, uid=None, gid=None, uid_ok=None, hdmi_audio=False):
    """Écriture atomique (temporaire exclusif du même dossier, fsync, rename) ; root:root 0644 en production.
    Refusée (ValueError) si la livraison installée n'est pas vérifiable."""
    from .fsutil import atomic_write_path
    data = json.dumps(document(manifest, uid_ok=uid_ok, hdmi_audio=hdmi_audio), sort_keys=True) + "\n"
    atomic_write_path(path, data, mode=0o644, uid=uid, gid=gid)
    return path


def remove(path=MARKER):
    try:
        os.unlink(path)
        return True
    except FileNotFoundError:
        return False


# ------------------------------------------------------------------ essai terrain HDMI borné (jamais une promotion)
def trial_path(marker=MARKER):
    return os.path.join(os.path.dirname(marker) or ".", TRIAL_NAME)


def _int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _base(marker, uid_ok):
    """-> (octets, None) d'un VRAI témoin de promotion terrain (sûr, JSON promu + validé, version/empreinte typées),
    même caduc ; sinon (None, raison)."""
    data, err = _open_checked(marker, _trusted(uid_ok), CAP)
    if err or not data:
        return None, err or "missing"
    try:
        doc = json.loads(data.decode("utf-8"))
    except (ValueError, UnicodeDecodeError, RecursionError):
        return None, "invalid"
    if not isinstance(doc, dict) or doc.get("promoted") is not True or doc.get("field_validated") is not True or \
            not isinstance(doc.get("version"), str) or not isinstance(doc.get("code"), str) or \
            not HEX64_RE.match(doc["code"]) or not isinstance(doc.get("hdmi_audio", False), bool):
        return None, "invalid"
    return data, None


def trial_check(path, marker=MARKER, uid_ok=None, manifest=MANIFEST, version=VERSION, root="/", verify_files=True,
                hdmi_audio=False, now=None):
    """-> statut ∈ TRIAL_STATUSES ; seul « active » ouvre la lecture (état de porte « trial »)."""
    data, err = _open_checked(path, _trusted(uid_ok), CAP)
    if err or data is None:
        return err or "missing"
    try:
        doc = json.loads(data.decode("utf-8"))
    except (ValueError, UnicodeDecodeError, RecursionError):
        return "invalid"
    if not isinstance(doc, dict) or set(doc) != TRIAL_KEYS or doc["kind"] != TRIAL_KIND or doc["trial"] is not True \
            or doc["promoted"] is not False or doc["field_validated"] is not False or doc["hdmi_audio"] is not True \
            or not isinstance(doc["version"], str) or not all(isinstance(doc[k], str) and HEX64_RE.match(doc[k])
                                                               for k in ("code", "base")) \
            or not (_int(doc["at"]) and _int(doc["expires"])) or not 0 < doc["expires"] - doc["at"] <= TRIAL_MAX_S:
        return "invalid"
    t = time.time() if now is None else now
    if doc["at"] > t:            # émis « dans le futur » : horloge non fiable, jamais ouvert
        return "future"
    if t >= doc["expires"]:
        return "expired"
    if not hdmi_audio:
        return "hdmi_off"
    base, _ = _base(marker, uid_ok)
    if base is None or hashlib.sha256(base).hexdigest() != doc["base"]:
        return "base_changed"
    want = code_digest(manifest, uid_ok, root, verify_files=verify_files)
    if want is None or doc["version"] != version or doc["code"] != want:
        return "stale"
    return "active"


def trial_expires(path, uid_ok=None):
    """Échéance (epoch) d'un témoin d'essai sûr et bien typé, pour l'affichage seulement ; sinon None."""
    data, err = _open_checked(path, _trusted(uid_ok), CAP)
    try:
        doc = json.loads(data.decode("utf-8")) if not err and data else None
    except (ValueError, UnicodeDecodeError, RecursionError):
        return None
    return doc["expires"] if isinstance(doc, dict) and _int(doc.get("expires")) else None


def trial_document(marker=MARKER, manifest=MANIFEST, hours=None, hdmi_audio=False, now=None, version=VERSION,
                   uid_ok=None, root="/"):
    """Autorisation d'essai ; ValueError(code) : hdmi_opt_in_required, bad_hours, no_field_base, already_promoted,
    delivery_unverified."""
    if hdmi_audio is not True:
        raise ValueError("hdmi_opt_in_required")
    if not _int(hours) or not 1 <= hours <= TRIAL_MAX_S // 3600:
        raise ValueError("bad_hours")
    base, _ = _base(marker, uid_ok)
    if base is None:
        raise ValueError("no_field_base")
    if check(marker, uid_ok, manifest, version, root, hdmi_audio=hdmi_audio) == "promoted":
        raise ValueError("already_promoted")
    code = code_digest(manifest, uid_ok, root)
    if code is None:
        raise ValueError("delivery_unverified")
    at = int(time.time() if now is None else now)
    return {"kind": TRIAL_KIND, "trial": True, "promoted": False, "field_validated": False, "hdmi_audio": True,
            "version": version, "code": code, "base": hashlib.sha256(base).hexdigest(), "at": at,
            "expires": at + hours * 3600}


def trial_write(path, marker=MARKER, manifest=MANIFEST, hours=None, hdmi_audio=False, uid=None, gid=None,
                uid_ok=None, now=None, root="/"):
    """Écriture atomique root:root 0644 ; refus (ValueError « trial_exists ») si un témoin d'essai existe déjà :
    jamais de prolongation silencieuse (trial-end d'abord)."""
    from .fsutil import atomic_write_path
    if os.path.lexists(path):
        raise ValueError("trial_exists")
    doc = trial_document(marker, manifest, hours, hdmi_audio, now, uid_ok=uid_ok, root=root)
    atomic_write_path(path, json.dumps(doc, sort_keys=True) + "\n", mode=0o644, uid=uid, gid=gid)
    return doc


def state(marker=MARKER, manifest=MANIFEST, hdmi_audio=False, verify_files=True, trial=None, now=None, uid_ok=None,
          root="/", version=VERSION):
    """État commun au service, au contrôleur du lecteur et à la CLI : {gate, promotion, trial}.
    gate = « promoted » | « trial » (essai actif, field_validated false) | statut de promotion fermé."""
    p = check(marker, uid_ok, manifest, version, root, verify_files, hdmi_audio)
    t = trial_check(trial or trial_path(marker), marker, uid_ok, manifest, version, root, verify_files, hdmi_audio, now)
    gate = "promoted" if p == "promoted" else ("trial" if t == "active" else p)
    return {"gate": gate, "promotion": p, "trial": t}


def gate_for(cfg, verify_files=True):
    """Porte lue depuis la configuration (même calcul pour opentv.service, opentv-player.service et la CLI)."""
    return state(cfg.playback_marker, cfg.install_manifest, cfg.kiosk_hdmi_audio, verify_files,
                 trial=cfg.playback_trial)
