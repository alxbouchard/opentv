"""Local synthetic metadata cache tests; no network or credentials."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from opentv_pi import cinema_meta as cm
from tests import test_catalogue_ratings as tr


class CacheTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.catalogue = str(Path(self.tmp.name) / 'catalogue.json')
        self.path = Path(self.tmp.name) / cm.NAME
        self.fd = os.open(self.tmp.name, os.O_RDONLY)
        self.addCleanup(os.close, self.fd)

    def seed(self, doc=None):
        self.path.write_text(json.dumps(doc or {'v': 1, 'items': {}}))
        self.path.chmod(0o600)

    def test_reserved_name_and_impossible_timestamp(self):
        from opentv_pi import config
        with self.assertRaises(ValueError):
            config.Config({'OPENTV_CATALOGUE_FILE': str(self.path)})
        self.seed({'v': 1, 'items': {'1': {'at': 10**400, 'data': {}}}})
        self.assertEqual(cm.load(self.catalogue), {})

    def test_absent_is_disabled(self):
        client = mock.Mock()
        cm.update(self.fd, 'catalogue.json', [], client, now=100, deadline=1000, mono=lambda: 1)
        client.get.assert_not_called()
        self.assertEqual(cm.load(self.catalogue), {})
        self.assertFalse(self.path.exists())

    def test_safe_metadata_and_shared_client(self):
        self.seed()
        client = mock.Mock()
        client.budget_left.return_value = 500
        client.get.return_value = {'id': 42, 'runtime': 101, 'backdrop_path': '/Ab12.jpg',
                                   'overview': '<b>Bonjour</b>\x00 monde', 'genres': [{'name': 'Drame'}]}
        cm.update(self.fd, 'catalogue.json', [{'tmdb_id': 42, 'tmdb_match_status': 'matched'}],
                  client, now=100, deadline=1000, mono=lambda: 1)
        client.get.assert_called_once_with('/movie/42', [('language', 'fr-CA')])
        self.assertEqual(cm.load(self.catalogue)['42'], {'minutes': 101,
                         'backdrop': 'https://image.tmdb.org/t/p/w1280/Ab12.jpg',
                         'overview': 'Bonjour monde', 'genres': ['Drame']})
        cm.update(self.fd, 'catalogue.json', [{'tmdb_id': 42, 'tmdb_match_status': 'matched'}],
                  client, now=101, deadline=1000, mono=lambda: 1)
        self.assertEqual(client.get.call_count, 1)

    def test_unsafe_files_and_reserved_name(self):
        self.seed()
        self.path.chmod(0o644)
        self.assertEqual(cm.load(self.catalogue), {})
        self.path.unlink()
        self.path.symlink_to('catalogue.json')
        self.assertEqual(cm.load(self.catalogue), {})
        self.path.unlink()
        self.seed()
        client = mock.Mock()
        cm.update(self.fd, cm.NAME, [], client, now=100, deadline=1000, mono=lambda: 1)
        client.get.assert_not_called()

    def test_failure_stops_pass_and_bad_shapes_fail_closed(self):
        self.seed()
        client = mock.Mock()
        client.budget_left.return_value = 500
        client.get.side_effect = RuntimeError('PRIVATE')
        items = [{'tmdb_id': i, 'tmdb_match_status': 'matched'} for i in range(1, 202)]
        cm.update(self.fd, 'catalogue.json', items, client, now=100, deadline=1000, mono=lambda: 1)
        self.assertEqual(client.get.call_count, 1)
        self.assertEqual(cm.load(self.catalogue), {})
        for doc in ({'v': 2, 'items': {}}, {'v': 1, 'items': {'42': {'bad': 'value'}}}):
            self.seed(doc)
            self.assertEqual(cm.load(self.catalogue), {})

    def test_pass_limit_and_validation(self):
        self.seed()
        client = mock.Mock()
        client.budget_left.return_value = 500
        client.get.side_effect = lambda path, params: {'id': int(path.split('/')[-1]), 'runtime': True,
            'backdrop_path': '//evil/a.jpg', 'overview': '', 'genres': []}
        items = [{'tmdb_id': i, 'tmdb_match_status': 'matched'} for i in range(1, 203)]
        cm.update(self.fd, 'catalogue.json', items, client, now=100, deadline=1000, mono=lambda: 1)
        self.assertEqual(client.get.call_count, 201)
        data = cm.load(self.catalogue)
        self.assertEqual(len(data), 201)
        self.assertIsNone(data['1']['minutes'])
        self.assertIsNone(data['1']['backdrop'])
        cm.update(self.fd, 'catalogue.json', items, client, now=101, deadline=1000, mono=lambda: 1)
        self.assertEqual(client.get.call_count, 202)


class RatingsIntegration(tr.Base):
    def test_opt_in_after_ratings_and_no_catalogue_pollution(self):
        self.seed(tr.doc_of(range(1, 4)))
        cache = Path(self.catf).parent / cm.NAME
        cache.write_text('{"v":1,"items":{}}')
        cache.chmod(0o600)
        result = self.rate()
        self.assertTrue(result['ok'], result)
        self.assertEqual(len(cm.load(self.catf)), 3)
        self.assertEqual(result['requests'], len(self.api.calls))
        self.assertEqual(len(self.api.calls), 6)
        before = self.bytes_()
        self.api.calls.clear()
        self.assertTrue(self.rate()['ok'])
        self.assertEqual(self.bytes_(), before)
        self.assertEqual(self.api.calls, [])

    def test_optional_failure_never_changes_rating_success(self):
        self.seed(tr.doc_of(range(1, 4)))
        with mock.patch.object(cm, 'update', side_effect=RuntimeError('PRIVATE')):
            self.assertTrue(self.rate()['ok'])


if __name__ == '__main__':
    unittest.main()
