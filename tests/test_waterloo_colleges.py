import json
from datetime import date
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from waterloo_colleges import waterloo_college_rows
from event_sources import SourceError


class WaterlooCollegeTests(unittest.TestCase):
    def parse(self, url, body, extra=None):
        pages = {url: body, **(extra or {})}
        return list(waterloo_college_rows({'url': url}, date(2027, 1, 1), date(2027, 2, 1),
                                           lambda u: (pages[u].encode(), u)))

    def test_laurier_uses_official_local_time_and_campus_instead_of_broad_audience(self):
        url = 'https://events.wlu.ca/_data/current-live.json'
        common = dict(startDate='2027-01-12T13:00-0500', endDate='2027-01-12T15:00-0500',
                      url='https://events.wlu.ca/2027/jan/program.html', title='Coffee &amp; Cookies')
        both = dict(common, filter1=['Waterloo', 'Brantford'])
        rows = self.parse(url, json.dumps({'events': [
            dict(common, filter1=['Milton'], filter5=['Orientation']),
            dict(both, additionDetails=[dict(icon='fas fa-building', text='Chamber, Waterloo')]),
            dict(both, additionDetails=[dict(icon='fas fa-building', text='One Market, Brantford')]),
            dict(common, filter1=['Milton', 'Online'], title='Virtual Ask Me'),
            dict(common, filter1=['Brantford']),
            dict(common, filter1=['Waterloo'], title='Registration Deadline'),
        ]}))
        self.assertEqual([e['municipality'] for e in rows], ['Milton', 'Waterloo'])
        self.assertEqual(rows[0]['interests'], ['orientation'])
        self.assertEqual(rows[0]['audiences'], ['post-secondary students'])
        self.assertEqual(rows[0]['title'], 'Coffee & Cookies')
        self.assertEqual(rows[0]['start'].isoformat(), '2027-01-12T13:00:00-05:00')
        self.assertEqual(rows[1]['audiences'], [])

    def test_laurier_inclusive_all_day_and_employer_review(self):
        event = dict(title='Summer Job Expo', startDate='2027-01-14T23:59-0500', endDate='2027-01-15T23:59-0500',
                     allDay='true', filter1=['Waterloo'], filter5=['Career Centre'],
                     url='https://events.wlu.ca/2027/jan/event.html',
                     additionDetails=[dict(icon='fas fa-ticket-alt', link='https://www.eventbrite.ca/e/example')])
        rows = self.parse('https://events.wlu.ca/_data/current-live.json', json.dumps({'events': [event]}))
        self.assertEqual(rows[0]['start'], date(2027, 1, 14))
        self.assertEqual(rows[0]['end'], date(2027, 1, 16))
        self.assertEqual(rows[0]['discoveryPlatform'], 'Eventbrite')
        self.assertEqual(rows[0]['opportunity']['status'], 'review')

    def test_conestoga_published_months_only_and_named_venues(self):
        base = 'https://blogs1.conestogac.on.ca/events/'
        month = base + '2027/01/'
        cells = ''.join(f'<tr><td>5:30 p.m. - 7:00 p.m.</td><td><A href="{month}a.php">Discover Night</A></td>'
                        f'<td>{label}</td></tr>' for label in ['Conestoga Skilled Trades Campus', 'Virtual event',
                        'Various online and in-person locations', 'Kitchener - Doon campus', 'Brantford campus'])
        index = f'<a href="{month}">January</a><a href="{base}2027/02/">February</a>'
        rows = self.parse(base, index, {month: '<tr><th>January  21, 2027</th></tr>' + cells})
        self.assertEqual([r['municipality'] for r in rows], ['Cambridge', 'Kitchener'])
        self.assertEqual(rows[0]['start'].hour, 17)
        self.assertEqual(rows[0]['end'].hour, 19)
        self.assertEqual(rows[0]['contacts'][0]['email'], 'tours@conestogac.on.ca')

    def test_student_union_empty_calendar_and_event_cards(self):
        url = 'https://www.conestogastudents.com/getinvolved/eventslist/'
        self.assertEqual(self.parse(url, '<p>There are no upcoming events</p>'), [])
        with self.assertRaises(SourceError):
            self.parse(url, '<p>Unavailable</p>')
        card = """<article class="event_item">
        <a href="/ents/event/12/" class="msl_event_name">Clubs Fair</a>
        <p class="msl_event_time">13th January 2027 11am - 12pm</p>
        <p class="msl_event_location">Milton campus</p></article>"""
        row, = self.parse(url, card)
        self.assertEqual(row['municipality'], 'Milton')
        self.assertEqual(row['start'].hour, 11)
        self.assertEqual(row['end'].hour, 12)

    def test_conestoga_recovers_index_and_month_on_transport_failure(self):
        base = 'https://blogs1.conestogac.on.ca/events/'
        month = base + '2027/01/'
        pages = {base+'index.php': f'<a href="{month}">January</a>',
                 month+'index.php': '<tr><th>January 5, 2027</th></tr><tr><td>9:30 a.m.</td>'
                     '<td><a href="session.php">Information Session</a></td><td>Kitchener</td></tr>'}
        def load(url):
            if url.endswith('/'):
                raise SourceError('Publisher request failed') from TimeoutError()
            return pages[url].encode(), url
        row, = waterloo_college_rows({'url': base}, date(2027, 1, 1), date(2027, 2, 1), load)
        self.assertEqual(row['url'], month+'session.php')
        self.assertEqual(row['start'].isoformat(), '2027-01-05T09:30:00-05:00')

    def test_conestoga_keeps_previous_data_on_month_failure(self):
        base = 'https://blogs1.conestogac.on.ca/events/'
        def load(url):
            if url == base:
                return f'<a href="{base}2027/01/">January</a>'.encode(), url
            raise SourceError('Publisher request failed') from TimeoutError()
        with self.assertRaisesRegex(SourceError, '2027/01/ unavailable .*TimeoutError'):
            list(waterloo_college_rows({'url': base}, date(2027, 1, 1), date(2027, 2, 1), load))
