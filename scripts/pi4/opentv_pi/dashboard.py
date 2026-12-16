"""Tableau de bord local. Aucune boîte de dialogue ni requête vers le NanoPi."""
import fcntl
import json
import os
import stat
import time

from . import fsutil, validate

FILE = 'dashboard.v1.json'
CAP = 8192
ART = '/etc/opentv/dashboard'
ART_UID = 0
ROLES = ('muse', 'hermit')
STATES = ('idle', 'working', 'making', 'milestone')
IMAGES = frozenset(f'{name}-{pose}.webp' for name in ROLES for pose in STATES + ('portrait',))


def _read(directory, name, uid, modes, limit):
    dfd = fsutil.open_dir(directory)
    try:
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=dfd)
        try:
            st = os.fstat(fd)
            if (not stat.S_ISREG(st.st_mode) or st.st_uid != uid or st.st_nlink != 1
                    or stat.S_IMODE(st.st_mode) not in modes or not 0 < st.st_size <= limit):
                raise ValueError('refused')
            data = os.read(fd, st.st_size+1)
            if len(data) != st.st_size:
                raise ValueError('changed')
            return data
        finally:
            os.close(fd)
    finally:
        os.close(dfd)


def portrait(name):
    if name not in IMAGES:
        return None
    try:
        data = _read(ART, name, ART_UID, (0o640, 0o600), 1536*1024)
        if (data[:4] == b'RIFF' and data[8:12] == b'WEBP' and len(data) >= 16
                and int.from_bytes(data[4:8], 'little') == len(data)-8):
            return data
    except (ValueError, OSError):
        pass
    return None


def _unique(pairs):
    d = dict(pairs)
    if len(d) != len(pairs):
        raise ValueError('duplicate')
    return d


def _shape(obj, keys):
    if not isinstance(obj, dict) or set(obj) != set(keys.split()):
        raise ValueError('schema')


def _parse(raw, now):
    if len(raw) > CAP:
        raise ValueError('size')
    try:
        data = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique)
    except RecursionError:
        raise ValueError('depth') from None
    _shape(data, 'v audience at now upcoming agents')
    validate.bounded_int(data['v'], 1, 1)
    at = validate.bounded_int(data['at'], now-1799, now)
    if data['audience'] != 'tv' or not isinstance(data['upcoming'], list) or len(data['upcoming']) > 2:
        raise ValueError('audience_or_count')
    title = '' if data['now'] == '' else validate.message_text(data['now'], 70)
    events, agents = [], {}
    for item in data['upcoming']:
        _shape(item, 'when text')
        events.append(dict(when=validate.message_text(item['when'], 40), text=validate.message_text(item['text'], 80)))
    if not isinstance(data['agents'], dict):
        raise ValueError('agents')
    for name, info in data['agents'].items():
        _shape(info, 'state until')
        if name not in ROLES or info['state'] not in STATES:
            raise ValueError('agent')
        if validate.bounded_int(info['until'], at+1, at+900) > now:
            agents[name] = info['state']
    return at, dict(now=title, upcoming=events, agents=agents)


def publish(directory, raw, now=None):
    """Import propriétaire sous l'UID du service, sur stdin. Invalide ⇒ conserver la dernière projection."""
    fd = fsutil.open_dir(directory)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        stamp = int(time.time()) if now is None else now
        at, _ = _parse(raw, stamp)
        try:
            previous, _ = _parse(_read(directory, FILE, os.geteuid(), (0o600,), CAP), stamp)
        except (OSError, ValueError):
            previous = None
        if previous is not None and previous > at:
            raise ValueError('older')
        fsutil.atomic_write(fd, FILE, raw, mode=0o600)
    finally:
        os.close(fd)


def view(directory, now=None):
    try:
        raw = _read(directory, FILE, os.geteuid(), (0o600,), CAP)
        return _parse(raw, int(time.time()) if now is None else now)[1]
    except (OSError, ValueError):
        return {}
