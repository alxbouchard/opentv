"""Opt-in TMDb cinema sidecar. No credentials, catalogue fields or independent transport.

Operator creates cinema-meta.v1.json, service-owned 0600, with {"v":1,"items":{}}.
Ratings holds the catalogue lock; update uses its already guarded/rate-limited client.
Errors are optional-cache failures only and never escape into ratings or logs.
"""
import json
import math
import os
import re
import stat
import unicodedata

from . import fsutil

NAME = 'cinema-meta.v1.json'
MAX_BYTES = 4 * 1024 * 1024
MAX_ITEMS = 1000
MAX_PER_PASS = 201
MAX_AGE = 30 * 86400
IMAGE_BASE = 'https://image.tmdb.org/t/p/w1280'
ID = re.compile(r'[1-9][0-9]{0,9}')
IMAGE = re.compile(r'/[A-Za-z0-9]{1,128}\.jpg')
FIELDS = {'minutes', 'backdrop', 'overview', 'genres'}


def _text(value, limit):
    if not isinstance(value, str):
        return ''
    value = re.sub(r'<[^>]*>', '', value[:limit * 4])
    return ' '.join(''.join(c for c in value if not unicodedata.category(c).startswith('C')).split())[:limit]


def _valid_meta(m):
    if not isinstance(m, dict) or set(m) != FIELDS:
        return False
    minutes, image = m['minutes'], m['backdrop']
    return ((minutes is None or type(minutes) is int and 1 <= minutes <= 600)
            and (image is None or isinstance(image, str) and image.startswith(IMAGE_BASE)
                 and IMAGE.fullmatch(image[len(IMAGE_BASE):]) is not None)
            and isinstance(m['overview'], str) and m['overview'] == _text(m['overview'], 2000)
            and isinstance(m['genres'], list) and len(m['genres']) <= 20
            and all(isinstance(g, str) and g and g == _text(g, 80) for g in m['genres']))


def _allowed_name(name):
    # Never overwrite a catalogue or one of its reserved sidecars with the cache.
    return bool(name) and name != NAME and not NAME.startswith(name + '.')


def _read(dfd):
    directory = os.fstat(dfd)
    if directory.st_mode & 0o022 or directory.st_uid not in (0, os.geteuid()):
        raise ValueError('directory')
    fd = os.open(NAME, os.O_RDONLY | fsutil.O_NOFOLLOW | fsutil.O_NONBLOCK | fsutil.O_CLOEXEC, dir_fd=dfd)
    try:
        st = os.fstat(fd)
        if (not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_uid != directory.st_uid
                or stat.S_IMODE(st.st_mode) != 0o600 or st.st_size > MAX_BYTES):
            raise ValueError('file')
        data = bytearray()
        while len(data) <= MAX_BYTES:
            part = os.read(fd, min(65536, MAX_BYTES + 1 - len(data)))
            if not part:
                break
            data.extend(part)
        if len(data) > MAX_BYTES:
            raise ValueError('size')
    finally:
        os.close(fd)
    doc = json.loads(data)
    if not isinstance(doc, dict) or set(doc) != {'v', 'items'} or type(doc['v']) is not int or doc['v'] != 1:
        raise ValueError('schema')
    items = doc['items']
    if not isinstance(items, dict) or len(items) > MAX_ITEMS:
        raise ValueError('items')
    for key, entry in items.items():
        if (not isinstance(key, str) or not ID.fullmatch(key) or not isinstance(entry, dict)
                or set(entry) != {'at', 'data'} or type(entry['at']) not in (int, float)
                or not math.isfinite(entry['at']) or entry['at'] < 0 or not _valid_meta(entry['data'])):
            raise ValueError('entry')
    return doc, st


def signature(catalogue_file):
    """Atomic replacement should refresh the TV as soon as the next poll, not the movie catalogue."""
    try:
        st = os.lstat(os.path.join(os.path.dirname(catalogue_file), NAME))
        return st.st_ino, st.st_mtime_ns, st.st_size, st.st_mode
    except (OSError, ValueError):
        return None


def load(catalogue_file):
    """Fail-closed, bounded read; returns only sanitized metadata keyed by TMDb ID."""
    dfd = None
    try:
        directory, name = os.path.split(os.path.abspath(catalogue_file))
        if not _allowed_name(name):
            return {}
        dfd = fsutil.open_dir(directory)
        doc, _ = _read(dfd)
        return {key: entry['data'] for key, entry in doc['items'].items()}
    except (OSError, ValueError, TypeError, RecursionError, OverflowError):
        return {}
    finally:
        if dfd is not None:
            os.close(dfd)


def _metadata(obj, movie_id):
    if not isinstance(obj, dict) or type(obj.get('id')) is not int or obj['id'] != movie_id:
        raise ValueError('identity')
    runtime, image = obj.get('runtime'), obj.get('backdrop_path')
    genres = obj.get('genres')
    names = []
    for genre in genres[:20] if isinstance(genres, list) else []:
        name = _text(genre.get('name'), 80) if isinstance(genre, dict) else ''
        if name and name not in names:
            names.append(name)
    return {'minutes': runtime if type(runtime) is int and 1 <= runtime <= 600 else None,
            'backdrop': IMAGE_BASE + image if isinstance(image, str) and IMAGE.fullmatch(image) else None,
            'overview': _text(obj.get('overview'), 2000), 'genres': names}


def update(dfd, catalogue_name, items, client, *, now, deadline, mono):
    """Best effort, under ratings lock. Missing/unsafe opt-in means zero extra requests.

    At most 201 attempts, stop on first provider/shape error, same client quota and
    deadline as ratings. Fresh entries reused 30 days, absent entries prioritized.
    """
    try:
        if not _allowed_name(catalogue_name) or os.fstat(dfd).st_uid != os.geteuid():
            return
        if type(now) not in (int, float) or not math.isfinite(now) or now < 0:
            return
        doc, original = _read(dfd)
        ids = dict.fromkeys(str(it['tmdb_id']) for it in items
                            if isinstance(it, dict) and it.get('tmdb_match_status') == 'matched'
                            and type(it.get('tmdb_id')) is int and ID.fullmatch(str(it['tmdb_id'])))
        ids = list(ids)[:MAX_ITEMS]
        old = doc['items']
        cache = {key: old[key] for key in ids if key in old}
        pending = [key for key in ids if key not in cache]
        pending += [key for key in ids if key in cache and not 0 <= now-cache[key]['at'] < MAX_AGE]
        for key in pending[:MAX_PER_PASS]:
            if mono() >= deadline or client.budget_left() <= 0:
                break
            try:
                obj = client.get('/movie/' + key, [('language', 'fr-CA')])
                cache[key] = {'at': now, 'data': _metadata(obj, int(key))}
            except Exception:  # optional provider failure: stop, never log raw exception/credential
                break
        if cache == old:
            return
        data = json.dumps({'v': 1, 'items': cache}, ensure_ascii=False, allow_nan=False).encode('utf-8')
        if len(data) > MAX_BYTES:
            return
        _, current = _read(dfd)
        if (original.st_ino, original.st_mtime_ns, original.st_size) != (
                current.st_ino, current.st_mtime_ns, current.st_size):
            return
        fsutil.atomic_write(dfd, NAME, data, mode=0o600)
    except Exception:  # optional sidecar must never change ratings outcome
        return
