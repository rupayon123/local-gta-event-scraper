from datetime import date
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from event_sources import SourceError
from london_campus import london_rows


class LondonCampusTests(unittest.TestCase):
    def read(self, source_id, data, cards=''):
        source = dict(id=source_id, url='https://www.fsu.ca/calendar.ics', pageUrl='https://www.fsu.ca/events')
        def load(url):
            body = cards if url == source['pageUrl'] else data
            return body.encode(), url
        return list(london_rows(source, date(2027, 1, 1), date(2027, 2, 1), load))

    def test_western_separates_local_venues_and_student_audiences(self):
        meeting = dict(title='Winter concert', startDate='2027-01-05T14:00-0500',
                       url='https://www.uwo.ca/events/2027/01/concert.html',
                       additionDetails=[dict(icon='fas fa-map-marker-alt', text='Recital Hall'),
                                        dict(icon='fas fa-ticket-alt', text='Free concert')],
                       contactDetails=dict(email='booking@example.org'), filter5=['Music'])
        rows = self.read('western-university-campus', json.dumps(dict(events=[
            meeting, dict(meeting, filter4=['Graduate Students'], title='Student concert'),
            dict(meeting, additionDetails=[dict(icon='fas fa-map-marker-alt', text='Online - Zoom')]),
            dict(meeting, additionDetails=[]), dict(meeting, title='Cancelled concert'),
            dict(meeting, url='https://unrelated.example.org/show'),
        ])))
        self.assertEqual([r['audiences'] for r in rows], [[], ['post-secondary students']])
        self.assertEqual(rows[0]['contacts'][0]['name'], 'Music')
        self.assertEqual(rows[0]['contacts'][0]['email'], 'booking@example.org')
        self.assertEqual(rows[0]['start'].isoformat(), '2027-01-05T14:00:00-05:00')
        self.assertEqual(rows[0]['price'], 'free')

    def test_fanshawe_matches_london_cards_to_dated_feed(self):
        locations = [('RegionalCampuses', 'other'), ('LondonCampus', 'orientation-day')]
        cards = '<div class="conbix__filter-active">' + ''.join(
            f'<div class="col-xl-4 col-lg-6 mb-30 {campus}"><a href="eventInfo/{slug}">Welcome</a></div>'
            for campus, slug in locations)
        entries = ''.join('BEGIN:VEVENT\nUID:' + slug + '\nSUMMARY:Welcome\nDTSTART:20270104T110000\n'
                          'DESCRIPTION:Price: Free.\nURL:https://www.fsu.ca/eventInfo/' + slug + '\nEND:VEVENT\n'
                          for campus, slug in locations)
        rows = self.read('fanshawe-student-union', 'BEGIN:VCALENDAR\nVERSION:2.0\n' + entries + 'END:VCALENDAR', cards)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['interests'], ['orientation'])
        self.assertEqual(rows[0]['price'], 'free')
        self.assertEqual(rows[0]['start'].hour, 11)

    def test_missing_calendars_raise(self):
        with self.assertRaises(SourceError):
            self.read('western-university-campus', '{}')
        with self.assertRaises(SourceError):
            self.read('fanshawe-student-union', '', 'Page missing')
