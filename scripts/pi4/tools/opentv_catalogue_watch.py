"""Contrôle externe sans agent. Cible SSH privée dans le fichier .target voisin, jamais dans Git."""
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time


MESSAGES = {
    'invalid': 'Le catalogue de films est illisible ou vide.',
    'timer': 'La mise à jour automatique des films est désactivée ou arrêtée.',
    'held': 'La mise à jour des films est suspendue.',
    'failure': 'La dernière mise à jour des films a échoué ou n’a pas abouti.',
    'stale': 'Aucune mise à jour des films confirmée depuis plus de 26 h.',
    'unreachable': 'Impossible de vérifier la mise à jour des films sur le Pi.',
}
REMOTE = r"""set -e
date +%s
printf '%s\n' --
systemctl show opentv-catalogue-refresh.timer -p ActiveState -p UnitFileState
printf '%s\n' --
systemctl show opentv-catalogue-refresh.service -p Result -p ActiveState -p ExecMainStatus
printf '%s\n' --
sudo -n /opt/opentv/bin/opentv-pi catalogue status"""


def evaluate(data):
    now, timer, service, status = data.split('\n--\n')
    timer, service = (dict(line.split('=', 1) for line in s.splitlines()) for s in (timer, service))
    doc = json.loads(status)
    cat, ref = doc.get('catalogue') or {}, doc.get('refresh') or {}
    if (doc.get('ok') is not True or cat.get('shape_ok') is not True
            or type(cat.get('count')) is not int or cat['count'] <= 0):
        return 'invalid'
    if (doc.get('hold') or {}).get('held') is not False:
        return 'held'
    if timer.get('ActiveState') != 'active' or timer.get('UnitFileState') != 'enabled':
        return 'timer'
    active = service.get('ActiveState') in ('active', 'activating')
    if not active and (service.get('Result') != 'success' or service.get('ExecMainStatus') != '0'
                       or service.get('ActiveState') != 'inactive' or ref.get('ok') is not True
                       or ref.get('result') not in ('updated', 'unchanged')):
        return 'failure'
    last = ref.get('last_success_at')
    if type(last) not in (int, float) or not math.isfinite(last) or not -60 <= int(now) - last <= 26 * 3600:
        return 'stale'
    return ''


def probe(target):
    if not re.fullmatch(r'(?:[a-z_][a-z0-9_-]*@)?[a-zA-Z0-9][a-zA-Z0-9.-]*', target):
        return 'unreachable'
    args = ['/usr/bin/ssh', '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes', '-o', 'ConnectTimeout=6']
    if sys.platform == 'darwin':
        args += ['-o', 'UseKeychain=yes']
    try:
        p = subprocess.run(args + [target, REMOTE], capture_output=True, text=True, timeout=18, check=True)
        return evaluate(p.stdout)
    except (OSError, ValueError, TypeError, AttributeError, OverflowError, RecursionError, subprocess.SubprocessError):
        return 'unreachable'


def notice(path, reason, now):
    try:
        prev = json.loads(path.read_text())
        if (prev.get('reason') == reason and 0 <= now - prev['at'] < 86400):
            return ''
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        pass
    with tempfile.NamedTemporaryFile('w', dir=path.parent, delete=False) as f:
        json.dump(dict(reason=reason, at=now), f)
    os.replace(f.name, path)
    return 'OpenTV · ' + MESSAGES[reason] if reason else ''


def main():
    base = Path(__file__).resolve()
    try:
        reason = probe(base.with_suffix('.target').read_text().strip())
        message = notice(base.with_suffix('.state'), reason, time.time())
    except OSError:
        message = 'OpenTV · Surveillance du catalogue indisponible.'
    if message:
        print(message)


if __name__ == '__main__':
    main()
