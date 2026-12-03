#!/usr/bin/env python3
"""Restitution de la sortie audio HDMI à la sortie du client X vers « Regarder » (stdlib seulement, Python >= 3.9).

Problème mesuré (Pi salon, Chromium 156, rapport audio-route-0729) : la PCM vc4hdmi est exclusive (une seule
sous-voie, pas de dmix). Quand le Chromium du kiosque a joué du son sur HDMI, il garde la PCM ~5 s après avoir quitté
la page et ~14,5 s après pause/sourdine sur place ; un lecteur « Regarder » qui ouvre HDMI dans cette fenêtre reçoit
EBUSY et joue EN SILENCE en affichant « lecture ».

Stratégie (deux moitiés, aucune ne change le routage ALSA du kiosque) :
 1. côté page : `media.exit({handoff:true})` (apps/x-tv/web/media.mjs) coupe, arrête et décharge les vidéos du
    client X dès la sortie, pour que Chromium ferme son flux audio au plus tôt ;
 2. côté lecteur (ce module) : AVANT d'ouvrir la sortie HDMI, attendre que TOUTES les sous-voies de lecture de la carte
    visée soient « closed » dans /proc/asound, avec une échéance BORNÉE (monotone, défaut 8 s, plafond 15 s), et
    rendre un verdict explicite au lieu d'un faux « lecture » :
      free         la carte est libre (temps d'attente rendu) ;
      busy         toujours tenue à l'échéance (pid + nom du processus propriétaire, lecture seule) ;
      unavailable  carte absente / nom incohérent / pas de sous-voie de lecture / connecteur HDMI absent, ambigu,
                   débranché ou désactivé — rendu tout de suite, jamais attendu.
Ce module ne tue, ne signale, n'ouvre ni ne modifie RIEN : aucune PCM ouverte, aucun mélangeur, volume, asoundrc,
drapeau Chromium ni service. Il lit seulement procfs/sysfs. L'appelant (lecteur) décide quoi afficher.

Interface :
  probe(card, connector=None, procfs=..., sysfs=...) -> {"state", "reason", "owners"}
  wait_free(card, deadline_s=8, poll_s=0.1, connector=None, ...) -> {"outcome", "reason", "waited_s", "owners"}
  acquire(open_fn, card, deadline_s=8, ...) : wait_free puis open_fn() ; EBUSY (course) = nouvel essai dans la même
      échéance -> {"outcome": "acquired", "handle", ...} | verdict de wait_free | {"outcome": "unavailable",
      "reason": "open_errno_<n>"}
CLI (une ligne JSON sur stdout) :
  hdmi_handoff.py probe --card vc4hdmi0 [--connector HDMI-A-1]
  hdmi_handoff.py wait  --card vc4hdmi0 [--connector HDMI-A-1] [--deadline 8] [--poll 0.1]
  codes de sortie : 0 free, 75 busy (EX_TEMPFAIL), 69 unavailable (EX_UNAVAILABLE), 64 usage.
"""
import argparse
import errno
import json
import os
import re
import sys
import time

DEADLINE_DEFAULT_S = 8.0     # > 5 s de rétention mesurée après navigation, + marge
DEADLINE_MAX_S = 15.0        # plafond dur (au-delà, mieux vaut l'annoncer que faire attendre l'utilisateur)
POLL_DEFAULT_S = 0.1
POLL_MIN_S, POLL_MAX_S = 0.02, 1.0
EX_OK, EX_USAGE, EX_UNAVAILABLE, EX_TEMPFAIL = 0, 64, 69, 75

CARD_RE = re.compile(r"^[A-Za-z0-9_]{1,32}$")
CONNECTOR_RE = re.compile(r"^HDMI-A-[0-9]{1,2}$")
CARDDIR_RE = re.compile(r"^card[0-9]{1,3}$")
SUB_RE = re.compile(r"^pcm[0-9]{1,3}p$")
SUBSTREAM_RE = re.compile(r"^sub[0-9]{1,3}$")
OWNER_RE = re.compile(r"^owner_pid\s*:\s*([0-9]{1,10})\s*$", re.M)


def _read(path, limit=4096):
    """Lecture bornée d'un petit fichier procfs/sysfs (texte), None si absent/illisible."""
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    except OSError:
        return None
    try:
        return os.read(fd, limit).decode("ascii", "replace")
    except OSError:
        return None
    finally:
        os.close(fd)


# <decide> — classification PURE des faits lus (aucune E/S)
def classify(card, connector):
    """card : {"present", "id_ok", "subs": [status_text, ...]} ; connector : None (non vérifié) ou
    {"count", "status", "enabled"}. -> {"state", "reason", "owners"}"""
    if connector is not None:
        if connector["count"] != 1:
            return {"state": "unavailable", "reason": "connector_count_%d" % connector["count"], "owners": []}
        st, en = connector.get("status") or "", connector.get("enabled") or ""
        if (st, en) != ("connected", "enabled"):
            return {"state": "unavailable", "reason": "connector_%s_%s" % (st or "unknown", en or "unknown"), "owners": []}
    if not card["present"]:
        return {"state": "unavailable", "reason": "card_missing", "owners": []}
    if not card["id_ok"]:
        return {"state": "unavailable", "reason": "card_id_mismatch", "owners": []}
    subs = card["subs"]
    if not subs:
        return {"state": "unavailable", "reason": "no_playback_substream", "owners": []}
    owners, unreadable = [], False
    for text in subs:
        if text is None:
            unreadable = True
            continue
        if text.strip() == "closed":
            continue
        m = OWNER_RE.search(text)
        owners.append(int(m.group(1)) if m else None)
    if owners:
        return {"state": "busy", "reason": "held", "owners": sorted({o for o in owners if o is not None})}
    if unreadable:   # échec fermé : une sous-voie illisible n'est jamais « libre »
        return {"state": "busy", "reason": "status_unreadable", "owners": []}
    return {"state": "free", "reason": "closed", "owners": []}
# </decide>


def read_card(card, procfs):
    link = None
    try:
        link = os.readlink(os.path.join(procfs, card))
    except OSError:
        pass
    if not link or not CARDDIR_RE.match(link):
        return {"present": False, "id_ok": False, "subs": []}
    cdir = os.path.join(procfs, link)
    cid = (_read(os.path.join(cdir, "id"), 64) or "").strip()
    subs = []
    try:
        pcms = sorted(n for n in os.listdir(cdir) if SUB_RE.match(n))
    except OSError:
        pcms = []
    for p in pcms:
        try:
            names = sorted(n for n in os.listdir(os.path.join(cdir, p)) if SUBSTREAM_RE.match(n))
        except OSError:
            names = []
        for s in names:
            subs.append(_read(os.path.join(cdir, p, s, "status")))
    return {"present": True, "id_ok": cid == card, "subs": subs}


def read_connector(connector, sysfs):
    rx = re.compile(r"^card[0-9]{1,3}-" + re.escape(connector) + r"$")
    try:
        hits = sorted(n for n in os.listdir(sysfs) if rx.match(n))
    except OSError:
        hits = []
    if len(hits) != 1:
        return {"count": len(hits), "status": None, "enabled": None}
    d = os.path.join(sysfs, hits[0])
    clean = lambda s: re.sub(r"[^a-z]", "", (s or "").strip())[:32]
    return {"count": 1, "status": clean(_read(os.path.join(d, "status"), 32)),
            "enabled": clean(_read(os.path.join(d, "enabled"), 32))}


def owner_comm(pid, proc="/proc"):
    """Nom court du processus propriétaire (lecture seule, borné) ; jamais sa ligne de commande ni son environnement."""
    if not isinstance(pid, int) or pid <= 0:
        return None
    s = _read(os.path.join(proc, str(pid), "comm"), 64)
    return re.sub(r"[^A-Za-z0-9_.:-]", "?", s.strip())[:32] if s else None


def probe(card, connector=None, procfs="/proc/asound", sysfs="/sys/class/drm"):
    if not CARD_RE.match(card or ""):
        raise ValueError("card")
    if connector is not None and not CONNECTOR_RE.match(connector):
        raise ValueError("connector")
    conn = read_connector(connector, sysfs) if connector is not None else None
    return classify(read_card(card, procfs), conn)


def _bounded(deadline_s, poll_s):
    d = DEADLINE_DEFAULT_S if deadline_s is None else float(deadline_s)
    p = POLL_DEFAULT_S if poll_s is None else float(poll_s)
    if not (d == d) or not (p == p):   # NaN
        raise ValueError("nan")
    return min(max(d, 0.0), DEADLINE_MAX_S), min(max(p, POLL_MIN_S), POLL_MAX_S)


def wait_free(card, deadline_s=None, poll_s=None, connector=None, probe_fn=None, clock=time.monotonic,
              sleep=time.sleep, proc="/proc"):
    deadline_s, poll_s = _bounded(deadline_s, poll_s)
    probe_fn = probe_fn or (lambda: probe(card, connector))
    start = clock()
    end = start + deadline_s
    polls = 0
    while True:
        r = probe_fn()
        polls += 1
        now = clock()
        waited = round(max(0.0, now - start), 3)
        if r["state"] == "free":
            return {"outcome": "free", "reason": r["reason"], "waited_s": waited, "polls": polls, "owners": []}
        if r["state"] == "unavailable":
            return {"outcome": "unavailable", "reason": r["reason"], "waited_s": waited, "polls": polls, "owners": []}
        if now >= end:
            return {"outcome": "busy", "reason": r["reason"], "waited_s": waited, "polls": polls,
                    "owners": [{"pid": p, "comm": owner_comm(p, proc)} for p in r["owners"][:4]]}
        sleep(min(poll_s, max(0.0, end - now)))


def acquire(open_fn, card, deadline_s=None, poll_s=None, connector=None, probe_fn=None, clock=time.monotonic,
            sleep=time.sleep, proc="/proc"):
    """Attend la carte libre puis appelle open_fn() (ouverture NON bloquante du lecteur). Une ouverture EBUSY (un autre
    processus a pris la carte entre la lecture et l'ouverture) est réessayée dans la MÊME échéance, jamais au-delà."""
    deadline_s, poll_s = _bounded(deadline_s, poll_s)
    start = clock()
    end = start + deadline_s
    tries = 0
    while True:
        w = wait_free(card, max(0.0, end - clock()), poll_s, connector, probe_fn, clock, sleep, proc)
        w["waited_s"] = round(max(0.0, clock() - start), 3)
        if w["outcome"] != "free":
            w["open_tries"] = tries
            return w
        tries += 1
        try:
            h = open_fn()
        except OSError as e:
            if e.errno != errno.EBUSY:
                return {"outcome": "unavailable", "reason": "open_errno_%d" % (e.errno or 0),
                        "waited_s": round(clock() - start, 3), "open_tries": tries, "owners": []}
            if clock() >= end:
                return {"outcome": "busy", "reason": "open_ebusy", "waited_s": round(clock() - start, 3),
                        "open_tries": tries, "owners": []}
            sleep(min(poll_s, max(0.0, end - clock())))
            continue
        return {"outcome": "acquired", "reason": "opened", "handle": h, "waited_s": round(clock() - start, 3),
                "open_tries": tries, "owners": []}


EXIT = {"free": EX_OK, "busy": EX_TEMPFAIL, "unavailable": EX_UNAVAILABLE}


def main(argv=None):
    ap = argparse.ArgumentParser(prog="hdmi_handoff")
    ap.add_argument("cmd", choices=("probe", "wait"))
    ap.add_argument("--card", required=True)
    ap.add_argument("--connector", default=None)
    ap.add_argument("--deadline", type=float, default=DEADLINE_DEFAULT_S)
    ap.add_argument("--poll", type=float, default=POLL_DEFAULT_S)
    ap.add_argument("--procfs", default="/proc/asound", help=argparse.SUPPRESS)
    ap.add_argument("--sysfs", default="/sys/class/drm", help=argparse.SUPPRESS)
    try:
        a = ap.parse_args(argv)
        if not CARD_RE.match(a.card) or (a.connector is not None and not CONNECTOR_RE.match(a.connector)):
            raise ValueError("card/connector")
        pf = lambda: probe(a.card, a.connector, a.procfs, a.sysfs)
        if a.cmd == "probe":
            r = pf()
            out = {"outcome": r["state"], "reason": r["reason"], "owners": r["owners"]}
        else:
            out = wait_free(a.card, a.deadline, a.poll, a.connector, probe_fn=pf)
    except SystemExit as e:
        return EX_USAGE if e.code else EX_OK
    except ValueError:
        sys.stdout.write(json.dumps({"outcome": "usage"}) + "\n")
        return EX_USAGE
    out = dict(out, card=a.card)
    sys.stdout.write(json.dumps(out, sort_keys=True) + "\n")
    sys.stdout.flush()
    return EXIT[out["outcome"]]


if __name__ == "__main__":
    sys.exit(main())
