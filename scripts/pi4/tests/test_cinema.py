"""Cinéma : catalogue synthétique, moteur réel, aucune requête."""
from datetime import datetime
from pathlib import Path
import json
import tempfile
import unittest

from opentv_pi import cinema, foryou


class Cinema(unittest.TestCase):
    def setUp(self):
        self.e, self.br = foryou.load_engine(str(Path(__file__).resolve().parents[2] / 'nanopi'))
        self.now = datetime(2026, 5, 5, 20, 0).timestamp()
        self.items = [dict(site_id=str(i), title='Film ' + str(i), genre='Thriller', year=1999,
                           tmdb_id=i, tmdb_match_status='matched', tmdb_rating=8, tmdb_votes=40+i)
                      for i in range(1, 13)]
        self.cache = {str(i): dict(minutes=100+i, backdrop='https://image.tmdb.org/t/p/w1280/a.jpg',
                                   overview='Une histoire. https://private.invalid/p', genres=['Comédie'])
                      for i in range(1, 13)}

    def build(self, profile=None, novelty=None, returned=()):
        return cinema.build(self.e, self.items, 'films', profile or {}, novelty or {}, self.now,
                            self.cache, returned, visible=("films/10",))

    def test_real_engine_and_exclusions(self):
        d = self.build({'films/12': {'seen': True}, 'films/11': {'opinion': 'dislike'},
                        'films/10': {'snooze_until': self.now+60}})
        self.assertTrue({'suspense', 'rire', 'confiance', 'court'} <= {g['id'] for g in d['groups']})
        for g in d['groups']:
            self.assertEqual(len(set(g['ids'])), 3)
            self.assertTrue(all(uid in d['films'] for uid in g['ids']))
        for i in (10, 11, 12):
            self.assertNotIn('films/' + str(i), d['films'])
        self.assertNotIn('private.invalid', json.dumps(d))
        self.assertNotIn('tmdb_id', json.dumps(d))
        self.assertNotIn('profile', d)

    def test_art_does_not_outrank_taste_or_replace_the_canonical_three(self):
        self.items[0]['genre'] = 'Thriller, Histoire'
        self.cache['1']['backdrop'] = None
        profile = {'films/80': {'opinion': 'like', 'genre': 'Histoire'}}
        ranked = self.e.recommend(self.items, 'films', profile, {}, self.now)['ranked']
        view = self.build(profile=profile)
        choices = next(g['ids'] for g in view['groups'] if g['id'] == 'suspense')
        self.assertEqual(choices[0], 'films/1')
        self.assertEqual(set(choices), {it['id'] for it in ranked[:3]})

    def test_private_image_unknown_duration_and_22_strict(self):
        self.cache['12'].update(minutes=True, backdrop='https://image.tmdb.org/t/p/w1280/a.jpg?bad')
        self.cache['11']['minutes'] = 120
        self.items[9]['tmdb_match_status'] = 'ambiguous'
        d = self.build()
        self.assertIsNone(d['films']['films/12']['backdrop'])
        self.assertIsNone(d['films']['films/12']['minutes'])
        self.assertIsNone(d['films']['films/10']['minutes'])
        short = next(g for g in d['groups'] if g['id'] == 'court')
        self.assertFalse(set(short['ids']) & {'films/12', 'films/11', 'films/10'})
        self.now += 7200
        self.assertNotIn('court', [g['id'] for g in self.build()['groups']])

    def test_real_first_seen_not_release_year_or_first_snapshot(self):
        n = {'films/'+str(i): dict(first_seen=self.now-days*86400, new=i != 1)
             for i, days in enumerate([0, 0, 1, 6, 7, 19, -1], 1)}
        d = self.build(novelty=n, returned={'films/6'})
        shelves = {s['id']: set(s['ids']) for s in d['shelves']}
        self.assertEqual(shelves['today'], {'films/2'})
        self.assertEqual(shelves['week'], {'films/3', 'films/4'})
        self.assertEqual(shelves['return'], {'films/6'})
        self.assertTrue(shelves['gems'])

    def test_previous_snapshot_must_be_trustworthy(self):
        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / 'catalogue.json'
            prev = Path(str(f)+'.prev')
            raw = dict(source='example.org', generated_at='2026-05-04T12:00:00Z', items=[{'site_id': '1'}])
            n = {'films/1': {'first_seen': 1}, 'films/2': {'first_seen': 1}, 'films/3': {'first_seen': self.now}}
            def check():
                return cinema.returns(str(f), n, 'films', 'example.org', '2026-05-05T12:00:00Z')
            self.assertFalse(check())
            prev.write_text(json.dumps(raw))
            self.assertEqual(check(), {'films/2'})
            prev.rename(f)
            prev.symlink_to(f)
            self.assertFalse(check())
