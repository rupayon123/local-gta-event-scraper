import sys
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch
from io import BytesIO

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from check_publication import check_coverage, published_matches


class PublicationTests(unittest.TestCase):
    def test_registry_and_toronto_day(self):
        registry = [{'id': 'a'}, {'id': 'b'}]
        today = date(2026, 12, 22)
        a = dict(id='a', status='ok', lastSuccessAt='2026-12-22T08:00:00Z')
        b = dict(id='b', status='ok', lastSuccessAt='2026-12-22T04:40:00Z')
        self.assertEqual(check_coverage([a, b, dict(id='lead', status='listed')], registry, today), ['b'])
        with self.assertRaises(ValueError):
            check_coverage([a, a], registry, today)
        with self.assertRaises(ValueError):
            check_coverage([a], registry, today)
        self.assertEqual(check_coverage([a, dict(b, lastSuccessAt=a['lastSuccessAt'])], registry, today), [])

    @patch('check_publication.time.sleep')
    @patch('check_publication.urlopen')
    def test_public_bytes_after_propagation(self, get, sleep):
        queue = [b'old', b'new']
        def serve(request, timeout):
            self.assertIn('Local GTA Event Scraper', request.get_header('User-agent'))
            self.assertEqual(request.get_header('Accept'), 'application/json')
            result = BytesIO(queue.pop(0) if queue else b'new!')
            result.url = request.full_url
            return result
        get.side_effect = serve
        self.assertTrue(published_matches(b'new'))
        self.assertEqual(get.call_count, 2)
        self.assertFalse(published_matches(b'new'))
