"""Métadonnées Pi : cartes à liens frères et fenêtre paginée de la même époque.

Aucun lien fourni par le contenu n'est suivi. Seule la route de liste déjà employée
par RouteMap est interrogée via le fetch du résolveur. Toutes les erreurs sont des codes.
"""
import html.parser
import json
import re
from time import monotonic
import urllib.parse


PAGE_SIZE = 20
PAGE_COUNT = 10
BUDGET_S = 65
YEAR = re.compile(r"(?:19|20)[0-9]{2}")


class Invalid(Exception):
    pass


def require(ok, code):
    if not ok:
        raise Invalid(code)


def clean(value, limit):
    return " ".join(value.split())[:limit] if isinstance(value, str) else ""


def poster_url(s):
    if not isinstance(s, str) or not s.startswith('https://') or len(s) > 1024:
        return None
    u = urllib.parse.urlsplit(s)
    if not u.hostname or u.username is not None or u.password is not None or u.fragment or u.port not in (None, 443):
        return None
    return s


class Collection:
    def __init__(self, ep, limit):
        self.host, self.origin, self.limit = ep['host'], ep['origin'], limit
        self.path = re.compile('/' + re.escape(ep['prefix']) + r'/(b/' + re.escape(ep['token']) + r'/([0-9]{1,12}))')
        self.items, self.links = {}, {}

    def detail(self, href):
        require(isinstance(href, str) and len(href) <= 300, 'link')
        m = self.path.fullmatch(href.removeprefix(self.origin) if href.startswith(self.origin + '/') else href)
        require(m, 'link')
        return m.groups()

    def add(self, sid, link, title, year, poster, genre=None):
        require(type(sid) in (str, int) and re.fullmatch('[0-9]{1,12}', str(sid)), 'site_id')
        sid, title = str(sid), clean(title, 200)
        require(title and '\ufffd' not in title, 'title')
        rel, source_id = self.detail(link)
        require(self.links.setdefault(rel, sid) == sid, 'duplicate_ids')
        item = dict(site_id=sid, source=self.host, detail_path=rel, source_id=source_id,
                    title=title, year=year, genre=clean(genre, 80) or None, poster=poster_url(poster))
        prev = self.items.setdefault(sid, item)
        require(len(self.items) <= self.limit, 'too_many')
        for key in ('detail_path', 'title', 'year'):
            require(not prev[key] or not item[key] or prev[key] == item[key], 'conflict')
        for key in ('year', 'genre', 'poster'):
            if not prev[key]:
                prev[key] = item[key]
        return sid


class Cards(html.parser.HTMLParser):
    """Un seul cadre div.c ou div.tp actif ; ne jamais associer une carte à son voisin."""
    def __init__(self, dest):
        super().__init__()
        self.dest, self.depth, self.cards = dest, 0, 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        cls = (a.get('class') or '').split()
        if tag == 'div' and ('c' in cls or 'tp' in cls):
            require(not self.depth and self.cards < 4 * self.dest.limit, 'card')
            self.depth, self.anchor, self.note = 1, None, 0
            self.fields, self.title, self.year = {}, [], None
        elif self.depth and tag == 'div':
            self.depth += 1
        if not self.depth:
            require('c__titre' not in cls and 'data-film' not in a, 'orphan')
            return
        require(len(a) == len(attrs), 'attribute')
        if tag == 'a':
            kind = [k for k in ('aff', 'c__titre') if k in cls]
            require(not self.anchor and len(kind) == 1 and kind[0] not in self.fields, 'anchor')
            self.anchor = kind[0]
            self.fields[self.anchor] = a.get('href')
        if tag == 'img' and self.anchor == 'aff':
            self.fields['poster'] = a.get('src')
        if 'data-film' in a:
            require(tag == 'button' and not self.anchor and 'id' not in self.fields, 'site_id')
            self.fields['id'] = a['data-film']
        if tag == 'span' and (self.note or 'note' in cls):
            self.note += 1

    def handle_data(self, data):
        if self.depth:
            if self.anchor == 'c__titre':
                self.title.append(data)
            elif self.note and YEAR.fullmatch(data.strip()):
                self.year = int(data.strip())

    def handle_endtag(self, tag):
        if not self.depth:
            return
        if tag == 'a':
            self.anchor = None
        elif tag == 'span' and self.note:
            self.note -= 1
        elif tag == 'div':
            self.depth -= 1
            if not self.depth:
                f = self.fields
                require(not self.note and not self.anchor and f.get('aff') == f.get('c__titre'), 'card')
                self.dest.add(f.get('id'), f.get('aff'), ''.join(self.title), self.year, f.get('poster'))
                self.cards += 1


def fetch_page(resolver, ep, offset, deadline):
    query = urllib.parse.urlencode([('offset', offset), ('limit', PAGE_SIZE),
                                    ('folder', ep['prefix']), ('pr', ep['token'])])
    url = '%s/%s/api_films.php?%s' % (ep['origin'], ep['prefix'], query)
    left = deadline - monotonic()
    require(left > 0, 'page_timeout')
    status, headers, body = resolver.fetch(url, min(left, resolver.timeout * 2))
    require(monotonic() < deadline, 'page_timeout')
    mime = headers.get('content-type', '').split(';', 1)[0].strip().lower()
    require(status == 200 and mime == 'application/json' and len(body) <= 256 * 1024, 'page_response')
    obj = json.loads(body.decode('utf-8'))
    require(isinstance(obj, dict) and type(obj.get('hasMore')) is bool, 'page_shape')
    films, more = obj.get('films'), obj['hasMore']
    require(isinstance(films, list) and 0 < len(films) <= PAGE_SIZE, 'page_size')
    require(not more or len(films) == PAGE_SIZE, 'page_short')
    return films, more


def collect(engine, body, url, resolver, ep, token_re, limit):
    dest = Collection(ep, limit)
    parser = Cards(dest)
    page = body.decode('utf-8')
    parser.feed(page)
    parser.close()
    require(not parser.depth, 'incomplete')
    if not parser.cards:  # cartes historiques, avec titre et data-id dans un seul lien
        items = engine.parse_listing(page, url, resolver, token_re, cap=limit)
        return items, dict(home_count=len(items), pages=0, page_added=0, more=False)
    home = set(dest.items)
    deadline, seen = monotonic() + BUDGET_S, set()
    for n in range(1, PAGE_COUNT + 1):
        rows, more = fetch_page(resolver, ep, len(seen), deadline)
        for f in rows:
            require(isinstance(f, dict), 'page_row')
            title = clean(f.get('title'), 256)
            match = re.search(r'\s+\(((?:19|20)[0-9]{2})\)$', title)
            year = int(match[1]) if match else None
            if match:
                title = title[:match.start()]
            sid = dest.add(f.get('id'), f.get('link'), title, year, f.get('poster'), f.get('cat'))
            require(sid not in seen, 'repeated_row')
            seen.add(sid)
        require(home & seen, 'page_disjoint')
        if not more:
            break
    require(monotonic() < deadline, 'page_timeout')
    return list(dest.items.values()), dict(home_count=len(home), pages=n, page_added=len(seen - home), more=more)
