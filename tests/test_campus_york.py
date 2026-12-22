import json
import sys
from datetime import datetime
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from campus_york import york_rows
from event_sources import SourceError


class YorkEvents(unittest.TestCase):
    def test_public_campus_links_clock_and_location(self):
        url = 'https://events.yorku.ca/events/welcome/'
        posts = [{'link': href, 'title': {'rendered': title}} for href, title in [
            (url, 'Welcome YU'), ('https://other.invalid/', 'Frosh'),
            (url+'extra', 'Online career fair')]]
        event = {'@type': 'Event', 'startDate': '2027-01-04', 'endDate': '2027-01-04',
                 'name': 'Welcome YU', 'description': 'Markham Campus'}
        def load(path, *, allowed_hosts):
            self.assertEqual(allowed_hosts, {'events.yorku.ca'})
            if path == 'index':
                return json.dumps(posts).encode(), path
            self.assertEqual(path, url)
            return (f'<script type="application/ld+json">{json.dumps(event)}</script>'
                    '<abbr class="mec-events-abbr">10:00 am - 2:00 pm</abbr>').encode(), path
        row, = list(york_rows({'url': 'index'}, load))
        self.assertEqual(row['start'], datetime(2027, 1, 4, 10))
        self.assertEqual(row['end'], datetime(2027, 1, 4, 14))
        self.assertEqual(row['municipality'], 'Markham')

    def test_invalid_index(self):
        with self.assertRaises(SourceError):
            list(york_rows({'url': 'index'}, lambda *args, **kwargs: (b'{}', 'index')))
