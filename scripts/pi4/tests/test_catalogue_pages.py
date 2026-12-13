"""Contrat des métadonnées paginées : vraies portes de validation, aucune sortie réseau."""
import json
import urllib.parse
from unittest import mock

from tests.test_catalogue_refresh import Base, ENGINE, HOST, PREFIX, TOKEN, Site, films, old_doc, page
from opentv_pi import catalogue as cat


def route(i):
    return f"/{PREFIX}/b/{TOKEN}/{400 + i}"


def modern(i):
    return (f'<div class="c variante"><div class="c__cadre"><a class="aff" href="{route(i)}">'
            f'<img alt="" src="https://img.test/{i}.jpg"></a><button class="res" data-film="{i}">'
            f'</button></div><a href="{route(i)}" class="c__titre">Film <b>{i}</b></a>'
            '<span class="note"><span>2024</span><span>VF</span></span></div>')


def row(i):
    return dict(id=str(i), link=route(i), title=f"Film {i} (2024)", cat="Drame",
                poster=f"https://img.test/{i}.jpg")


def batch(ids, more=False):
    return {"films": [row(i) for i in ids], "hasMore": more}


class Paged(Site):
    def __init__(self, pages, extra=""):
        super().__init__(page([modern(i) for i in (3, 1, 2, 3)] + [extra]))
        self.pages, self.queries = pages, []

    def __call__(self, url, timeout):
        if not url.startswith(f"https://{HOST}/{PREFIX}/api_films.php?"):
            return super().__call__(url, timeout)
        self.queries.append(urllib.parse.parse_qs(urllib.parse.urlsplit(url).query))
        res = self.pages[len(self.queries) - 1]
        if isinstance(res, tuple):
            return res
        if isinstance(res, Exception):
            raise res
        return 200, {"content-type": "application/json; charset=utf-8"}, json.dumps(res).encode()


class TestPages(Base):
    def setUp(self):
        super().setUp()
        self.orig = self.seed(old_doc(films([1, 2, 3])))

    def test_merge_and_idempotence(self):
        pages = [batch(range(1, 21), True), batch([21, 22])]
        site = Paged(pages)
        res = self.run_refresh(site)
        self.assertTrue(res['ok'], res)
        self.assertEqual([res[k] for k in ('count', 'added', 'removed', 'home_count', 'pages', 'page_added')],
                         [22, 19, 0, 3, 2, 19])
        self.assertEqual(site.queries, [dict(offset=[str(i)], limit=['20'], folder=[PREFIX], pr=[TOKEN])
                                        for i in (0, 20)])
        data = self.bytes_()
        items = json.loads(data)['items']
        self.assertEqual([i['site_id'] for i in items[:4]], ['3', '1', '2', '4'])
        self.assertEqual(items[0]['tmdb_id'], 1003)
        self.assertEqual(items[0]['poster'], 'https://tmdb.example/w300/3.jpg')
        self.assertEqual([items[-1][k] for k in ('title', 'year', 'genre')], ['Film 22', 2024, 'Drame'])
        self.assertEqual(self.run_refresh(Paged(pages))['result'], 'unchanged')
        self.assertEqual(cat.status(self.cfg)['refresh']['pages'], 2)
        self.assertEqual(self.bytes_(), data)
        self.assertEqual(self.bytes_(self.catf + '.prev'), self.orig)

    def test_bound(self):
        site = Paged([batch(range(i, i+20), True) for i in range(1, 201, 20)])
        res = self.run_refresh(site)
        self.assertTrue(res['ok'], res)
        self.assertEqual((res['count'], res['pages'], res['more']), (200, 10, True))
        self.assertEqual(len(site.queries), 10)

    def refused(self, site):
        res = self.run_refresh(site)
        self.assertFalse(res['ok'], res)
        self.assertIn(res['result'], ('invalid_candidate', 'listing_failed', 'duplicate_ids'))
        self.assertEqual(self.bytes_(), self.orig)
        self.assertFalse(self.leftovers())

    def test_ranked_card_and_note(self):
        ranked = modern(4).replace('class="c variante"', 'class="tp"').replace(
            '<a href=', '<div class="tp__texte"><a href=') + '</div>'
        site = Paged([batch([3])], ranked)
        result = self.run_refresh(site)
        self.assertTrue(result['ok'], result)
        last = json.loads(self.bytes_())['items'][-1]
        self.assertEqual((last['site_id'], last['year'], last['title']), ('4', 2024, 'Film 4'))

    def test_card_boundaries(self):
        good = modern(4)
        for bad in (good.replace('data-film="4"', 'data-film="1"'), good.replace('data-film', 'missing'),
                    good.replace(route(4), route(9), 1), good.replace('Film <b>4</b>', '  '), good[:-6],
                    good.replace('data-film="4"', 'data-film="4" data-film="2"'),
                    good.replace('class="c variante"', 'class="other"'),
                    good.replace('data-film="4"', 'data-film="+4"')):
            with self.subTest(case=bad):
                self.refused(Paged([batch([3])], bad))

    def test_bad_second_page_never_commits_partial(self):
        for bad in (batch([], True), batch(range(1, 21)), batch(range(22, 43)), batch([21], 1), {}, [],
                    (302, {'location': 'https://img.test/'}, b''), (200, {}, b'{}'),
                    (200, {'content-type': 'application/json'}, b'{'), ENGINE.FetchError('private')):
            with self.subTest(case=bad):
                self.refused(Paged([batch(range(1, 21), True), bad]))

    def test_refuse_bad_rows(self):
        for bad in (dict(id=True), dict(id=1.0), dict(title=' '), dict(link=route(1)), dict(link=route(4)+'?q'),
                    dict(link='https://img.test'+route(4)), dict(link=route(4)+'#x'), dict(link=route(4)+'\n'),
                    dict(link=route(4).replace(PREFIX, 'other')), dict(link=route(4).replace(TOKEN, 'other')),
                    dict(id=1, link=route(1), title='wrong'), dict(id='1', link=route(4))):
            with self.subTest(case=bad):
                self.refused(Paged([dict(films=[row(2), dict(row(4), **bad)], hasMore=False)]))

    def test_disjoint_or_short_intermediate(self):
        self.refused(Paged([batch([80, 81])]))
        self.refused(Paged([batch([1], True), batch([2])]))

    def test_expired_page(self):
        with mock.patch('opentv_pi.catalogue_pages.monotonic', side_effect=[0, 0, 500]):
            self.refused(Paged([batch([1, 4])]))
