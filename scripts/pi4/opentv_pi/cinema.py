"""Projection TV uniquement : moteur de goûts canonique + cache local, sans réseau."""
from datetime import datetime
import os
import re

from . import catalogue, cinema_meta

ART = re.compile(r'https://image\.tmdb\.org/t/p/w1280/[A-Za-z0-9]{1,128}\.jpg')
MOODS = (
    ('suspense', 'Du suspense', {'thriller', 'suspense', 'crime', 'horreur', 'mystere', 'policier'}),
    ('spectacle', 'Du grand spectacle', {'aventure', 'action', 'science fiction', 'fantastique', 'guerre'}),
    ('rire', 'Envie de rire', {'comedie', 'humour'}),
    ('duo', 'Soirée à deux', {'romance', 'romantique', 'comedie romantique'}),
    ('surprise', 'Surprends-moi', {'animation', 'fantastique', 'mystere', 'documentaire', 'musique'}),
)


def returns(path, novelty, source, host, generated):
    """A return needs positive history predating a *missing* appearance in the previous snapshot."""
    if not host or not generated:
        return set()
    try:
        dfd = os.open(os.path.dirname(path) or '.', os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
        try:
            pair = catalogue._read_at(dfd, os.path.basename(path) + '.prev')
        finally:
            os.close(dfd)
        prev = catalogue._parse(pair[0]) if pair else None
        items = catalogue._doc_items(prev)
        if not items or prev.get('source') != host:
            return set()
        stamp = datetime.fromisoformat(prev['generated_at'].replace('Z', '+00:00'))
        current = datetime.fromisoformat(generated.replace('Z', '+00:00'))
        if not stamp.tzinfo or not current.tzinfo or stamp >= current:
            return set()
        known = set()
        for item in items:
            sid = item['site_id']
            if type(sid) not in (str, int) or not str(sid).isdigit():
                return set()
            known.add(source + '/' + str(sid))
        return {uid for uid, record in novelty.items() if uid not in known
                and 0 < record['first_seen'] < stamp.timestamp()}
    except (catalogue.Refused, OSError, AttributeError, KeyError, TypeError, ValueError, OverflowError):
        return set()


def _enrich(e, film, item, cache):
    linked = item.get('tmdb_match_status') == 'matched' and type(item.get('tmdb_id')) is int
    info = cache.get(str(item['tmdb_id']), {}) if linked else {}
    minutes, image = info.get('minutes'), info.get('backdrop')
    film['minutes'] = minutes if type(minutes) is int and 1 <= minutes <= 600 else None
    film['backdrop'] = image if isinstance(image, str) and ART.fullmatch(image) else None
    desc = ' '.join(e.clean_text(info.get('overview')).split())[:400]
    film['description'] = desc or film['description']
    extra = [e.clean_text(g, 40) for g in info.get('genres', []) if g]
    film['genres'] = list(dict.fromkeys(film['genres'] + extra))[:6]
    return {e.norm(g) for g in film['genres']}


def build(e, items, source, profile, novelty, now, cache, returned, visible=()):
    """Goûts, exclusions et composition des trios sont ceux de Pour toi."""
    rec = e.recommend(items, source, profile, novelty, now)
    row = dict(id='cinema', title='', items=rec['ranked'])
    cards = e.ui_data(dict(rows=[row], cold_start=False, note=''), items, source)['rows'][0]['items']
    raw = {e.uid_for(source, x): x for x in items}
    films, tags, groups, shelves = {}, {}, [], []
    today, week, back, gems, best, short = [], [], [], [], [], []
    local = datetime.fromtimestamp(now)
    cutoff = local.replace(hour=22, minute=0, second=0, microsecond=0).timestamp()
    for film in cards:
        uid = film['id']
        # Dates UTC du moteur : la rubrique TV locale est seule à annoncer une arrivée.
        film['reasons'] = [r for r in film['reasons'] if r.get('code') != 'new']
        films[uid] = film
        tags[uid] = _enrich(e, film, raw[uid], cache)
        if film['minutes'] and now + 60 * film['minutes'] < cutoff:
            short.append(uid)
        tier, score, votes, _ = e.quality(raw[uid])
        if tier >= 2 and score >= 7:
            best.append(uid)
        elif tier == 1 and votes >= 20 and score >= 7:
            gems.append(uid)
        n = novelty.get(uid) or {}
        first = n.get('first_seen') or 0
        if uid in returned:
            back.append(uid)
        elif n.get('new') and 0 < first <= now:
            days = (local.date() - datetime.fromtimestamp(first).date()).days
            if days == 0:
                today.append(uid)
            elif 1 <= days <= 6:
                week.append(uid)

    leads = set()

    def group(key, title, seq):
        if not seq:
            return
        # Jamais de quatrième film promu pour son image. En présence de poids de goût,
        # même l’ordre du trio est celui du moteur ; sinon, on peut varier la tête.
        seq = seq[:3]
        candidates = [u for u in seq if films[u]['backdrop']] + seq
        first = seq[0] if rec['profile']['genres'] else next((u for u in candidates if u not in leads), seq[0])
        leads.add(first)
        groups.append(dict(id=key, title=title, ids=[first] + [u for u in seq if u != first][:2]))

    for key, title, match in MOODS:
        group(key, title, [uid for uid in films if tags[uid] & match])
    group('confiance', 'Fais-moi confiance', list(films))
    group('court', 'Avant 22 h', short)
    for key, title, ids in (('today', 'Ajoutés aujourd’hui', today),
                            ('week', 'Cette semaine · les six jours précédents', week),
                            ('return', 'De retour au catalogue', back),
                            ('best', 'Incontournables à découvrir', best),
                            ('gems', 'Pépites méconnues', gems)):
        if ids:
            shelves.append(dict(id=key, title=title, ids=ids[:12]))
    wanted = set(visible)
    for r in groups + shelves:
        wanted.update(r['ids'])
    return dict(groups=groups, shelves=shelves, films={u: f for u, f in films.items() if u in wanted})


def enhance(adapter, session, items, generated, host):
    cache = cinema_meta.load(adapter.catalogue_file)
    if not cache:
        return
    profile = adapter.tv.call('profile')
    novelty = adapter.tv.call('novelty')
    if profile is None or novelty is None:
        return
    data, now = session['data'], adapter.clock()
    visible = [it['id'] for row in data['rows'] for it in row['items']]
    back = returns(adapter.catalogue_file, novelty, adapter.source, host, generated)
    view = build(adapter.engine, items, adapter.source, profile, novelty, now, cache, back, visible)
    if view['groups']:
        data['marks'].update(adapter.engine.marks_for(profile, view['films'], now))
        data['cinema'] = view
