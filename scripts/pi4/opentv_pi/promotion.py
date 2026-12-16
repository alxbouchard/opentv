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
`promote --field-validated` avec l'opt-in HDMI exige un essai actif ; `demote` retire les témoins.

Opt-in du propriétaire (0.7.35), SANS horloge, formellement DISTINCT de la promotion ET de l'essai :

  /etc/opentv/playback-owner-optin  root:root 0644, jamais livré/manifesté/écrit par install.sh (absent = OFF, état
                                    d'une installation neuve) ; écrit seulement par `sudo opentv-pi playback
                                    owner-enable --accept-unvalidated` (ou `owner-carry`, voir plus bas) ; retiré par
                                    `owner-disable`, `demote` et uninstall.sh ; `field_validated:false`.

Choix délibéré du propriétaire de garder « Regarder » sur une livraison dont le parcours n'est PAS validé sur le
terrain (p. ex. Retour à la même carte non prouvé) : il n'atteste rien, n'expire jamais, ne devient jamais une
promotion ni un essai et ne lève aucun autre contrôle (source approuvée, contrôleur armable, télécommande physique,
remise à zéro). Il n'ouvre la porte (état « owner ») que si TOUT est vrai : même version, même empreinte de livraison
entière vérifiée, même opt-in HDMI (« hdmi_mismatch » sinon), champs exacts, ET vraie promotion terrain antérieure
toujours présente, sûre et identique octet pour octet (`base`). Il retient aussi l'empreinte, dans le manifeste, de
chaque fichier du lecteur (`player`, REQUIRED sauf __init__.py) : après une mise à jour (« stale »), `owner-carry`
le reporte sur la nouvelle livraison vérifiée SEULEMENT si aucun fichier du lecteur n'a changé ; sinon refus
`player_changed` avec la liste, et seule une nouvelle décision explicite (`owner-enable`) le rouvre.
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
            "ui/dashboard.js", "ui/dashboard.css", "opentv_pi/dashboard.py",
            "ui/cinema.js", "ui/cinema.css", "opentv_pi/cinema.py", "opentv_pi/cinema_meta.py",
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
OWNER_NAME = "playback-owner-optin"    # à côté du témoin de promotion (même dossier root)
OWNER_KIND = "owner-watch-opt-in"
OWNER_CAP = 16384                      # un condensé par fichier du lecteur
# fichiers dont le changement interdit le report automatique (owner-carry) : la version seule ne compte pas
PLAYER_FILES = tuple(r for r in REQUIRED if r != "opentv_pi/__init__.py")
OWNER_KEYS = frozenset(("kind", "owner_opt_in", "trial", "promoted", "field_validated", "hdmi_audio", "version",
                        "code", "base", "player", "at", "carried_from"))
OWNER_STATUSES = ("active", "missing", "unsafe", "invalid", "stale", "hdmi_mismatch", "base_changed")
OPEN = ("promoted", "trial", "owner")  # seuls états de porte qui ouvrent « Regarder »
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
    return _delivery(manifest, uid_ok, root, verify_files)[0]


def _delivery(manifest, uid_ok, root, verify_files):
    """-> (code_digest, entrées [(sha, chemin)]) de la livraison vérifiée ; (None, None) sinon."""
    data, err = _open_checked(manifest, _trusted(uid_ok), MANIFEST_CAP)
    if err or not data:
        return None, None
    try:
        lines = data.decode("utf-8").splitlines()
    except UnicodeDecodeError:
        return None, None
    entries = []
    for line in lines:
        if not line.strip():
            continue
        m = LINE_RE.fullmatch(line.rstrip("\r"))
        if not m:
            return None, None
        entries.append((m.group(1), m.group(2)))
    if not entries:
        return None, None
    for req in REQUIRED:
        if not any(p.endswith("/" + req) for _, p in entries):
            return None, None
    if verify_files:
        for want, p in entries:
            if _sha_file(os.path.join(root, p.lstrip("/"))) != want:
                return None, None
    return hashlib.sha256(b"opentv-delivery\0" + data).hexdigest(), entries


def player_digests(entries):
    """{fichier du lecteur: SHA-256 de ses lignes (empreinte + chemin) dans le manifeste vérifié}."""
    out = {}
    for req in PLAYER_FILES:
        lines = sorted("%s  %s" % (h, p) for h, p in entries if p.endswith("/" + req))
        out[req] = hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()
    return out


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


# ------------------------------------------------------------------ opt-in du propriétaire (jamais une validation)
def owner_path(marker=MARKER):
    return os.path.join(os.path.dirname(marker) or ".", OWNER_NAME)


class OwnerRefused(ValueError):
    """Refus d'écriture/report de l'opt-in ; `changed` = fichiers du lecteur modifiés (player_changed)."""
    def __init__(self, code, changed=()):
        super().__init__(code)
        self.changed = list(changed)


def _hex(v):
    return isinstance(v, str) and bool(HEX64_RE.match(v))


def _owner_doc(path, uid_ok):
    """-> (doc bien formé, None) ou (None, « missing »|« unsafe »|« invalid »)."""
    data, err = _open_checked(path, _trusted(uid_ok), OWNER_CAP)
    if err or data is None:
        return None, err or "missing"
    try:
        doc = json.loads(data.decode("utf-8"))
    except (ValueError, UnicodeDecodeError, RecursionError):
        return None, "invalid"
    if not isinstance(doc, dict) or set(doc) != OWNER_KEYS or doc["kind"] != OWNER_KIND \
            or doc["owner_opt_in"] is not True or doc["trial"] is not False or doc["promoted"] is not False \
            or doc["field_validated"] is not False or not isinstance(doc["hdmi_audio"], bool) \
            or not isinstance(doc["version"], str) or not 0 < len(doc["version"]) <= 32 \
            or not (_hex(doc["code"]) and _hex(doc["base"])) or not _int(doc["at"]) \
            or not (doc["carried_from"] is None or isinstance(doc["carried_from"], str)
                    and 0 < len(doc["carried_from"]) <= 32) \
            or not isinstance(doc["player"], dict) or set(doc["player"]) != set(PLAYER_FILES) \
            or not all(_hex(v) for v in doc["player"].values()):
        return None, "invalid"
    return doc, None


def owner_check(path, marker=MARKER, uid_ok=None, manifest=MANIFEST, version=VERSION, root="/", verify_files=True,
                hdmi_audio=False):
    """-> statut ∈ OWNER_STATUSES ; seul « active » ouvre la lecture (état de porte « owner »). Aucune horloge lue."""
    doc, err = _owner_doc(path, uid_ok)
    if err:
        return err
    if doc["hdmi_audio"] is not bool(hdmi_audio):
        return "hdmi_mismatch"
    base, _ = _base(marker, uid_ok)
    if base is None or hashlib.sha256(base).hexdigest() != doc["base"]:
        return "base_changed"
    code, entries = _delivery(manifest, uid_ok, root, verify_files)
    if code is None or doc["version"] != version or doc["code"] != code:
        return "stale"
    if doc["player"] != player_digests(entries):   # même manifeste, condensés incohérents : jamais écrit ainsi
        return "invalid"
    return "active"


def owner_document(marker=MARKER, manifest=MANIFEST, hdmi_audio=False, now=None, version=VERSION, uid_ok=None,
                   root="/", carried_from=None):
    """Opt-in pour la livraison installée ; OwnerRefused(code) : bad_hdmi, no_field_base, already_promoted,
    delivery_unverified."""
    if not isinstance(hdmi_audio, bool):
        raise OwnerRefused("bad_hdmi")
    base, _ = _base(marker, uid_ok)
    if base is None:
        raise OwnerRefused("no_field_base")
    if check(marker, uid_ok, manifest, version, root, hdmi_audio=hdmi_audio) == "promoted":
        raise OwnerRefused("already_promoted")
    code, entries = _delivery(manifest, uid_ok, root, True)
    if code is None:
        raise OwnerRefused("delivery_unverified")
    return {"kind": OWNER_KIND, "owner_opt_in": True, "trial": False, "promoted": False, "field_validated": False,
            "hdmi_audio": hdmi_audio, "version": version, "code": code, "base": hashlib.sha256(base).hexdigest(),
            "player": player_digests(entries), "at": int(time.time() if now is None else now),
            "carried_from": carried_from}


def _owner_store(path, doc, uid, gid):
    from .fsutil import atomic_write_path
    atomic_write_path(path, json.dumps(doc, sort_keys=True) + "\n", mode=0o644, uid=uid, gid=gid)


def owner_write(path, marker=MARKER, manifest=MANIFEST, hdmi_audio=False, uid=None, gid=None, uid_ok=None, now=None,
                root="/", version=VERSION):
    """Décision explicite du propriétaire (écriture atomique root:root 0644) -> (doc, écrit?). Un opt-in déjà actif
    pour cette livraison est laissé tel quel (aucune réécriture)."""
    if owner_check(path, marker, uid_ok, manifest, version, root, True, hdmi_audio) == "active":
        return _owner_doc(path, uid_ok)[0], False
    doc = owner_document(marker, manifest, hdmi_audio, now, version, uid_ok, root)
    _owner_store(path, doc, uid, gid)
    return doc, True


def owner_carry(path, marker=MARKER, manifest=MANIFEST, hdmi_audio=False, uid=None, gid=None, uid_ok=None, now=None,
                root="/", version=VERSION):
    """Report ciblé (opérateur, après une mise à jour vérifiée) d'un opt-in existant -> (doc, écrit?). Refus
    OwnerRefused : no_owner_opt_in, owner_unsafe, owner_invalid, hdmi_mismatch, base_changed, already_promoted,
    delivery_unverified, player_changed (avec la liste). Jamais de création : seul owner-enable décide."""
    old, err = _owner_doc(path, uid_ok)
    if err:
        raise OwnerRefused({"missing": "no_owner_opt_in"}.get(err, "owner_" + err))
    if owner_check(path, marker, uid_ok, manifest, version, root, True, hdmi_audio) == "active":
        return old, False
    if old["hdmi_audio"] is not hdmi_audio:
        raise OwnerRefused("hdmi_mismatch")
    base, _ = _base(marker, uid_ok)
    if base is None or hashlib.sha256(base).hexdigest() != old["base"]:
        raise OwnerRefused("base_changed")
    doc = owner_document(marker, manifest, hdmi_audio, now, version, uid_ok, root, carried_from=old["version"])
    changed = sorted(k for k in PLAYER_FILES if old["player"][k] != doc["player"][k])
    if changed:
        raise OwnerRefused("player_changed", changed)
    _owner_store(path, doc, uid, gid)
    return doc, True


def state(marker=MARKER, manifest=MANIFEST, hdmi_audio=False, verify_files=True, trial=None, now=None, uid_ok=None,
          root="/", version=VERSION, owner=None):
    """État commun au service, au contrôleur du lecteur et à la CLI : {gate, promotion, trial, owner}.
    gate = « promoted » | « trial » (essai actif) | « owner » (opt-in du propriétaire actif) | statut de promotion
    fermé. Ni l'essai ni l'opt-in ne sont jamais une validation terrain (field_validated false)."""
    p = check(marker, uid_ok, manifest, version, root, verify_files, hdmi_audio)
    t = trial_check(trial or trial_path(marker), marker, uid_ok, manifest, version, root, verify_files, hdmi_audio, now)
    o = owner_check(owner or owner_path(marker), marker, uid_ok, manifest, version, root, verify_files, hdmi_audio)
    gate = "promoted" if p == "promoted" else ("trial" if t == "active" else ("owner" if o == "active" else p))
    return {"gate": gate, "promotion": p, "trial": t, "owner": o}


def gate_for(cfg, verify_files=True):
    """Porte lue depuis la configuration (même calcul pour opentv.service, opentv-player.service et la CLI)."""
    return state(cfg.playback_marker, cfg.install_manifest, cfg.kiosk_hdmi_audio, verify_files,
                 trial=cfg.playback_trial, owner=cfg.playback_owner)
