#!/usr/bin/env python3
"""Vérifie un fichier de résultats du banc (run_bench.mjs) : chaque affirmation du README doit y être lisible.

Usage : python3 -I check_results.py results/2026-12-02-snd-dummy.json   (sortie 0 = toutes les affirmations tiennent)
"""
import json
import sys


def check(d):
    errs = []
    runs = d["runs"]
    holds = [r for r in runs if r["test"] == "hold"]
    by = {}
    for r in holds:
        by.setdefault(r["kind"], []).append(r)
        if r["preGesture"]["pcm"] != "closed":
            errs.append("PCM ouverte avant le geste (%s)" % r["kind"])
        if r["during"]["pcm"] == "closed" or not (r["during"]["owner"] or {}).get("audioService"):
            errs.append("PCM non tenue par le service audio de Chromium pendant la lecture (%s)" % r["kind"])
        if not (r["openMs"] is not None and r["openMs"] < 1000):
            errs.append("PCM non ouverte < 1 s après le geste (%s)" % r["kind"])
        if r["releasedAfterMs"] is None:
            errs.append("PCM jamais relâchée (%s)" % r["kind"])
    for k in ("mute", "pause", "navigate", "exit"):
        if not by.get(k):
            errs.append("aucune mesure %s" % k)
    for r in by.get("exit", []):
        a = r["after"]
        if not (a["muted"] and a["paused"] and not a["hasSrc"] and a["state"]["exited"]):
            errs.append("sortie handoff incomplète")
    cont = [r for r in runs if r["test"] == "contention"]
    imm = [r for r in cont if r["deadline"] is None]
    if not imm or any(r["playerImmediate"]["code"] == 0 or "busy" not in r["playerImmediate"]["err"] for r in imm):
        errs.append("témoin : le lecteur immédiat devait échouer EBUSY")
    ok = [r for r in cont if r["deadline"] == 8]
    for r in ok:
        w = json.loads(r["wait"]["out"])
        if r["wait"]["code"] != 0 or w["outcome"] != "free" or w["waited_s"] > 8 or not r["player"] or r["player"]["code"] != 0:
            errs.append("attente bornée puis lecteur : échec %r" % (w,))
    short = [r for r in cont if r["deadline"] == 1]
    for r in short:
        w = json.loads(r["wait"]["out"])
        if r["wait"]["code"] != 75 or w["outcome"] != "busy" or r["player"] is not None or \
                not any(o.get("comm") == "chromium" for o in w["owners"]) or w["waited_s"] > 1.2:
            errs.append("échéance courte : verdict busy attendu %r" % (w,))
    un = [r for r in runs if r["test"] == "unavailable"]
    if not un or un[0]["wait"]["code"] != 69 or un[0]["wait"]["ms"] > 1000:
        errs.append("carte absente : unavailable immédiat attendu")
    if d["idle"]["pcm"] != "closed":
        errs.append("PCM non refermée à la fin")
    return errs, {k: sorted(r["releasedAfterMs"] for r in v) for k, v in by.items()}


if __name__ == "__main__":
    with open(sys.argv[1], encoding="utf-8") as f:
        data = json.load(f)
    errs, rel = check(data)
    print(json.dumps({"chromium": data["chromium"], "released_after_ms": rel,
                      "handoff_wait_s": [json.loads(r["wait"]["out"])["waited_s"] for r in data["runs"]
                                         if r["test"] == "contention" and r["deadline"] == 8],
                      "errors": errs}, ensure_ascii=False))
    sys.exit(1 if errs else 0)
