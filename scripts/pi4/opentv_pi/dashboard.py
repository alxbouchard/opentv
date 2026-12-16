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


TASKS = 'dashboard.tasks.v1.json'


def rows(args):
    """Schéma Muse plat ; ultime validation répétée lors de la lecture sur disque."""
    result = []
    for i in range(1, 6):
        title, when = f'task{i}', f'when{i}'
        if title in args:
            if i != len(result)+1:
                raise ValueError('gap')
            result.append(dict(text=validate.message_text(args[title], 80),
                               when=validate.message_text(args[when], 56) if when in args else ''))
        elif when in args:
            raise ValueError('orphan')
    if bool(result) == (args['action'] == 'clear'):
        raise ValueError('empty')
    return result


def _stored(directory):
    return _read(directory, TASKS, os.geteuid(), (0o600,), CAP)


def _tasks(raw, grant, now):
    data = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique)
    _shape(data, 'v audience grant at hours upcoming')
    validate.bounded_int(data['v'], 1, 1)
    if (grant is None or data['audience'] != 'tv' or type(data['grant']) not in (int, float)
            or data['grant'] != grant or not isinstance(data['upcoming'], list) or len(data['upcoming']) > 5):
        raise ValueError('tasks')
    at = validate.bounded_int(data['at'], 0, now)
    if now >= at + 3600 * validate.bounded_int(data['hours'], 1, 168):
        raise ValueError('stale')
    items = []
    for row in data['upcoming']:
        _shape(row, 'text when')
        items.append(dict(text=validate.message_text(row['text'], 80),
                          when='' if row['when'] == '' else validate.message_text(row['when'], 56)))
    return items


def apply(ctx, agent, name, args):
    """Ne réveille pas l'écran. Aucune tâche dans l'accusé de réception ni dans un état MCP."""
    grant = ctx.registry.display_grants().get(agent)
    if grant is None or not ctx.device or ctx.setup_mode:
        raise ValueError('unavailable')
    if name == 'dashboard_state':
        with ctx.lock:
            poses = getattr(ctx, 'dashboard_poses', {})
            poses[agent] = (grant, ctx.mono() + args['seconds'], args['state'])
            ctx.dashboard_poses = poses
        return dict(accepted=True, seconds=args['seconds'])
    if agent != 'muse-device' or name != 'dashboard_update':
        raise ValueError('identity')
    items, hours = rows(args), args['ttl_hours']
    directory = ctx.cfg.state_dir
    fd = fsutil.open_dir(directory)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            _stored(directory)  # un fichier non sûr n'est jamais remplacé
        except FileNotFoundError:
            pass
        else:
            if args['action'] == 'initialize':
                raise FileExistsError()
        now = int(time.time())
        obj = dict(v=1, audience='tv', grant=grant, at=now, hours=hours, upcoming=items)
        raw = json.dumps(obj, ensure_ascii=False).encode('utf-8')
        if len(raw) > CAP or ctx.registry.display_grants().get(agent) != grant:
            raise ValueError('refused')
        fsutil.atomic_write(fd, TASKS, raw, mode=0o600)
        if _stored(directory) != raw:
            raise OSError('readback')
        return dict(saved=True, count=len(items), expires_at=now + 3600 * hours if items else 0)
    finally:
        os.close(fd)


def for_tv(ctx):
    board = view(ctx.cfg.state_dir)
    try:
        grants = ctx.registry.display_grants()
    except (OSError, ValueError):
        return board
    if 'muse-device' in grants:
        try:
            items = _tasks(_stored(ctx.cfg.state_dir), grants['muse-device'], int(time.time()))
            if items:
                board.update(upcoming=items, tasks=True)
        except (OSError, ValueError, RecursionError):
            pass
    with ctx.lock:
        for agent, (grant, until, state) in getattr(ctx, 'dashboard_poses', {}).items():
            if grants.get(agent) == grant and ctx.mono() < until:
                role = 'muse' if agent == 'muse-device' else 'hermit'
                board.setdefault('agents', {})[role] = state
    return board
