#!/usr/bin/env python3
"""Mutants de hdmi_handoff.py : la suite test_hdmi_handoff doit échouer sur chacun. Usage : python3 -I run_mutants.py"""
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
MUTANTS = [
    ("sous-voie tenue vue libre", 'if text.strip() == "closed":', 'if True:'),
    ("illisible = libre", "if unreadable:   #", "if False:   #"),
    ("connecteur ignoré", "if connector is not None:\n        if connector[\"count\"] != 1:", "if False:\n        if connector[\"count\"] != 1:"),
    ("connecteur activé non exigé", '(st, en) != ("connected", "enabled")', 'st != "connected"'),
    ("nom de carte non vérifié", 'if not card["id_ok"]:', "if False:"),
    ("lien de carte non validé", "if not link or not CARDDIR_RE.match(link):", "if not link:"),
    ("capture comptée", 'SUB_RE = re.compile(r"^pcm[0-9]{1,3}p$")', 'SUB_RE = re.compile(r"^pcm[0-9]{1,3}[pc]$")'),
    ("échéance non plafonnée", "return min(max(d, 0.0), DEADLINE_MAX_S)", "return max(d, 0.0)"),
    ("indisponible attendu", 'if r["state"] == "unavailable":\n            return', 'if False:\n            return'),
    ("sommeil dépasse l'échéance", "sleep(min(poll_s, max(0.0, end - now)))", "sleep(poll_s)"),
    ("course EBUSY non réessayée", "if e.errno != errno.EBUSY:", "if True:"),
    ("course au-delà de l'échéance", "if clock() >= end:\n                return", "if False:\n                return"),
    ("code busy = 0", 'EXIT = {"free": EX_OK, "busy": EX_TEMPFAIL', 'EXIT = {"free": EX_OK, "busy": EX_OK'),
]


def main():
    src = os.path.join(HERE, "hdmi_handoff.py")
    with open(src, encoding="utf-8") as f:
        original = f.read()
    bad = 0
    for name, a, b in MUTANTS:
        n = original.count(a)
        if n != 1:
            print("MUTANT INVALIDE (%d) : %s" % (n, name))
            bad += 1
            continue
        d = tempfile.mkdtemp(prefix="otvho-mut")
        try:
            for fn in ("test_hdmi_handoff.py",):
                shutil.copy(os.path.join(HERE, fn), d)
            shutil.copytree(os.path.join(HERE, "bench"), os.path.join(d, "bench"))
            with open(os.path.join(d, "hdmi_handoff.py"), "w", encoding="utf-8") as f:
                f.write(original.replace(a, b))
            try:
                r = subprocess.run([sys.executable, "-I", os.path.join(d, "test_hdmi_handoff.py")], capture_output=True,
                                   timeout=60)
                killed, how = r.returncode != 0, ""
            except subprocess.TimeoutExpired:   # attente sans fin = échéance non bornée : tué
                killed, how = True, " (boucle sans fin)"
            print("%s : %s%s" % ("tué  " if killed else "SURVIT", name, how))
            bad += 0 if killed else 1
        finally:
            shutil.rmtree(d, True)
    print("tous les mutants tués (%d)" % len(MUTANTS) if not bad else "%d mutant(s) non tué(s)/invalide(s)" % bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
