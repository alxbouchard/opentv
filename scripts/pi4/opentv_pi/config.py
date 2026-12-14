"""Configuration : fichier env lu (jamais exécuté), valeurs validées, chemins dérivés, état de l'appareil 0600."""
import json
import os
import re
import time

from . import validate
from .agents import atomic_write_json

ENV_FILE = "/etc/opentv/opentv.env"
KEY_RE = re.compile(r"OPENTV_[A-Z0-9_]{1,40}")
SOURCE_RE = re.compile(r"[a-z][a-z0-9-]{1,23}")
DEFAULTS = {
    "OPENTV_STATE_DIR": "/var/lib/opentv",
    "OPENTV_RUN_DIR": "/run/opentv",
    "OPENTV_SHARE_DIR": "/opt/opentv/share/ui",
    "OPENTV_QRCODE_JS": "",
    "OPENTV_FORYOU_ENGINE_DIR": "/opt/opentv/lib/foryou",
    "OPENTV_CATALOGUE_FILE": "",
    "OPENTV_FORYOU_SOURCE_ID": "films",
    "OPENTV_TV_PORT": "8080",
    "OPENTV_SETUP_PORT": "8081",
    "OPENTV_HOTSPOT_ENABLED": "1",
    "OPENTV_HOTSPOT_GRACE_S": "60",
    "OPENTV_HOTSPOT_MAX_S": "1200",
    "OPENTV_SETUP_TOKEN_TTL_S": "600",
    "OPENTV_WIFI_IFNAME": "wlan0",
    "OPENTV_AGENT_SOCKET": "",
    # fichiers clients des agents émis par root : dossier root:root 0755 (tmpfiles), aucune composante d'un home
    "OPENTV_AGENT_CLIENTS_DIR": "/etc/opentv/agents",
    "OPENTV_AGENT_GROUP": "opentv-agent",
    "OPENTV_SERVICE_USER": "opentv",
    "OPENTV_TV_CLIENT_USER": "opentv-kiosk",
    "OPENTV_NM_DIR": "/etc/NetworkManager/system-connections",
    # HDMI-CEC (opentv-cec.timer) : déclaration Playback « OpenTV » + touche OK. Jamais de réveil de la TV ni de
    # réannonce périodique.
    "OPENTV_CEC_BOOTSTRAP": "1",
    # 1 = UNE annonce <Active Source> par démarrage de la boîte (fenêtre bornée après le boot, TV allumée seulement) :
    # sans elle la télécommande Samsung ne pilote plus OpenTV après un redémarrage. 0 = jamais d'annonce automatique.
    "OPENTV_CEC_BOOT_ANNOUNCE": "1",
    "OPENTV_CEC_KEYMAP": "1",       # 1 = touche CEC Select (KEY_OK, perdue dans Chromium) -> KEY_ENTER
    # 1 = après le retour de la TV depuis une application native (séquence exacte émise par la TV vers notre adresse :
    # <Active Source> 0.0.0.0, <Routing Change>, <Set Stream Path>), rejouer UNE fois l'annonce sûre (TV allumée
    # seulement) pour que la télécommande pilote de nouveau OpenTV (opentv-cec-return.service). 0 = jamais.
    "OPENTV_CEC_RETURN_RECOVERY": "1",
    # 1 = après une reprise `announced` seulement : <Poll> neutre (1 octet, aucun opcode) vers la TV toutes les 15 s tant
    # que notre adresse reste la source choisie — la Samsung terrain cesse sinon de transmettre les touches après
    # quelques secondes/minutes. Jamais d'annonce, de réveil ni de question d'alimentation périodiques. 0 = jamais.
    # 0.7.6 : ignoré (aucun POLL) tant que le suiveur exclusif est actif ; repli seulement avec OPENTV_CEC_FOLLOWER=0.
    "OPENTV_CEC_RETURN_KEEPALIVE": "1",
    # 0.7.6 (opentv-cec-follower.service) : suiveur CEC exclusif minimal — répond seulement aux demandes de la TV
    # (<Report Power Status> « on » à <Give Device Power Status>, une <Active Source> à <Set Stream Path> vers notre
    # adresse, FEATURE_ABORT aux autres messages dirigés) ; jamais de réveil ni d'émission périodique.
    # 1 = actif ; canary = actif + une ligne de journal par demande (gate terrain, borné) ; 0 = arrêté (repli 0.7.5 :
    # le POLL du maintien OPENTV_CEC_RETURN_KEEPALIVE redevient possible).
    "OPENTV_CEC_FOLLOWER": "1",
    # télécommande sur téléphone (LAN, HTTP prototype) : ouverte seulement après la configuration, en ligne, sur
    # l'adresse LAN actuelle (jamais 0.0.0.0)
    "OPENTV_REMOTE_ENABLED": "1",
    "OPENTV_REMOTE_PORT": "8082",
    "OPENTV_REMOTE_MDNS": "1",      # 1 = QR vers <nom d'hôte>.local si ce nom désigne bien la boîte ; 0 = adresse
    # X TV Mode (0.7.7) : 1 = tuile X à l'accueil, extension locale du kiosque, route loopback de partage et outil
    # x_context ; 0 = retour arrière complet (aucune tuile, extension non chargée, route 404, x_context indisponible)
    "OPENTV_X_TV": "1",
    # X TV — saisie de l'IDENTIFIANT X depuis le téléphone appairé (0.7.10, xentry) : 0 par défaut (aucune route,
    # aucune UI, aucune séance) ; 1 = canari explicite seulement
    "OPENTV_X_PHONE_ENTRY": "0",
    # X TV — Retour Samsung COURT dans X (xescape/xremote.js) : 1 = page précédente/fil, tenue = OpenTV, filet de
    # relance sans accusé ; 0 = ancien contrat (chaque Retour relance le kiosque vers /tv), lu par l'aide au démarrage
    "OPENTV_X_BACK": "1",
    # « X · Essai » (xtrial) : 0 par défaut (aucune tuile, route /x-trial/ 404) ; 1 = tuile distincte de démo du NOUVEAU
    # client X (publications fictives, aucun compte ni appel réseau), à côté de la tuile X réelle ; exige OPENTV_X_TV=1
    "OPENTV_X_TRIAL": "0",
    # Tuile X en MODE COMPTE (xaccount) : 0 par défaut (tuile X -> x.com, route /x-account/ et /api/x/* 404) ; 1 = la
    # tuile X ouvre le client X autonome sur /x-account/ (aucune démo ; sans adaptateur de compte : « non relié »).
    # Exige OPENTV_X_TV=1. Retour arrière : 0 (profil Chromium jamais touché)
    "OPENTV_X_ACCOUNT": "0",
    # configuration du PROPRIÉTAIRE du compte X (mode compte) : JSON opentv 0600 hors dépôt (client OAuth, redirect_uri
    # HTTPS exacte, certificat, state_dir). Absente => tuile « non configurée », aucune requête, aucun port ouvert.
    "OPENTV_X_ACCOUNT_CONFIG": "/etc/opentv/x-account/x-account.json",
    # Réglages → « Éteindre la boîte » (0.7.23, poweroff.py) : arrêt propre confirmé à la TV (télécommande ou pavé du
    # téléphone appairé), exécuté par systemd (opentv-poweroff.service, OnSuccess=poweroff.target). 0 = entrée absente,
    # routes refusées, action root refusée (retour arrière sans désinstaller)
    "OPENTV_POWEROFF": "1",
    # « Regarder » : source approuvée hors Git (root:opentv 0640, voir source.py) et contrôleur du lecteur
    # (opentv-player.service, compte opentv-kiosk) joint par socket Unix authentifié
    "OPENTV_SOURCE_FILE": "/etc/opentv/source.env",
    "OPENTV_PLAYER_SOCKET": "/run/opentv-player/player.sock",
    # porte de production (promotion.py) : témoin root:root écrit seulement après la validation terrain, jamais livré
    "OPENTV_PLAYBACK_MARKER": "/etc/opentv/playback-promoted",
    # manifeste de la livraison installée (root:root) : la promotion est liée à son empreinte (livraison entière)
    "OPENTV_INSTALL_MANIFEST": "/opt/opentv/MANIFEST.sha256",
    # aide des touches (seul détenteur du groupe input, compte opentv-keys) et compte du contrôleur du lecteur
    "OPENTV_PLAYER_KEYS_SOCKET": "/run/opentv-player-keys/keys.sock",
    "OPENTV_PLAYER_USER": "opentv-kiosk",
    "OPENTV_PLAYER_KEYS_USER": "opentv-keys",
    # rafraîchissement quotidien du catalogue (opentv-catalogue-refresh.timer, source approuvée seulement) : un candidat
    # est refusé sous OPENTV_CATALOGUE_MIN_ITEMS éléments, ou s'il perd plus de OPENTV_CATALOGUE_MAX_DROP_PCT % du
    # catalogue valide actuel (nombre ou site_id conservés) — l'ancien catalogue reste alors en place
    "OPENTV_CATALOGUE_MIN_ITEMS": "20",
    "OPENTV_CATALOGUE_MAX_DROP_PCT": "25",
    # notes TMDb après chaque rafraîchissement réussi (opentv-catalogue-ratings.service, ratings.py) : jeton HORS de
    # ce fichier, dans TMDB_DIR/token (chemin FIXE, non configurable : c'est ce dossier que masquent les unités)
    "OPENTV_TMDB_LANGUAGES": "fr-FR,fr-CA",
    "OPENTV_TMDB_MAX_REQUESTS": "300",
    "OPENTV_TMDB_RATING_MAX_AGE_DAYS": "7",
    "OPENTV_TMDB_RECHECK_DAYS": "30",
}
TMDB_LANG_RE = re.compile(r"[a-z]{2}-[A-Z]{2}")
# dossier du jeton TMDb : root:opentv 0750, créé par tmpfiles (installation et chaque démarrage) avant toute unité,
# masqué par InaccessiblePaths=-/etc/opentv/tmdb dans toutes les unités sauf celles des notes. Fixe (jamais lu de
# opentv.env) : un chemin configurable échapperait au masque.
TMDB_DIR = "/etc/opentv/tmdb"
TMDB_TOKEN_NAME = "token"
# Échéance de restitution de la PCM HDMI exclusive (vc4hdmiN) avant « Regarder » : Chromium la garde ~5 s après avoir
# quitté une page sonore (mesuré, rapport audio-route-0729), ~14,5 s après pause/sourdine sur place ; 8 s couvre le
# premier cas avec marge sans faire attendre l'utilisateur au-delà (hdmi_handoff.DEADLINE_DEFAULT_S).
PLAYER_AUDIO_HANDOFF_S = 8.0


def read_env_file(path, cap=65536):
    """KEY=VALUE (guillemets simples/doubles retirés). Seules les clés OPENTV_* sont retenues ; rien n'est évalué."""
    out = {}
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read(cap)
    except OSError:
        return out
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, _, v = line.partition("=")
        k, v = k.strip(), v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
            v = v[1:-1]
        if KEY_RE.fullmatch(k):
            out[k] = v
    return out


def _port(v, name):
    if not re.fullmatch(r"[0-9]{1,5}", v or "") or not (int(v) == 0 or 1024 <= int(v) <= 65535):
        raise ValueError("config: %s invalide" % name)
    return int(v)


def _bool(v, name):
    if v not in ("0", "1"):
        raise ValueError("config: %s doit valoir 0 ou 1" % name)
    return v == "1"


def _num(v, lo, hi, name):
    try:
        f = float(v)
    except ValueError:
        raise ValueError("config: %s invalide" % name)
    if not lo <= f <= hi:
        raise ValueError("config: %s hors bornes" % name)
    return f


class Config:
    def __init__(self, env=None):
        e = dict(DEFAULTS)
        e.update({k: v for k, v in (env or {}).items() if KEY_RE.fullmatch(k)})
        self.raw = e
        self.state_dir = e["OPENTV_STATE_DIR"]
        self.run_dir = e["OPENTV_RUN_DIR"]
        self.share_dir = e["OPENTV_SHARE_DIR"]
        self.qrcode_js = e["OPENTV_QRCODE_JS"] or os.path.join(self.share_dir, "qrcode.js")
        self.engine_dir = e["OPENTV_FORYOU_ENGINE_DIR"]
        self.catalogue_file = e["OPENTV_CATALOGUE_FILE"] or os.path.join(self.state_dir, "catalogue.json")
        if os.path.basename(self.catalogue_file) == "cinema-meta.v1.json":
            raise ValueError("config: OPENTV_CATALOGUE_FILE réservé")
        if not SOURCE_RE.fullmatch(e["OPENTV_FORYOU_SOURCE_ID"]):
            raise ValueError("config: OPENTV_FORYOU_SOURCE_ID invalide")
        self.source_id = e["OPENTV_FORYOU_SOURCE_ID"]
        self.tv_port = _port(e["OPENTV_TV_PORT"], "OPENTV_TV_PORT")
        self.setup_port = _port(e["OPENTV_SETUP_PORT"], "OPENTV_SETUP_PORT")
        self.hotspot_enabled = _bool(e["OPENTV_HOTSPOT_ENABLED"], "OPENTV_HOTSPOT_ENABLED")
        self.hotspot_grace_s = _num(e["OPENTV_HOTSPOT_GRACE_S"], 10, 3600, "OPENTV_HOTSPOT_GRACE_S")
        # durée maximale cumulée du Wi-Fi temporaire depuis son premier démarrage (par démarrage de la boîte)
        self.hotspot_max_s = _num(e["OPENTV_HOTSPOT_MAX_S"], 120, 3600, "OPENTV_HOTSPOT_MAX_S")
        self.token_ttl_s = _num(e["OPENTV_SETUP_TOKEN_TTL_S"], 60, 3600, "OPENTV_SETUP_TOKEN_TTL_S")
        if not re.fullmatch(r"[a-z][a-z0-9]{1,14}", e["OPENTV_WIFI_IFNAME"]):
            raise ValueError("config: OPENTV_WIFI_IFNAME invalide")
        self.wifi_ifname = e["OPENTV_WIFI_IFNAME"]
        self.agent_socket = e["OPENTV_AGENT_SOCKET"] or os.path.join(self.run_dir, "agent.sock")
        if not os.path.isabs(e["OPENTV_AGENT_CLIENTS_DIR"]):
            raise ValueError("config: OPENTV_AGENT_CLIENTS_DIR doit être absolu")
        self.agent_clients_dir = e["OPENTV_AGENT_CLIENTS_DIR"]
        for k in ("OPENTV_AGENT_GROUP", "OPENTV_SERVICE_USER", "OPENTV_TV_CLIENT_USER", "OPENTV_PLAYER_USER",
                  "OPENTV_PLAYER_KEYS_USER"):
            if not re.fullmatch(r"[a-z_][a-z0-9_-]{0,31}", e[k]):
                raise ValueError("config: %s invalide" % k)
        self.agent_group = e["OPENTV_AGENT_GROUP"]
        self.service_user = e["OPENTV_SERVICE_USER"]
        self.tv_client_user = e["OPENTV_TV_CLIENT_USER"]
        self.nm_dir = e["OPENTV_NM_DIR"]
        self.cec_bootstrap = _bool(e["OPENTV_CEC_BOOTSTRAP"], "OPENTV_CEC_BOOTSTRAP")
        self.cec_keymap = _bool(e["OPENTV_CEC_KEYMAP"], "OPENTV_CEC_KEYMAP")
        self.cec_boot_announce = _bool(e["OPENTV_CEC_BOOT_ANNOUNCE"], "OPENTV_CEC_BOOT_ANNOUNCE")
        self.cec_return_recovery = _bool(e["OPENTV_CEC_RETURN_RECOVERY"], "OPENTV_CEC_RETURN_RECOVERY")
        follower = {"1": "on", "canary": "canary", "0": "off"}.get(e["OPENTV_CEC_FOLLOWER"])
        if follower is None:
            raise ValueError("config: OPENTV_CEC_FOLLOWER invalide (1, canary ou 0)")
        self.cec_follower = follower
        # maintien POLL 0.7.4 : jamais à côté du suiveur exclusif (aucune émission périodique) ; repli explicite seul
        self.cec_return_keepalive = _bool(e["OPENTV_CEC_RETURN_KEEPALIVE"], "OPENTV_CEC_RETURN_KEEPALIVE") and \
            follower == "off"
        self.remote_enabled = _bool(e["OPENTV_REMOTE_ENABLED"], "OPENTV_REMOTE_ENABLED")
        self.remote_port = _port(e["OPENTV_REMOTE_PORT"], "OPENTV_REMOTE_PORT")
        self.remote_mdns = _bool(e["OPENTV_REMOTE_MDNS"], "OPENTV_REMOTE_MDNS")
        self.x_tv = _bool(e["OPENTV_X_TV"], "OPENTV_X_TV")
        self.x_phone_entry = _bool(e["OPENTV_X_PHONE_ENTRY"], "OPENTV_X_PHONE_ENTRY")
        self.x_back = _bool(e["OPENTV_X_BACK"], "OPENTV_X_BACK")
        self.x_trial = _bool(e["OPENTV_X_TRIAL"], "OPENTV_X_TRIAL")
        self.x_account = _bool(e["OPENTV_X_ACCOUNT"], "OPENTV_X_ACCOUNT")
        self.x_account_config = e["OPENTV_X_ACCOUNT_CONFIG"]
        if not os.path.isabs(self.x_account_config):
            raise ValueError("config: OPENTV_X_ACCOUNT_CONFIG doit être un chemin absolu")
        self.poweroff = _bool(e["OPENTV_POWEROFF"], "OPENTV_POWEROFF")
        # demande d'arrêt : tmpfs SEULEMENT (/run/opentv-poweroff, tmpfiles root:opentv 0730 ; jamais créé par le
        # service) ; témoin de désinstallation lu par l'action root (même parent que OPENTV_RUN_DIR)
        run_parent = os.path.dirname(self.run_dir.rstrip("/"))
        self.poweroff_dir = self.run_dir.rstrip("/") + "-poweroff"
        self.uninstalling_marker = os.path.join(run_parent, "opentv-uninstalling")
        self.source_file = e["OPENTV_SOURCE_FILE"]
        self.player_socket = e["OPENTV_PLAYER_SOCKET"]
        self.playback_marker = e["OPENTV_PLAYBACK_MARKER"]
        # essai terrain HDMI borné (promotion.TRIAL_NAME) : à côté du témoin, jamais configurable séparément
        self.playback_trial = os.path.join(os.path.dirname(self.playback_marker) or ".", "playback-field-trial")
        # opt-in du propriétaire, sans échéance (promotion.OWNER_NAME) : idem, jamais configurable séparément
        self.playback_owner = os.path.join(os.path.dirname(self.playback_marker) or ".", "playback-owner-optin")
        self.install_manifest = e["OPENTV_INSTALL_MANIFEST"]
        self.player_keys_socket = e["OPENTV_PLAYER_KEYS_SOCKET"]
        self.player_user = e["OPENTV_PLAYER_USER"]
        self.player_keys_user = e["OPENTV_PLAYER_KEYS_USER"]
        # son du kiosque sur HDMI : OPT-IN exact (« 1 », même règle que bin/opentv-kiosk-browser) ; toute autre valeur
        # = comportement d'avant (kiosque sur ALSA default, « Regarder » lancé sans attendre la sortie HDMI). Jamais
        # d'erreur de configuration ici : une valeur inattendue ne doit pas faire tomber le service.
        self.kiosk_hdmi_audio = e.get("OPENTV_KIOSK_HDMI_AUDIO") == "1"
        # attente bornée de la PCM HDMI avant « Regarder » (0 = aucune attente) : seulement si le kiosque peut la tenir
        self.player_audio_handoff_s = PLAYER_AUDIO_HANDOFF_S if self.kiosk_hdmi_audio else 0.0
        if not re.fullmatch(r"[0-9]{1,4}", e["OPENTV_CATALOGUE_MIN_ITEMS"]) or \
                not 1 <= int(e["OPENTV_CATALOGUE_MIN_ITEMS"]) <= 2000:
            raise ValueError("config: OPENTV_CATALOGUE_MIN_ITEMS invalide (1 à 2000)")
        self.catalogue_min_items = int(e["OPENTV_CATALOGUE_MIN_ITEMS"])
        if not re.fullmatch(r"[0-9]{1,2}", e["OPENTV_CATALOGUE_MAX_DROP_PCT"]) or \
                not 0 <= int(e["OPENTV_CATALOGUE_MAX_DROP_PCT"]) <= 90:
            raise ValueError("config: OPENTV_CATALOGUE_MAX_DROP_PCT invalide (0 à 90)")
        self.catalogue_max_drop_pct = int(e["OPENTV_CATALOGUE_MAX_DROP_PCT"])
        self.tmdb_dir = TMDB_DIR
        self.tmdb_token_name = TMDB_TOKEN_NAME
        self.tmdb_file = os.path.join(TMDB_DIR, TMDB_TOKEN_NAME)
        langs = tuple(x for x in e["OPENTV_TMDB_LANGUAGES"].split(","))
        if not 1 <= len(langs) <= 3 or not all(TMDB_LANG_RE.fullmatch(x) for x in langs):
            raise ValueError("config: OPENTV_TMDB_LANGUAGES invalide (1 à 3 codes xx-XX séparés par des virgules)")
        self.tmdb_languages = langs
        if not re.fullmatch(r"[0-9]{1,4}", e["OPENTV_TMDB_MAX_REQUESTS"]) or \
                not 1 <= int(e["OPENTV_TMDB_MAX_REQUESTS"]) <= 2000:
            raise ValueError("config: OPENTV_TMDB_MAX_REQUESTS invalide (1 à 2000)")
        self.tmdb_max_requests = int(e["OPENTV_TMDB_MAX_REQUESTS"])
        self.tmdb_rating_max_age_s = _num(e["OPENTV_TMDB_RATING_MAX_AGE_DAYS"], 1, 90,
                                          "OPENTV_TMDB_RATING_MAX_AGE_DAYS") * 86400
        self.tmdb_recheck_s = _num(e["OPENTV_TMDB_RECHECK_DAYS"], 1, 365, "OPENTV_TMDB_RECHECK_DAYS") * 86400
        s = self.state_dir
        self.device_file = os.path.join(s, "device.json")
        self.setup_flag = os.path.join(s, "setup-requested")
        self.hotspot_state = os.path.join(s, "hotspot.json")
        self.hotspot_rearm = os.path.join(s, "hotspot-rearm")
        self.apply_state = os.path.join(s, "wifi-apply.json")
        self.jobs_dir = os.path.join(s, "netjobs")
        self.jobs_tmp = os.path.join(s, "netjobs-tmp")
        self.results_dir = os.path.join(s, "netresults")
        # connexion de Muse depuis la TV : jobs 0600 du service (jeton SDK le temps de la prise en charge par le helper
        # root opentv-muse-setup) sur tmpfs SEULEMENT (/run/opentv-musejobs, tmpfiles : jamais écrits sur la carte SD,
        # effacés par une coupure de courant) ; file et brouillons sous un même parent (rename atomique, un seul
        # montage inscriptible). Progression et état public déposés par ce helper (sans secret) : /var/lib/opentv.
        # Jamais lus par une autre unité.
        self.muse_run_dir = self.run_dir.rstrip("/") + "-musejobs"
        self.muse_jobs_dir = os.path.join(self.muse_run_dir, "queue")
        self.muse_jobs_tmp = os.path.join(self.muse_run_dir, "tmp")
        self.muse_results_dir = os.path.join(s, "museresults")
        self.registry_file = os.path.join(s, "agents.json")
        self.audit_file = os.path.join(s, "audit.jsonl")
        self.foryou_state = os.path.join(s, "foryou")
        self.remote_file = os.path.join(s, "remote.json")
        self.source_state = os.path.join(s, "source")
        # OpenTV Canvas : scène publiée + historique (opentv_pi/canvas*.py). Dossier créé par tmpfiles (opentv:opentv
        # 0700, avant toute unité) : seul opentv.service l'écrit ; toute autre unité le masque (InaccessiblePaths=).
        self.canvas_dir = os.path.join(s, "canvas")

    @classmethod
    def load(cls, path=ENV_FILE, environ=None):
        env = read_env_file(path)
        env.update({k: v for k, v in (os.environ if environ is None else environ).items() if KEY_RE.fullmatch(k)})
        return cls(env)

    def ensure_dirs(self):
        for d in (self.state_dir, self.jobs_dir, self.jobs_tmp, self.results_dir, self.foryou_state,
                  self.muse_results_dir):
            os.makedirs(d, mode=0o700, exist_ok=True)
        os.makedirs(self.run_dir, mode=0o750, exist_ok=True)
        # /run/opentv-musejobs : créé par tmpfiles (au démarrage et à l'installation) ; ici seulement s'il manque
        # (tests, développement). Échec : la connexion de Muse depuis la TV reste indisponible, rien d'autre.
        for d in (self.muse_run_dir, self.muse_jobs_dir, self.muse_jobs_tmp):
            try:
                os.makedirs(d, mode=0o700, exist_ok=True)
            except OSError:
                break


def load_device(cfg):
    """-> {"name", "configured_at"} ou None (non configuré / illisible : fail-closed vers la configuration)."""
    try:
        with open(cfg.device_file, encoding="utf-8") as f:
            d = json.load(f)
        return {"name": validate.device_name(d["name"]), "configured_at": d.get("configured_at")}
    except (OSError, ValueError, KeyError, TypeError):
        return None


def save_device(cfg, data):
    d = {"v": 1, "name": validate.device_name(data["name"]), "configured_at": round(time.time(), 3)}
    return atomic_write_json(cfg.device_file, d)
