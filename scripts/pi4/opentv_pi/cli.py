"""opentv-pi : serve | preflight | health | net-helper | ap-guard | agent issue|list|revoke | setup reset | cec |
cec-bootstrap | cec-return-monitor | cec-follower | catalogue status|refresh|rollback|resume|ratings|ratings-retry|ratings-credential |
muse status|pair|unpair|prepare-bluetooth|restore-bluetooth | muse-setup-helper |
manifest verify."""
import argparse
import json
import os
import signal
import socket
import sys
import threading
import time

from . import VERSION, agents, apguard, cec, cecboot, cecfollower, cecreturn, config, fsutil, health, nethelper, preflight

# Boucle du service : un tick (au pire netstate.NMCLI_TIMEOUT_S + IP_TIMEOUT_S, CEC en thread) puis cette attente.
# Le test de budget vérifie que (tick + attente) × 2 ≤ WatchdogSec de opentv.service.
LOOP_INTERVAL_S = 2.0
# propriétaires admis pour chaque composant du dossier des fichiers clients (root seulement en production)
CLIENT_DIR_TRUSTED_UIDS = (0,)


def log(event, **fields):
    rec = {"ts": round(time.time(), 3), "event": event}
    rec.update(fields)
    sys.stdout.write(json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\n")
    sys.stdout.flush()


def sd_notify(msg):
    """Protocole sd_notify (stdlib) : READY=1, WATCHDOG=1, STOPPING=1. Sans NOTIFY_SOCKET : rien."""
    addr = os.environ.get("NOTIFY_SOCKET")
    if not addr or addr[0] not in "@/":
        return False
    if addr[0] == "@":
        addr = "\0" + addr[1:]
    s = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    try:
        s.connect(addr)
        s.sendall(msg.encode("ascii"))
        return True
    except OSError:
        return False
    finally:
        s.close()


def _out(obj, code=0):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=1) + "\n")
    return code


def cmd_serve(a):
    from . import agentport, web
    from .app import App
    cfg = config.Config.load(a.env)
    cfg.ensure_dirs()
    app = App(cfg, log=log)
    servers = web.WebServers(app)
    servers.start_tv()
    gid = None
    try:
        import grp
        gid = grp.getgrnam(cfg.agent_group).gr_gid
    except (ImportError, KeyError):
        log("agent_group_missing", group=cfg.agent_group)
    svc = agentport.AgentService(app, app.registry, app.audit, log=log)
    port = agentport.AgentPortServer(cfg.agent_socket, svc.handle, gid=gid)
    threading.Thread(target=port.serve_forever, daemon=True, name="agent-port").start()
    stop = threading.Event()
    for s in (signal.SIGTERM, signal.SIGINT):
        signal.signal(s, lambda *_: stop.set())
    log("started", version=VERSION, tv_port=servers.tv_port(), setup=app.setup_mode)
    sd_notify("READY=1")
    while not stop.is_set():
        try:
            app.tick()
            servers.sync_lan()
        except Exception as e:   # la boucle survit ; systemd redémarre si le watchdog n'est plus nourri
            log("tick_error", error=type(e).__name__)
        sd_notify("WATCHDOG=1")
        stop.wait(LOOP_INTERVAL_S)
    sd_notify("STOPPING=1")
    servers.stop()
    port.shutdown()
    port.server_close()
    app.close()
    log("stopped")
    return 0


def cmd_preflight(a):
    if a.root == "/" and (a.assume_arch or a.assume_nm_active):
        return _out({"ok": False, "error": "assume_flags_only_with_test_root"}, 2)
    rep = preflight.run(a.root, assume_arch=a.assume_arch, assume_nm_active=a.assume_nm_active, stage=a.stage)
    if a.text:
        for c in rep["checks"]:
            sys.stdout.write("[%-4s] %-16s %s\n" % (c["status"], c["id"], c["detail"]))
        if rep["missing_packages"]:
            sys.stdout.write("dépendances absentes (installées par prepare) : %s\n" % " ".join(rep["missing_packages"]))
        sys.stdout.write("préflight %s : %s\n" % ("matériel" if a.stage == "hardware" else "complet",
                                                   "OK" if rep["ok"] else "ÉCHEC"))
        return 0 if rep["ok"] else 1
    return _out(rep, 0 if rep["ok"] else 1)


def cmd_health(a):
    cfg = config.Config.load(a.env)
    rep = health.run(cfg, root=a.root, check_http=not a.no_http)
    return _out(rep, 0 if rep["ok"] else 1)


def cmd_net_helper(a):
    cfg = config.Config.load(a.env)
    if a.no_chown:
        owner = os.getuid() if a.owner_uid is None else a.owner_uid
    else:
        if os.geteuid() != 0:
            return _out({"ok": False, "error": "root_required"}, 2)
        import pwd
        try:
            owner = pwd.getpwnam(cfg.service_user).pw_uid
        except KeyError:
            return _out({"ok": False, "error": "service_user_missing"}, 2)
    h = nethelper.Helper(a.jobs or cfg.jobs_dir, a.results or cfg.results_dir, a.nm_dir or cfg.nm_dir, owner,
                         chown=not a.no_chown, ifname=cfg.wifi_ifname)
    res = h.run_once()
    return _out({"ok": True, "processed": len(res), "failed": sum(1 for r in res if not r["ok"])})


def cmd_ap_guard(a):
    """(root) Garde du Wi-Fi temporaire : arrête opentv-setup-ap si le service est inactif ou le budget dépassé."""
    if os.geteuid() != 0:
        return _out({"ok": False, "error": "root_required"}, 2)
    return _out(apguard.run(a.env, force=a.force_stop))


def _owner_ids(name):
    import pwd
    pw = pwd.getpwnam(name)
    return pw.pw_uid, pw.pw_gid, pw.pw_dir


def _private_group(pw):
    """Le groupe principal du compte ne contient que lui (sinon un fichier root:<gid> 0640 fuirait le jeton)."""
    import grp
    import pwd
    try:
        g = grp.getgrgid(pw.pw_gid)
    except KeyError:
        return False
    if any(m != pw.pw_name for m in g.gr_mem):
        return False
    return all(p.pw_gid != pw.pw_gid or p.pw_uid == pw.pw_uid for p in pwd.getpwall())


def issue_root_client(cfg, reg, ids, agent_id, scopes, pw, force=False, trusted_uids=None):
    """Émission par root : le fichier client va dans cfg.agent_clients_dir (root:root 0755, vérifié composant par
    composant), jamais dans le home du compte. Fichier root:<groupe privé> 0640 (root:root 0600 pour root) : lisible
    par l'agent, non modifiable. Toute validation précède l'émission ; un échec d'écriture rétablit le registre.
    Partagé par `agent issue` et `muse pair`. -> (code, rapport) ; aucun jeton dans le rapport."""
    if pw.pw_uid == 0:
        gid, mode = 0, 0o600
    elif _private_group(pw):
        gid, mode = pw.pw_gid, 0o640
    else:
        return 2, {"ok": False, "error": "owner_group_not_private"}
    name = agents.client_file_name(agent_id, pw.pw_uid)
    try:
        dfd = fsutil.open_trusted_dir(cfg.agent_clients_dir,
                                      CLIENT_DIR_TRUSTED_UIDS if trusted_uids is None else trusted_uids)
    except OSError:
        return 2, {"ok": False, "error": "clients_dir_unsafe",
                   "note": "%s doit exister, root:root 0755 (systemd-tmpfiles --create)." % cfg.agent_clients_dir}
    try:
        prev = []
        try:
            tok = reg.issue(agent_id, scopes, force=force, previous=prev, **ids)
        except ValueError as e:
            return 2, {"ok": False, "error": str(e)}
        except OSError as e:
            return 2, {"ok": False, "error": _registry_os_error(e)}
        try:
            fsutil.atomic_write(dfd, name, agents.client_config_bytes(agent_id, tok, cfg.agent_socket), mode=mode,
                                uid=0, gid=gid)
        except OSError:
            return 2, dict({"ok": False, "error": "client_write_failed"}, **_rollback(reg, agent_id, tok, prev, ids))
        finally:
            tok = None
    finally:
        os.close(dfd)
    path = os.path.join(cfg.agent_clients_dir, name)
    return 0, {"ok": True, "agent": agent_id, "scopes": sorted(set(scopes)), "config": path, "owner": pw.pw_name,
               "replaced_previous": bool(prev and prev[0])}


def _issue_root(a, cfg, reg, ids, scopes):
    import pwd
    if a.out:
        return _out({"ok": False, "error": "out_forbidden_as_root",
                     "note": "Sous root, le fichier client est toujours créé dans %s." % cfg.agent_clients_dir}, 2)
    try:
        pw = pwd.getpwnam(a.owner or "root")
    except KeyError:
        return _out({"ok": False, "error": "owner_missing"}, 2)
    code, rep = issue_root_client(cfg, reg, ids, a.id, scopes, pw, force=a.force)
    if code != 0:
        return _out(rep, code)
    rep.pop("replaced_previous", None)
    rep["mcp"] = {"command": "/opt/opentv/bin/opentv-mcp", "args": ["--config", rep["config"]]}
    rep["note"] = ("Le compte %s doit être membre du groupe %s (sudo gpasswd -a %s %s) pour joindre le socket."
                   % (pw.pw_name, cfg.agent_group, pw.pw_name, cfg.agent_group))
    return _out(rep)


def _registry_os_error(e):
    return "registry_busy" if isinstance(e, agents.RegistryBusy) else "registry_write_failed"


def _rollback(reg, agent_id, tok, prev, ids):
    """Retour arrière d'une émission dont le fichier client n'a pu être écrit ; un registre devenu illisible ou
    verrouillé n'est jamais forcé : l'échec est rapporté (le jeton émis n'a été écrit nulle part ailleurs)."""
    try:
        reg.rollback_issue(agent_id, tok, prev[0] if prev else None, **ids)
        return {}
    except ValueError as e:
        return {"rollback": str(e)}
    except OSError as e:
        return {"rollback": _registry_os_error(e)}


def cmd_agent(a):
    cfg = config.Config.load(a.env)
    reg = agents.Registry(cfg.registry_file)
    ids = {"uid": None, "gid": None}   # root : le registre reste la propriété de l'utilisateur du service
    root = os.geteuid() == 0
    if root:
        try:
            ids["uid"], ids["gid"] = _owner_ids(cfg.service_user)[:2]
        except KeyError:
            return _out({"ok": False, "error": "service_user_missing"}, 2)
    if a.action == "list":
        return _out({"ok": True, "agents": reg.list(), "policy": reg.policy()})
    if a.action == "revoke":
        try:
            gone = reg.revoke(a.id, **ids)
        except ValueError as e:   # registre illisible : jamais remplacé par un registre vide
            return _out({"ok": False, "error": str(e)}, 2)
        except OSError as e:
            return _out({"ok": False, "error": _registry_os_error(e)}, 2)
        return _out({"ok": True, "revoked": gone})
    if a.id in agents.LINKED_POLICY:   # identité dédiée du pont Muse : émise/révoquée seulement par `muse pair|unpair`
        return _out({"ok": False, "error": "reserved_agent_id",
                     "note": "Identité réservée au pont Muse : sudo /opt/opentv/bin/opentv-pi muse pair (ou unpair)."},
                    2)
    scopes = [s for s in (a.scopes or "").split(",") if s]
    if root:
        return _issue_root(a, cfg, reg, ids, scopes)
    # sans privilège : fichier dans le home de l'utilisateur courant seulement (aucun autre compte)
    if a.owner:
        try:
            owner_uid = _owner_ids(a.owner)[0]
        except KeyError:
            return _out({"ok": False, "error": "owner_missing"}, 2)
        if owner_uid != os.geteuid():
            return _out({"ok": False, "error": "root_required_for_owner"}, 2)
    out = a.out or os.path.join(os.path.expanduser("~"), ".config", "opentv", "agent-%s.json" % a.id)
    prev = []
    try:
        tok = reg.issue(a.id, scopes, force=a.force, previous=prev)
    except ValueError as e:
        return _out({"ok": False, "error": str(e)}, 2)
    except OSError as e:
        return _out({"ok": False, "error": _registry_os_error(e)}, 2)
    try:
        os.makedirs(os.path.dirname(out), mode=0o700, exist_ok=True)
        agents.write_client_config(out, a.id, tok, cfg.agent_socket)
    except OSError:
        return _out(dict({"ok": False, "error": "client_write_failed"}, **_rollback(reg, a.id, tok, prev, ids)), 2)
    finally:
        tok = None
    return _out({"ok": True, "agent": a.id, "scopes": sorted(set(scopes)), "config": out,
                 "mcp": {"command": "/opt/opentv/bin/opentv-mcp", "args": ["--config", out]},
                 "note": "Le compte courant doit être membre du groupe %s (sudo gpasswd -a $USER %s) pour joindre "
                         "le socket." % (cfg.agent_group, cfg.agent_group)})


def cmd_setup(a):
    """Réaffiche le QR et réarme explicitement le Wi-Fi temporaire (budget OPENTV_HOTSPOT_MAX_S neuf).

    Sous root, dans un dossier appartenant au compte du service : ouverture O_NOFOLLOW|O_NONBLOCK relative au dossier,
    fichier régulier à lien unique exigé, propriétaire/mode fixés par fchown/fchmod sur le descripteur."""
    cfg = config.Config.load(a.env)
    uid = gid = owners = None
    if os.geteuid() == 0:
        try:
            uid, gid, _ = _owner_ids(cfg.service_user)
            owners = (0, uid)
        except KeyError:
            owners = (0,)
    for path in (cfg.setup_flag, cfg.hotspot_rearm):
        try:
            fsutil.touch_regular(path, 0o600, uid=uid, gid=gid, allowed_owners=owners)
        except OSError as e:
            return _out({"ok": False, "error": "unsafe_path", "path": os.path.basename(path),
                         "reason": getattr(e, "reason", "os_error")}, 2)
    return _out({"ok": True, "setup": "requested", "hotspot": "rearmed"})


CEC_ANNOUNCE_UNIT = "opentv-cec-announce.service"
CEC_ACTIVATE_TIMEOUT_S = 75   # > TimeoutStartSec=60 de l'unité : systemctl attend la fin du oneshot
CEC_BUSY_EXIT = 75            # EX_TEMPFAIL : réactivation refusée, un passage de la minuterie tenait le verrou
CEC_STATUS_TIMEOUT_S = 5
CEC_RETRY_NOTE = ("Un passage CEC automatique était en cours : réessayer dans une minute avec "
                  "sudo /opt/opentv/bin/opentv-pi cec --activate")


def _announce_unit_busy():
    """Le dernier échec de l'unité de réactivation vient-il du verrou ? Seul l'entier ExecMainStatus est lu (argv
    fixe, borné) ; aucune sortie de systemctl n'est rapportée."""
    rc, out = nethelper.default_runner(["systemctl", "show", "--property=ExecMainStatus", "--value",
                                        CEC_ANNOUNCE_UNIT], CEC_STATUS_TIMEOUT_S)
    v = (out or "").strip()
    return rc == 0 and v.isdigit() and len(v) <= 3 and int(v) == CEC_BUSY_EXIT


def cmd_cec(a):
    """État CEC vérifiable sans émission : adaptateurs, configuration OpenTV, annonce de ce démarrage, touche OK.

    --activate (root) : réactivation explicite — démarre opentv-cec-announce.service (compte opentv, TV allumée
    seulement, jamais de réveil, ignore le témoin de démarrage), puis relit l'état. Le code de sortie de systemctl ne
    suffit pas (unité sautée sans /dev/cec*, amorçage désactivé, HDMI débranché, configuration étrangère… sortent en
    0) : la réactivation n'est réussie que si le témoin du démarrage courant (même boot_id) a été réécrit pendant
    l'appel, ce que cecboot ne fait qu'après une <Active Source> transmise. Aucune sortie brute de systemctl."""
    state_dir = os.path.join(a.root, cecboot.STATE_DIR.lstrip("/"))
    proc_root = os.path.join(a.root, "proc")
    activation = None
    if getattr(a, "activate", False):
        if os.geteuid() != 0:
            return _out({"ok": False, "error": "root_required",
                         "note": "sudo /opt/opentv/bin/opentv-pi cec --activate"}, 2)
        boot = cecboot.bootid.read(proc_root)
        _, before = cecboot.marker_stamp(state_dir, boot)
        rc, _ = nethelper.default_runner(["systemctl", "start", CEC_ANNOUNCE_UNIT], CEC_ACTIVATE_TIMEOUT_S)
        _, after = cecboot.marker_stamp(state_dir, boot)
        announced = bool(boot) and boot == cecboot.bootid.read(proc_root) and after is not None and after != before
        activation = {"ok": rc == 0 and announced, "unit": CEC_ANNOUNCE_UNIT, "service_ok": rc == 0,
                      "announced": announced}
        if rc == 0 and not announced:
            activation["result"] = "no_announcement" if boot else "boot_unknown"
        elif rc != 0 and _announce_unit_busy():
            activation["result"] = "busy"
    rep = cec.discover(a.root)
    rep["bootstrap"] = cecboot.load_announced(state_dir, cecboot.bootid.read(proc_root))
    km = cecboot.KernelKeymap(a.root)
    for ad in rep["adapters"]:
        ad["announced_this_boot"] = rep["bootstrap"].get(ad["device"]) == ad.get("physical_address")
        if ad.get("readable") and (ad.get("driver") or "").startswith("vc4"):
            ev = cecboot.find_input(a.root, ad.get("adapter"))
            try:
                code = km.get(ev, 0x00) if ev else None
                ad["select_key"] = {cecboot.KEY_ENTER: "enter", cecboot.KEY_OK: "kernel_default_ok"}.get(
                    code, "custom" if ev else "no_input_device")
            except OSError:
                ad["select_key"] = "unreadable"
    if activation is not None:
        rep["activation"] = activation
        if not activation["ok"]:
            rep["note"] = (CEC_RETRY_NOTE if activation.get("result") == "busy"
                           else "journalctl -b -u " + CEC_ANNOUNCE_UNIT + " -n 20 --no-pager")
            return _out(rep, 1)
    return _out(rep)


def _line(obj, code=0):
    """Une ligne JSON compacte (journal de la minuterie) ; uniquement des champs construits par cecboot."""
    sys.stdout.write(json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n")
    return code


def cmd_cec_bootstrap(a):
    """Amorçage CEC (opentv-cec.service, compte opentv) ou retour arrière --release (root, désinstallation)."""
    if a.release:
        res = cecboot.release(a.root)
        return _line(dict(res, event="cec_release"), 0 if res["ok"] else 1)
    if os.geteuid() == 0:   # root n'écrit jamais dans /run/opentv-cec (dossier du compte opentv)
        unit = "opentv-cec-announce.service" if a.force_announce else "opentv-cec.service"
        return _line({"event": "cec_bootstrap", "ok": False, "error": "run_via_systemd",
                      "note": "sudo systemctl start " + unit}, 2)
    cfg = config.Config.load(a.env)
    if not cfg.cec_bootstrap:
        return _line({"event": "cec_bootstrap", "ok": True, "result": "disabled"})
    res = cecboot.bootstrap(a.root, state_dir=a.state_dir, keymap=cfg.cec_keymap, force_announce=a.force_announce,
                            boot_announce=cfg.cec_boot_announce)
    code = 0 if res["ok"] else (CEC_BUSY_EXIT if res.get("result") == "busy" else 1)
    return _line(dict(res, event="cec_bootstrap"), code)


def cmd_cec_return_monitor(a):
    """(opentv-cec-return.service, compte opentv) reprise de la télécommande après une application native Samsung :
    moniteur CEC passif ; annonce sûre une fois, seulement après la séquence exacte émise par la TV vers nous."""
    if os.geteuid() == 0:   # root n'écrit jamais dans /run/opentv-cec et n'a pas le bac à sable de l'unité
        return _line({"event": "cec_return", "ok": False, "error": "run_via_systemd",
                      "note": "sudo systemctl start opentv-cec-return.service"}, 2)
    cfg = config.Config.load(a.env)
    if not (cfg.cec_bootstrap and cfg.cec_return_recovery):
        return _line({"event": "cec_return", "ok": True, "result": "disabled"})
    return cecreturn.run(cecreturn.Monitor(a.root, state_dir=a.state_dir, keepalive=cfg.cec_return_keepalive))


def cmd_cec_follower(a):
    """(opentv-cec-follower.service, compte opentv) suiveur CEC exclusif minimal : répond seulement aux demandes de la
    TV (puissance « on », <Active Source> sur <Set Stream Path> exact, FEATURE_ABORT) ; jamais de réveil ni de périodique."""
    if os.geteuid() == 0:   # root n'a pas le bac à sable de l'unité et n'écrit jamais dans /run/opentv-cec
        return _line({"event": "cec_follower", "ok": False, "error": "run_via_systemd",
                      "note": "sudo systemctl start opentv-cec-follower.service"}, 2)
    cfg = config.Config.load(a.env)
    if not (cfg.cec_bootstrap and cfg.cec_follower != "off"):
        return _line({"event": "cec_follower", "ok": True, "result": "disabled"})
    return cecfollower.run(cecfollower.build(a.root, state_dir=a.state_dir, canary=cfg.cec_follower == "canary"))


def _uids(*users):
    import pwd
    out = {0}
    for u in users:
        try:
            out.add(pwd.getpwnam(u).pw_uid)
        except KeyError:
            log("player_user_missing", user=u)
    return out


def cmd_player_daemon(a):
    """Contrôleur du lecteur (opentv-kiosk, SANS groupe input) : socket réservé au service OpenTV et à root ;
    touches de fermeture reçues de l'aide opentv-player-keys (UID vérifié) ; porte de promotion relue à chaque open."""
    from . import playerd, promotion
    from .playerkeys import ping as keys_ping
    cfg = config.Config.load(a.env)
    uids = _uids(cfg.service_user)
    keys_uids = _uids(cfg.player_keys_user)
    output = cfg.raw.get("OPENTV_HDMI_OUTPUT") or "HDMI-A-1"
    card = "vc4hdmi1" if output == "HDMI-A-2" else "vc4hdmi0"
    stop = threading.Event()
    for s in (signal.SIGTERM, signal.SIGINT):
        signal.signal(s, lambda *_: stop.set())
    playerd.serve(cfg.player_socket, allowed_uids=sorted(uids), log=log, stop=stop,
                  run_dir=os.path.dirname(cfg.player_socket), alsa_card=card,
                  # OPENTV_KIOSK_HDMI_AUDIO=1 seulement : attente bornée de la PCM HDMI tenue par le kiosque (sinon 0)
                  audio_handoff_s=cfg.player_audio_handoff_s,
                  # Le namespace du lecteur monte sa politique Chromium sur /etc/chromium/policies/managed :
                  # il ne voit donc volontairement pas les mêmes octets que le manifeste à ce chemin. Le service
                  # OpenTV et la CLI vérifient chaque fichier ; le contrôleur indépendant compare le témoin root au
                  # hash du manifeste root (une mise à jour change ce hash), sans revalider les chemins masqués.
                  # promotion, essai HDMI actif ou opt-in propriétaire (promotion.OPEN), même calcul que le service
                  gate=lambda: promotion.gate_for(cfg, verify_files=False)["gate"] in promotion.OPEN,
                  keys_ok=lambda: keys_ping(cfg.player_keys_socket, server_uids=keys_uids),
                  keys_kw={"path": cfg.player_keys_socket, "server_uids": keys_uids})
    return 0


def cmd_player_keys(a):
    """Aide des touches (opentv-keys + groupe input par l'unité) : abonnés = contrôleur du lecteur et root."""
    from . import playerkeys
    cfg = config.Config.load(a.env)
    stop = threading.Event()
    for s in (signal.SIGTERM, signal.SIGINT):
        signal.signal(s, lambda *_: stop.set())
    playerkeys.serve(cfg.player_keys_socket, allowed_uids=sorted(_uids(cfg.player_user)), log=log, stop=stop)
    return 0


def _uid_of(user):
    import pwd
    try:
        return pwd.getpwnam(user).pw_uid
    except KeyError:
        return None


def cmd_x_escape_helper(a):
    """(opentv-x-escape.service, opentv-keys + groupe input par l'unité) : KEY_EXIT des périphériques vc4-hdmi lu
    SEULEMENT pendant que le témoin « X ouvert » d'opentv.service existe ; demande root bornée (xescape)."""
    from . import xescape
    cfg = config.Config.load(a.env)
    uid = _uid_of(cfg.service_user)
    if uid is None:   # compte du service absent : aucun témoin digne de confiance, jamais armé
        log("x_escape_no_service_user")
    stop = threading.Event()
    for s in (signal.SIGTERM, signal.SIGINT):
        signal.signal(s, lambda *_: stop.set())
    h = xescape.Helper(cfg.run_dir, xescape.REQUEST_DIR, uid if uid is not None else -1, log=log, back=cfg.x_back)
    log("x_escape_ready")
    try:   # compteurs canari en mémoire, lecture root seule ; une panne ici n'empêche jamais KEY_EXIT
        nav = xescape.NavServer(xescape.REQUEST_DIR, h.nav_view).start()
    except OSError:
        nav = None
        log("x_escape_nav_unavailable")
    try:
        h.run(stop)
    finally:
        if nav is not None:
            nav.stop()
    return 0


def cmd_x_escape_action(a):
    """(root, opentv-x-escape-action.service) : demande de l'aide vérifiée et retirée ; témoin revérifié ; au plus une
    relance de opentv-kiosk.service (retour à /tv) par intervalle borné."""
    from . import xescape
    cfg = config.Config.load(a.env)
    keys, svc = _uid_of(cfg.player_keys_user), _uid_of(cfg.service_user)
    if keys is None or svc is None:
        return _out({"ok": False, "action": "refused", "reason": "accounts"}, 0)
    rep = xescape.run_action(xescape.REQUEST_DIR, cfg.run_dir, xescape.STAMP_DIR, keys_uid=keys, service_uid=svc,
                             log=log)
    return _out(rep, 0)


def cmd_poweroff_action(a):
    """(root, opentv-poweroff.service, sans capacité) Réglages « Éteindre la boîte » : demande du service réclamée,
    vérifiée (dossier, propriétaire, schéma, MÊME démarrage, âge borné) et toujours retirée. Sortie 0 SEULEMENT pour
    une demande valide : systemd lance alors poweroff.target (OnSuccess= de l'unité). Aucune commande exécutée ici.
    Sorties : 0 arrêt, 1 rien à faire (aucune demande, retirée par le service), 2 refus."""
    import pwd
    from . import bootid, poweroff
    cfg = config.Config.load(a.env)
    try:
        pw = pwd.getpwnam(cfg.service_user)
    except KeyError:
        return _out({"action": "refused", "reason": "accounts"}, 2)
    rep = poweroff.run_action(cfg.poweroff_dir, pw.pw_uid, pw.pw_gid, bootid.read(a.proc_root), poweroff.boottime(),
                              uninstalling=cfg.uninstalling_marker, enabled=cfg.poweroff, log=log)
    return _out(rep, {"poweroff": 0, "none": 1, "withdrawn": 1}.get(rep["action"], 2))


def cmd_x_probe(a, timeout=3.0):
    """Lecture opérateur de la sonde canari X (root, xstatus) : écoute TCP du service vérifiée (compte du service),
    GET xprobe.STATUS_PATH (le service vérifie lui-même l'UID du pair : root), réponse revalidée sur un schéma FERMÉ
    (sinon refus, rien recopié) + `evdev` : compteurs move/ok EN MÉMOIRE de l'aide x-escape (socket Unix, UID du
    serveur vérifié = opentv-keys). Rien n'est écrit ni journalisé."""
    from . import xstatus
    cfg = config.Config.load(a.env)
    rc, out = xstatus.operator_view(cfg.tv_port, _uid_of(cfg.service_user), _uid_of(cfg.player_keys_user),
                                    timeout=timeout)
    return _out(out, rc)


def _close_player(cfg, reason):
    """Séance en cours fermée côté contrôleur -> True/False ; None si le contrôleur est arrêté (aucune séance)."""
    from .playerclient import PlayerClient, PlayerUnavailable
    try:
        r = PlayerClient(cfg.player_socket).call({"op": "close_all", "reason": reason}, timeout=12)
        return bool(r.get("ok")) and r.get("gone") is not False
    except PlayerUnavailable:
        return None


def _playback_view(cfg, src=None):
    from . import promotion
    st = promotion.gate_for(cfg)
    out = {"ok": True, "promotion": st["promotion"], "trial": st["trial"], "owner": st["owner"], "gate": st["gate"],
           "field_validated": st["promotion"] == "promoted", "owner_opt_in": st["owner"] == "active",
           "hdmi_audio": cfg.kiosk_hdmi_audio}
    exp = promotion.trial_expires(cfg.playback_trial) if st["trial"] not in ("missing", "unsafe", "invalid") else None
    if exp is not None:
        out["trial_expires_at"] = exp
    if src is not None:
        out.update(source=src, available=st["gate"] in promotion.OPEN and src == "ok")
    return out


def _owner_action(a, cfg, hdmi):
    """owner-enable | owner-carry | owner-disable (root) : opt-in du propriétaire, jamais une validation terrain."""
    from . import promotion
    if a.action == "owner-disable":
        removed = promotion.remove(cfg.playback_owner)
        closed = None
        if promotion.gate_for(cfg)["gate"] not in promotion.OPEN:   # séance éventuelle fermée tout de suite
            closed = _close_player(cfg, "owner_disabled")
        log("playback_owner_disabled", removed=removed, closed=closed)
        return _out(dict(_playback_view(cfg), removed=removed, session_closed=closed))
    if a.action == "owner-enable" and not a.accept_unvalidated:
        return _out({"ok": False, "error": "owner_ack_required",
                     "hint": "décision du propriétaire : Regarder gardé SANS validation terrain (field_validated "
                             "false) ; ajouter --accept-unvalidated"}, 2)
    fn = promotion.owner_write if a.action == "owner-enable" else promotion.owner_carry
    try:
        doc, wrote = fn(cfg.playback_owner, cfg.playback_marker, manifest=cfg.install_manifest, hdmi_audio=hdmi,
                        uid=0, gid=0)
    except promotion.OwnerRefused as e:
        out = {"ok": False, "error": str(e)[:32], "owner": promotion.gate_for(cfg)["owner"]}
        if e.changed:
            out.update(player_changed=e.changed, hint="fichiers du lecteur modifiés : nouvelle décision explicite "
                                                      "(owner-enable --accept-unvalidated) ou validation terrain")
        return _out(out, 1)
    log("playback_owner_" + ("enabled" if a.action == "owner-enable" else "carried"), written=wrote,
        carried_from=doc["carried_from"])
    return _out(dict(_playback_view(cfg), written=wrote, carried_from=doc["carried_from"]))


def cmd_playback(a):
    """Porte de production de « Regarder » : status (lecture seule), promote (root, après validation terrain), demote
    (root : témoins retirés PUIS séance en cours fermée côté contrôleur), trial (root : essai terrain HDMI borné,
    field_validated false, sur une vraie promotion antérieure), trial-end (root : retire l'essai seul, la promotion
    antérieure reste intacte pour un rollback), owner-enable / owner-carry / owner-disable (root : opt-in du
    propriétaire sans échéance, field_validated false, sur une vraie promotion antérieure ; voir promotion.py).
    Témoins et manifeste : root seulement."""
    from . import promotion
    from . import source as sourcemod
    cfg = config.Config.load(a.env)
    if a.action == "status":
        src = sourcemod.SourceConfig.load(cfg.source_file, uid_ok=(0, os.geteuid())).status
        return _out(_playback_view(cfg, src))
    if os.geteuid() != 0:
        return _out({"ok": False, "error": "root_required"}, 2)
    # opt-in HDMI exigé dans le FICHIER de configuration des unités (jamais seulement dans l'environnement de la CLI)
    hdmi = cfg.kiosk_hdmi_audio and config.read_env_file(a.env).get("OPENTV_KIOSK_HDMI_AUDIO") == "1"
    if a.action.startswith("owner-"):
        return _owner_action(a, cfg, hdmi)
    if a.action == "trial":
        try:
            doc = promotion.trial_write(cfg.playback_trial, cfg.playback_marker, manifest=cfg.install_manifest,
                                        hours=a.hours, hdmi_audio=hdmi, uid=0, gid=0)
        except ValueError as e:
            return _out({"ok": False, "error": str(e)[:32], "trial": promotion.gate_for(cfg)["trial"]}, 1)
        log("playback_trial_started", hours=a.hours)
        return _out(dict(_playback_view(cfg), trial_expires_at=doc["expires"]))
    if a.action == "trial-end":
        removed = promotion.remove(cfg.playback_trial)
        closed = None
        if promotion.gate_for(cfg)["gate"] not in promotion.OPEN:   # séance d'essai éventuelle fermée tout de suite
            closed = _close_player(cfg, "trial_ended")
        log("playback_trial_ended", removed=removed, closed=closed)
        return _out(dict(_playback_view(cfg), removed=removed, session_closed=closed))
    if a.action == "promote":
        if not a.field_validated:
            return _out({"ok": False, "error": "field_validation_required",
                         "hint": "Regarder -> lecture visible -> Retour même carte, validé sur la TV réelle"}, 2)
        st = promotion.gate_for(cfg)
        if hdmi and st["trial"] != "active":   # promotion HDMI : seulement après un essai actif sur CETTE livraison
            return _out({"ok": False, "error": "field_trial_required", "trial": st["trial"],
                         "hint": "sudo /opt/opentv/bin/opentv-pi playback trial --hours N, puis le test HDMI réel"}, 1)
        try:
            promotion.write(cfg.playback_marker, manifest=cfg.install_manifest, uid=0, gid=0, hdmi_audio=hdmi)
        except ValueError:   # livraison installée non vérifiable (manifeste absent/modifié) : jamais de promotion
            return _out({"ok": False, "error": "delivery_unverified",
                         "hint": "sudo /opt/opentv/bin/opentv-pi manifest verify"}, 1)
        promotion.remove(cfg.playback_trial)   # essai consommé (déjà caduc : son témoin de base vient de changer)
        log("playback_promoted", hdmi_audio=hdmi, after_trial=st["trial"] == "active")
        return _out(_playback_view(cfg))
    removed = promotion.remove(cfg.playback_marker)
    trial_removed = promotion.remove(cfg.playback_trial)
    owner_removed = promotion.remove(cfg.playback_owner)
    closed = _close_player(cfg, "demoted")   # le contrôleur et le service relisent aussi la porte
    log("playback_demoted", removed=removed, trial_removed=trial_removed, owner_removed=owner_removed, closed=closed)
    return _out(dict(_playback_view(cfg), removed=removed, trial_removed=trial_removed, owner_removed=owner_removed,
                     session_closed=closed))


CATALOGUE_UNIT_TIMEOUT_S = 330   # > TimeoutStartSec=300 de opentv-catalogue-refresh.service (oneshot attendu)
RATINGS_UNIT_TIMEOUT_S = 390     # > TimeoutStartSec=360 de opentv-catalogue-ratings.service (oneshot attendu)
RATINGS_CRED_CAP = 4096
# rollback/resume sous root : action FIXE déléguée au compte du service (jamais exécutée en root : les fichiers du
# compte opentv ne doivent jamais devenir root:root), argv sans shell, environnement minimal, durée bornée
RUNUSER = "/usr/sbin/runuser"
OPENTV_PI = "/opt/opentv/bin/opentv-pi"
CATALOGUE_DELEGATE_TIMEOUT_S = 120
CATALOGUE_DELEGATED = ("rollback", "resume")
CATALOGUE_HELD_NOTE = ("Rafraîchissement suspendu depuis un retour arrière : "
                       "sudo /opt/opentv/bin/opentv-pi catalogue resume pour le reprendre.")


def _unit_exit_status(unit):
    """ExecMainStatus entier de l'unité (argv fixe, borné) ; None si illisible. Aucune sortie brute rapportée."""
    rc, out = nethelper.default_runner(["systemctl", "show", "--property=ExecMainStatus", "--value", unit],
                                       CEC_STATUS_TIMEOUT_S)
    v = (out or "").strip()
    return int(v) if rc == 0 and v.isdigit() and len(v) <= 3 else None


def _catalogue_delegate(cfg, env, action):
    """root -> `runuser -u <compte du service> -- python3 -I opentv-pi --env <env> catalogue <action>`.

    Seules les actions de CATALOGUE_DELEGATED ; compte refusé s'il est root ou inconnu ; sortie relue comme une ligne
    JSON puis filtrée par la liste blanche du statut (codes, nombres) — jamais de sortie brute relayée."""
    import pwd
    from . import catalogue
    if action not in CATALOGUE_DELEGATED:
        raise ValueError(action)
    try:
        uid = pwd.getpwnam(cfg.service_user).pw_uid
    except KeyError:
        return _out({"ok": False, "error": "service_user_missing"}, 1)
    if uid == 0:
        return _out({"ok": False, "error": "service_user_is_root"}, 2)
    if not (isinstance(env, str) and os.path.isabs(env) and len(env) <= 1024 and env.isprintable()):
        return _out({"ok": False, "error": "env_path_invalid"}, 2)
    argv = [RUNUSER, "-u", cfg.service_user, "--", "/usr/bin/python3", "-I", OPENTV_PI, "--env", env, "catalogue",
            action]
    rc, out = nethelper.default_runner(argv, CATALOGUE_DELEGATE_TIMEOUT_S)
    last = None
    for line in reversed((out or "").splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                last = json.loads(line)
            except ValueError:
                last = None
            break
    res = catalogue._status_clean(last) if isinstance(last, dict) else {}
    if rc in (0, 1, catalogue.BUSY_EXIT) and "result" in res:
        rep = dict(res, ok=bool(res.get("ok")), delegated_to=cfg.service_user)
        return _out(rep, 0 if rep["ok"] else (catalogue.BUSY_EXIT if res["result"] == "busy" else 1))
    return _out({"ok": False, "error": "delegate_failed", "exit": rc if isinstance(rc, int) else None}, 1)


def cmd_catalogue(a):
    """Catalogue accepté : status (lecture seule, sans hôte ni titre) ; refresh = un passage du rafraîchissement
    quotidien ; rollback = retour validé à catalogue.json.prev ET suspension du rafraîchissement ; resume = reprise.

    Sous root, rien n'est jamais écrit en root : refresh démarre l'unité bac à sable opentv-catalogue-refresh.service
    puis relit le statut qu'elle a écrit ; rollback/resume délèguent l'action fixe au compte du service (runuser).
    Sous le compte du service (l'unité, ou la délégation) : passage direct, une ligne JSON, code 0 / 1 / 75."""
    from . import catalogue, ratings
    cfg = config.Config.load(a.env)
    if a.action == "status":
        rep = catalogue.status(cfg)
        rep["ratings"] = ratings.status(cfg)
        return _out(rep, 0 if rep["ok"] else 1)
    if a.action == "ratings-credential":
        return _ratings_credential(cfg)
    if a.action in ("ratings", "ratings-retry"):
        return _catalogue_ratings(cfg, retry=a.action == "ratings-retry")
    if os.geteuid() == 0:
        if a.action in CATALOGUE_DELEGATED:
            return _catalogue_delegate(cfg, a.env, a.action)
        before = catalogue.last_finished(cfg)
        rc, _ = nethelper.default_runner(["systemctl", "start", catalogue.UNIT], CATALOGUE_UNIT_TIMEOUT_S)
        rep = catalogue.status(cfg)
        last = rep.get("refresh") or {}
        if last.get("finished_at") is not None and last.get("finished_at") != before:
            out = {"ok": bool(last.get("ok")), "unit": catalogue.UNIT, "refresh": last,
                   "catalogue": rep.get("catalogue"), "hold": rep.get("hold")}
            if last.get("result") in ("held", "hold_unsafe"):
                out["note"] = CATALOGUE_HELD_NOTE
            return _out(out, 0 if last.get("ok") else 1)
        if _unit_exit_status(catalogue.UNIT) == catalogue.BUSY_EXIT:
            return _out({"ok": False, "unit": catalogue.UNIT, "result": "busy",
                         "note": "Un passage était déjà en cours : réessayer dans quelques minutes."},
                        catalogue.BUSY_EXIT)
        return _out({"ok": False, "unit": catalogue.UNIT, "result": "not_run", "service_ok": rc == 0,
                     "note": "journalctl -u %s -n 20 --no-pager (source.env absent : unité sautée)"
                             % catalogue.UNIT}, 1)
    res = catalogue.run(cfg, a.action, log=log)
    code = 0 if res["ok"] else (catalogue.BUSY_EXIT if res["result"] == "busy" else 1)
    return _line(dict(res, event="catalogue_" + a.action), code)


def _catalogue_ratings(cfg, retry=False):
    """Notes TMDb : sous root, démarre l'unité bac à sable (jamais exécuté en root) puis relit son statut ; sous le
    compte du service (l'unité) : passage direct, une ligne JSON, code 0 / 1 / 75. retry : passage de reprise
    (seulement après un échec transitoire, délai croissant, nombre borné)."""
    from . import ratings
    unit = ratings.RETRY_UNIT if retry else ratings.UNIT
    if os.geteuid() == 0:
        before = ratings.last_finished(cfg)
        rc, _ = nethelper.default_runner(["systemctl", "start", unit], RATINGS_UNIT_TIMEOUT_S)
        st = ratings.status(cfg)
        last = st.get("last") or {}
        base = {"unit": unit, "coverage": st.get("coverage"), "credential": st.get("credential"),
                "retry": st.get("retry")}
        if last.get("finished_at") is not None and last.get("finished_at") != before:
            if last.get("result") == "busy":
                return _out(dict(base, ok=False, result="busy", ratings=last,
                                 note="Un passage du catalogue tenait le verrou : reprise automatique dans l'heure "
                                      "(opentv-catalogue-ratings-retry.timer), ou réessayer plus tard."),
                            ratings.BUSY_EXIT)
            return _out(dict(base, ok=bool(last.get("ok")), ratings=last), 0 if last.get("ok") else 1)
        if rc == 124:
            # systemctl start dépasse RATINGS_UNIT_TIMEOUT_S (> TimeoutStartSec) : l'unité est peut-être encore en
            # cours (file d'attente, arrêt en cours) — jamais présenté comme un échec du passage ni comme un succès
            return _out(dict(base, ok=False, result="timeout",
                             note="systemctl status %s ; journalctl -u %s -n 20 --no-pager" % (unit, unit)), 1)
        status = _unit_exit_status(unit)
        if status == ratings.BUSY_EXIT:
            return _out(dict(base, ok=False, result="busy",
                             note="Un passage du catalogue était en cours : réessayer dans quelques minutes."),
                        ratings.BUSY_EXIT)
        if retry and rc == 0 and status == 0:
            # reprise sans passage (aucun échec transitoire, délai non écoulé ou plafond atteint) : statut intact
            return _out(dict(base, ok=True, result=(st.get("retry") or {}).get("state", "retry_not_needed")), 0)
        return _out(dict(base, ok=False, result="not_run", service_ok=rc == 0,
                         note="journalctl -u %s -n 20 --no-pager" % unit), 1)
    res = ratings.run(cfg, log=log, retry=retry)
    code = 0 if res["ok"] else (ratings.BUSY_EXIT if res["result"] == "busy" else 1)
    return _line(dict(res, event="catalogue_ratings_retry" if retry else "catalogue_ratings"), code)


def _ratings_credential(cfg):
    """(root) Dépose le jeton TMDb lu sur l'entrée standard (sans écho sur un terminal) dans
    /etc/opentv/tmdb/token, root:<groupe PRIVÉ du service> 0640. Refusé si le groupe a d'autres membres ou si une
    unité du compte tourne sans le masque du dossier. Rien n'est jamais affiché ni journalisé : type (v4/v3) et état."""
    from . import ratings
    if os.geteuid() != 0:
        return _out({"ok": False, "error": "root_required"}, 2)
    try:
        gid = ratings.service_gid(cfg)
    except ratings.Refused as e:
        return _out({"ok": False, "error": e.code,
                     "note": "Le groupe %s doit être privé (aucun autre membre)." % cfg.service_user}, 2)
    if sys.stdin is None:
        return _out({"ok": False, "error": "stdin_required"}, 2)
    if sys.stdin.isatty():
        import getpass
        value = getpass.getpass("Jeton TMDb (lecture v4, ou clé v3) : ")
    else:
        value = sys.stdin.readline(RATINGS_CRED_CAP + 1)
    try:
        if len(value) > RATINGS_CRED_CAP:
            return _out({"ok": False, "error": "credential_bad_format"}, 2)
        kind = ratings.write_credential(cfg, value, gid, nethelper.default_runner)
    except ValueError:
        return _out({"ok": False, "error": "credential_bad_format"}, 2)
    except ratings.Exposed as e:
        return _out({"ok": False, "error": "credential_exposed", "units": e.units,
                     "note": "Unités démarrées sans le masque de %s : sudo systemctl restart %s, puis recommencer."
                             % (cfg.tmdb_dir, " ".join(e.units))}, 1)
    except ratings.Refused as e:
        rep = {"ok": False, "error": e.code}
        if e.why:
            rep["why"] = e.why
        return _out(rep, 1)
    except OSError:
        return _out({"ok": False, "error": "credential_write_failed",
                     "note": "%s doit être root:root 0755 et %s root:%s 0750" % (
                         os.path.dirname(cfg.tmdb_dir), cfg.tmdb_dir, cfg.service_user)}, 1)
    finally:
        value = None
    return _out({"ok": True, "kind": kind, "credential": ratings.credential_state(cfg),
                 "note": "Notes appliquées au prochain rafraîchissement, ou maintenant : "
                         "sudo /opt/opentv/bin/opentv-pi catalogue ratings"})


def cmd_muse(a):
    from . import museadmin
    return museadmin.main(a)


def cmd_muse_setup_helper(a):
    """(root, opentv-muse-setup.service) Connexion de Muse depuis la TV : jobs du service, champs fixes seulement."""
    from . import musehelper
    return musehelper.main(config.Config.load(a.env))


def cmd_manifest(a):
    rep = health.verify_manifest(a.root)
    return _out(rep, 0 if rep["ok"] else 1)


def cmd_x_account(a):
    """Compte X de la tuile X (mode compte) : état sans secret, ou budget API du propriétaire (à lancer en opentv)."""
    from . import xaccountlink
    cfg = config.Config.load(a.env)   # opentv.env (root 0640) illisible en opentv : défauts, sauf --config explicite
    if a.config is not None:   # chemin du fichier de configuration du propriétaire, jamais son contenu
        if not os.path.isabs(a.config):
            return _out({"ok": False, "error": "--config : chemin absolu exigé"}, 2)
        cfg.x_account_config = a.config
    rep, code = xaccountlink.cli(cfg, a.action, a.value)
    return _out(rep, code)


def cmd_dashboard(a):
    import pwd
    from . import dashboard
    try:
        if os.geteuid() == 0 or pwd.getpwuid(os.geteuid()).pw_name != "opentv":
            return _out({"ok": False, "error": "user_opentv_required"}, 2)
        cfg = config.Config.load(a.env)
        dashboard.publish(cfg.state_dir, sys.stdin.buffer.read(dashboard.CAP+1))
    except (OSError, KeyError, ValueError):
        return _out({"ok": False, "error": "dashboard_rejected"}, 2)
    return _out({"ok": True})


def build_parser():
    p = argparse.ArgumentParser(prog="opentv-pi", description="OpenTV Raspberry Pi 4 (%s)" % VERSION)
    p.add_argument("--env", default=config.ENV_FILE, help="fichier env (lu, jamais exécuté)")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("dashboard-publish", help="projection publique TV sur stdin, sous l’utilisateur opentv")
    sub.add_parser("serve", help="service principal (systemd)")
    pf = sub.add_parser("preflight", help="vérifie Pi 4 / Bookworm arm64 / KMS / DRM / NetworkManager / Cage / Chromium")
    pf.add_argument("--root", default="/")
    pf.add_argument("--assume-arch", choices=("arm64", "armhf", "amd64"))
    pf.add_argument("--assume-nm-active", action="store_true")
    pf.add_argument("--text", action="store_true", help="sortie lisible (une ligne par contrôle)")
    pf.add_argument("--stage", choices=preflight.STAGES, default="full",
                    help="hardware : avant apt (prepare-pi.sh) ; full : avant installation (install.sh)")
    he = sub.add_parser("health", help="santé : manifeste, unités, HTTP, réseau")
    he.add_argument("--root", default="/")
    he.add_argument("--no-http", action="store_true")
    nh = sub.add_parser("net-helper", help="(root) consomme les jobs réseau")
    nh.add_argument("--jobs")
    nh.add_argument("--results")
    nh.add_argument("--nm-dir")
    nh.add_argument("--owner-uid", type=int)
    nh.add_argument("--no-chown", action="store_true", help="tests sans root uniquement")
    gu = sub.add_parser("ap-guard", help="(root) arrête le Wi-Fi temporaire si service inactif ou budget dépassé")
    gu.add_argument("--force-stop", action="store_true", help="arrêt sans condition (désinstallation)")
    ag = sub.add_parser("agent", help="identités des agents locaux")
    ag.add_argument("action", choices=("issue", "list", "revoke"))
    ag.add_argument("--id")
    ag.add_argument("--scopes", help="read,feedback,display")
    ag.add_argument("--owner", help="(root) compte Linux qui lance l'agent : fichier client "
                                    "/etc/opentv/agents/agent-<id>-<uid>.json, root:<groupe> 0640")
    ag.add_argument("--out", help="sans privilège seulement (refusé sous root)")
    ag.add_argument("--force", action="store_true", help="dépasser la politique choisie au QR (sur la boîte)")
    st = sub.add_parser("setup", help="réafficher le QR de configuration")
    st.add_argument("action", choices=("reset",))
    ce = sub.add_parser("cec", help="état CEC lu, sans émission sauf --activate (adaptateurs, OpenTV, annonce de ce "
                                    "démarrage, touche OK)")
    ce.add_argument("--root", default="/")
    ce.add_argument("--activate", action="store_true",
                    help="(root) réactivation explicite : OpenTV redevient la source active (TV allumée seulement, "
                         "jamais de réveil) ; ok seulement si une annonce a réellement été transmise")
    cb = sub.add_parser("cec-bootstrap", help="déclare Playback « OpenTV » + touche OK, puis UNE annonce <Active "
                                              "Source> automatique par démarrage (fenêtre bornée, TV allumée "
                                              "seulement ; jamais de réveil ni de réannonce)")
    cb.add_argument("--root", default="/")
    cb.add_argument("--state-dir", default=cecboot.STATE_DIR)
    cb.add_argument("--force-announce", action="store_true",
                    help="(opentv-cec-announce.service, via `opentv-pi cec --activate`) réactivation explicite, "
                         "ignore le témoin de démarrage ; TV déjà allumée seulement : <Active Source> + <Menu Status>, "
                         "jamais <Image View On> ni réveil — la TV passe sur l'entrée OpenTV")
    cb.add_argument("--release", action="store_true", help="(root) retour arrière : efface la configuration OpenTV")
    cr = sub.add_parser("cec-return-monitor", help="(opentv-cec-return.service) reprise de la télécommande après le "
                                                   "retour de la TV depuis une application native : moniteur passif, "
                                                   "annonce sûre seulement après la séquence exacte de la TV")
    cr.add_argument("--root", default="/")
    cr.add_argument("--state-dir", default=cecboot.STATE_DIR)
    cf = sub.add_parser("cec-follower", help="(opentv-cec-follower.service) suiveur CEC exclusif minimal : répond "
                                             "seulement aux demandes de la TV, jamais de réveil ni d'émission "
                                             "périodique")
    cf.add_argument("--root", default="/")
    cf.add_argument("--state-dir", default=cecboot.STATE_DIR)
    pd = sub.add_parser("player-daemon", help="(opentv-kiosk) contrôleur du lecteur « Regarder » (systemd)")
    pd.add_argument("--env", default=config.ENV_FILE)
    pk = sub.add_parser("player-keys", help="(opentv-keys) aide des touches de fermeture du lecteur (systemd)")
    pk.add_argument("--env", default=config.ENV_FILE)
    sub.add_parser("x-escape-helper", help="(opentv-keys) X TV : touche Retour Samsung (KEY_EXIT) -> /tv quand X est "
                   "ouvert (systemd)")
    sub.add_parser("x-escape-action", help="(root) X TV : relance bornée du kiosque sur demande vérifiée (systemd)")
    po = sub.add_parser("poweroff-action", help="(root, opentv-poweroff.service) Réglages « Éteindre la boîte » : "
                                                "demande confirmée à la TV vérifiée ; sortie 0 => systemd éteint")
    po.add_argument("--proc-root", default="/proc", help=argparse.SUPPRESS)   # racine de test (boot_id)
    sub.add_parser("x-probe", help="(root) X TV canari : dernière sonde de l'extension sur /tv et x.com (battement, "
                                   "mode, compteurs de touches par classe ; mémoire du service, TTL court)")
    pb = sub.add_parser("playback", help="porte de production de « Regarder » : status | promote | demote | trial | "
                                         "trial-end (essai terrain HDMI borné, jamais une promotion) | owner-enable "
                                         "| owner-carry | owner-disable (opt-in du propriétaire sans échéance, "
                                         "jamais une validation terrain)")
    pb.add_argument("action", choices=("status", "promote", "demote", "trial", "trial-end", "owner-enable",
                                       "owner-carry", "owner-disable"))
    pb.add_argument("--field-validated", action="store_true",
                    help="(promote) confirme la validation HDMI réelle Regarder -> lecture -> Retour même carte")
    pb.add_argument("--accept-unvalidated", action="store_true",
                    help="(owner-enable) décision du propriétaire : garder Regarder sans validation terrain")
    pb.add_argument("--hours", type=int, default=None,
                    help="(trial) durée de l'essai, 1 à 24 h, obligatoire ; refus sans vraie promotion antérieure")
    pb.add_argument("--env", default=config.ENV_FILE)
    ca = sub.add_parser("catalogue", help="catalogue accepté : status | refresh (rafraîchissement quotidien, source "
                                          "approuvée) | rollback (catalogue.json.prev validé + suspension) | resume "
                                          "(reprise du rafraîchissement) | ratings (notes TMDb, aussi après chaque "
                                          "rafraîchissement réussi) | ratings-retry (reprise bornée après un échec "
                                          "transitoire) | ratings-credential (root : jeton TMDb lu sur l'entrée "
                                          "standard, jamais affiché)")
    ca.add_argument("action", choices=("status", "refresh", "rollback", "resume", "ratings", "ratings-retry",
                                       "ratings-credential"))
    ca.add_argument("--env", default=argparse.SUPPRESS, help="fichier env (défaut : celui de opentv-pi --env)")
    mu = sub.add_parser("muse", help="pont Muse (SDK officiel = transport ; commandes OpenTV typées : lecture, goûts, "
                                     "message, pilotage) : status | authorize-control (root, --yes : Alex autorise "
                                     "Muse à piloter OpenTV) | revoke-control (root) | pair (root, humain : jeton SDK "
                                     "masqué + app Muse) | unpair (root) | prepare-bluetooth (root : compatibilité "
                                     "BlueZ du SDK, réversible) | restore-bluetooth (uninstall.sh)")
    mu.add_argument("action", choices=("status", "authorize-control", "revoke-control", "pair", "unpair",
                                       "prepare-bluetooth", "restore-bluetooth"))
    mu.add_argument("--yes", action="store_true",
                    help="(authorize-control) confirmation explicite d'Alex ; sans elle, plan affiché, rien écrit")
    mu.add_argument("--token-stdin", action="store_true",
                    help="(pair) lire le jeton SDK sur stdin (une ligne) au lieu d'une saisie masquée ; jamais en argument")
    mu.add_argument("--replace-token", action="store_true", help="(pair) remplacer le jeton SDK enregistré")
    mu.add_argument("--force", action="store_true", help="(pair) nouvel appariement même si déjà apparié")
    mu.add_argument("--forget-token", action="store_true", help="(unpair) effacer aussi le jeton SDK")
    mu.add_argument("--replace-identity", action="store_true",
                    help="(pair) remplacer une identité muse-device existante non émise par muse pair (la révoque)")
    mu.add_argument("--replace-mtu", action="store_true",
                    help="(prepare-bluetooth) remplacer un ExchangeMTU local > 256 (ligne d'origine notée et rendue)")
    mu.add_argument("--no-restart", action="store_true", help="(prepare-bluetooth) ne pas redémarrer bluetooth")
    mu.add_argument("--dry-run", action="store_true", help="(prepare/restore-bluetooth) plan seul, rien écrit")
    mu.add_argument("--root", default="/", help=argparse.SUPPRESS)          # racines de test / install.sh
    mu.add_argument("--installer", action="store_true", help=argparse.SUPPRESS)   # install.sh (transaction)
    mu.add_argument("--backup-dir", default=None, help=argparse.SUPPRESS)       # install.sh : sauvegardes $BK
    mu.add_argument("--env", default=argparse.SUPPRESS, help="fichier env (défaut : celui de opentv-pi --env)")
    sub.add_parser("muse-setup-helper", help="(root, opentv-muse-setup.service) connexion de Muse depuis la TV : "
                                             "consomme les jobs pair|cancel|unpair du service (champs fixes)")
    xa = sub.add_parser("x-account", help="compte X de la tuile X : status | budget N|off (sudo -u opentv)")
    xa.add_argument("action", choices=("status", "budget"))
    xa.add_argument("value", nargs="?", help="budget : requêtes API par jour UTC (1..1000) ou off")
    xa.add_argument("--config", default=None, help="x-account.json hors défaut (= OPENTV_X_ACCOUNT_CONFIG du service)")
    ma = sub.add_parser("manifest", help="vérifie le manifeste SHA-256")
    ma.add_argument("action", choices=("verify",))
    ma.add_argument("--root", default="/")
    return p


def main(argv):
    a = build_parser().parse_args(argv)
    if a.cmd == "agent" and a.action in ("issue", "revoke") and not a.id:
        return _out({"ok": False, "error": "id_required"}, 2)
    return {"dashboard-publish": cmd_dashboard, "serve": cmd_serve, "player-daemon": cmd_player_daemon, "player-keys": cmd_player_keys,
            "x-escape-helper": cmd_x_escape_helper, "x-escape-action": cmd_x_escape_action, "x-probe": cmd_x_probe,
            "poweroff-action": cmd_poweroff_action,
            "playback": cmd_playback, "preflight": cmd_preflight, "health": cmd_health, "net-helper": cmd_net_helper,
            "ap-guard": cmd_ap_guard, "agent": cmd_agent, "setup": cmd_setup, "cec": cmd_cec,
            "cec-bootstrap": cmd_cec_bootstrap, "cec-return-monitor": cmd_cec_return_monitor,
            "cec-follower": cmd_cec_follower,
            "catalogue": cmd_catalogue, "manifest": cmd_manifest,
            "muse": cmd_muse, "muse-setup-helper": cmd_muse_setup_helper, "x-account": cmd_x_account}[a.cmd](a)
