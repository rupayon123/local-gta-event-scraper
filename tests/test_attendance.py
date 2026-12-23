"""Attendance evidence must match the event and keep the limitations of its source."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import attendance as a


class AttendanceTests(unittest.TestCase):
    def test_only_explicit_counts(self):
        for body, kind, n in [
            ('Expected attendance: 3,500+ visitors.', 'expected', 3500),
            ('This event is expected to attract 1,250 attendees.', 'expected', 1250),
            ('Event capacity: 100 seats.', 'capacity', 100),
            ('11 people have registered.', 'registered', 11),
            ('30 RSVPs', 'rsvp', 30),
        ]:
            count = a.published_count(body)
            self.assertEqual((count['kind'], count['count']), (kind, n), body)
        for body in ['Last year we expected 500 people.', '10 spots left.', '500 tickets sold.',
                     'Ages 4-10. Call 416-555-1111.', '20,000 followers', '100 members',
                     'Capacity: 20. Capacity: 40.', 'Expected attendance: 1.5 million people.',
                     'Expected attendance: 20 people per team.', 'Up to 4 people per booking.']:
            self.assertIsNone(a.published_count(body), body)

    def test_provenance_and_privacy(self):
        self.assertEqual(a.reported_count({'attendance': dict(kind='registered', count=12,
                         names=['unknown'], sourceUrl='javascript:void(0)'), 'description':'Capacity: 22.'}),
                         {'kind':'registered','count':12})
        for n in [0, -1, 0.5, True, '8', 100000001, None]:
            self.assertIsNone(a.aggregate(dict(kind='rsvp', count=n)))
        for url in ['data:text/html,a','https://user:secret@test.org','/test','https://[a']:
            self.assertFalse(a.public_url(url))

    def test_reviewed_evidence_bound_to_edition_and_live_counts_win(self):
        row = dict(title='Fair', url='https://example.org', localStartDay='2027-02-10',
                   localEndDay='2027-02-12')
        key = (row['url'], row['title'], row['localStartDay'])
        evidence = dict(kind='expected', count=7000, upper=8000, sourceUrl='https://example.org/data')
        events = [row, dict(row, title='Other'), dict(row, url='https://example.org/b'),
                  dict(row, attendance=dict(kind='registered',count=14))]
        with patch.object(a, 'directory', return_value=({key:evidence},{})):
            a.attach_attendance(events)
            self.assertEqual(a.attendance_text(row),'7,000–8,000 expected · full event')
            for event in events[1:3]:
                self.assertEqual(a.attendance_text(event), a.UNKNOWN)
            self.assertEqual(a.attendance_text(events[3]), '14 registered')
            row['localStartDay']='2028-02-10'
            a.attach_attendance(events)
            self.assertNotIn('attendance', row)

    def test_context_is_distinct_from_registration(self):
        row = dict(sourceId='toronto-public-library',title='Book Club',localStartDay='2027-02-10',localEndDay='2027-02-10')
        events = [row, dict(row,title='1-on-1 employment support'),dict(row,title='Virtual program'),
                  dict(row,title='Infant Hearing Screening Clinic'), dict(row, opportunity={'type':'market'}),
                  dict(row,attendance={'kind':'capacity','count':24})]
        a.attach_attendance(events)
        self.assertEqual(a.attendance_text(row), '2025 book club avg. · 9 per session')
        self.assertEqual(a.attendance_text(events[1]),'1 person per appointment')
        for e in events[2:5]:
            self.assertNotIn('attendance',e)
        self.assertEqual(a.attendance_text(events[5]),'Capacity · 24')

    def test_verified_records_all_have_sources_and_renderable_labels(self):
        records = json.loads((a.CONFIG / 'attendance.json').read_text())
        events = [dict(r,localStartDay=r['start'],localEndDay=r['start']) for r in records['events']]
        a.attach_attendance(events)
        self.assertEqual(len(a.directory()[0]),len(events))
        for event in events:
            self.assertTrue(a.public_url(event['attendance']['sourceUrl']))
            self.assertNotEqual(a.attendance_text(event),a.UNKNOWN)
            self.assertNotIn('maxCount', event)
            if event.get('upper'):
                self.assertIn('–', a.attendance_text(event))
