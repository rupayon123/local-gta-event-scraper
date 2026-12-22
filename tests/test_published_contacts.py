import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from published_contacts import apply_directory
from refresh import public_contacts


class PublishedContacts(unittest.TestCase):
    def setUp(self):
        self.event = dict(sourceId='demo', venue='Main', url='https://example.org/fair', id='abc')
        self.main = dict(name='Festival', role='Exhibitor team', email='booths@example.org',
                         phone='416-555-0101', url='https://example.org/exhibit')
        self.venue = dict(name='Hall', role='Venue inquiries', email='venue@example.org',
                          phone='416-555-0102', url='https://example.org/venue')

    def test_primary_inbox_before_venue_and_no_duplicate_routes(self):
        self.event['contacts'] = [dict(self.main, phone=''), dict(self.venue, phone='+1 (416) 555-0102')]
        directory = {'events': {'abc': [self.venue, self.main]}}
        apply_directory([self.event], directory, public_contacts)
        first, second = self.event['contacts']
        self.assertEqual(first['email'], self.main['email'])
        self.assertEqual(first['phone'], self.main['phone'])
        self.assertEqual(second['role'], self.venue['role'])
        apply_directory([self.event], directory, public_contacts)
        self.assertEqual(self.event['contacts'], [first, second])

    def test_venue_match_requires_correct_source_as_well_as_branch(self):
        directory = {'branches': {'demo': {'Main': [self.venue]}}}
        other = dict(self.event, sourceId='different')
        apply_directory([self.event, other], directory, public_contacts)
        self.assertIn('contacts', self.event)
        self.assertNotIn('contacts', other)
        apply_directory([self.event], {}, public_contacts)
        self.assertNotIn('contacts', self.event)

    def test_public_data_has_evidence_and_valid_contacts(self):
        directory = json.loads((ROOT/'config'/'contacts.json').read_text())
        groups = list(directory['sources'].values()) + list(directory['events'].values())
        groups += [rows for offices in directory['branches'].values() for rows in offices.values()]
        for group in groups:
            self.assertLessEqual(len(group), 8)
            for row in group:
                self.assertTrue(row['name'] and row['role'] and row['url'])
                self.assertEqual(public_contacts([row], None), [row])
