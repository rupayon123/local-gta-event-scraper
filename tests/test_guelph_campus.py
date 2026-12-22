from datetime import date
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from guelph_campus import guelph_rows
from event_sources import SourceError


class GuelphCalendarTests(unittest.TestCase):
    def rows(self, source_id, html='', **extra):
        base = 'https://www.uoguelph.ca/employers'
        source = dict(id=source_id, url=base, kind='guelph-campus', **extra)
        return list(guelph_rows(source, date(2026, 12, 22), date(2027, 12, 22),
                                lambda url: (html.encode(), url)))

    def test_same_event_has_separate_dated_club_sessions(self):
        card = """<li class="csa-ev-item" data-day="2027-01-{day}">
        <span class="csa-ev-host">CSA Clubs</span>
        <h3 class="csa-ev-title"><a href="https://csaonline.ca/events/clubs-days/">Clubs Days</a></h3>
        <span class="csa-ev-time"><svg></svg>10 AM – 4 PM</span>
        <span class="csa-ev-where">University Centre Courtyard</span></li>"""
        rows = self.rows("uog-csa", card.format(day=18) + card.format(day=19))
        self.assertEqual([r["start"].day for r in rows], [18, 19])
        self.assertEqual(rows[0]["start"].hour, 10)
        self.assertEqual(rows[1]["end"].hour, 16)
        self.assertTrue(rows[1]["contacts"])
        self.assertNotIn("opportunity", rows[0])

    def test_dated_employer_sessions_only_and_no_kitchener_fair(self):
        content = """<h1>Job and Career Fairs</h1><ul>
        <li class="uofg-list-item test"><a href="/job-fair"><strong>Experience Guelph Job Fair</strong></a>
        Wednesday, January 13 &amp; Thursday, January 14, 2027</li>
        <li class="uofg-list-item"><a href="/other">Another Fair</a>March 2027</li>
        <li class="uofg-list-item"><a href="/p4e">P4E Job Fair</a>February 3, 2027</li></ul>"""
        rows = self.rows("uog-employers", content, verifiedSessions={
            '2027-01-13': dict(title='Experience Guelph Job Fair', start='11:30', end='14:30',
                               detail='Paid registration', venue='Courtyard'),
            '2027-01-14': dict(title='Not this event'),
        })
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["start"].isoformat(), '2027-01-13T11:30:00-05:00')
        self.assertEqual(rows[1]['start'], date(2027, 1, 14))
        self.assertEqual(rows[0]['opportunity']['actionUrl'], 'https://www.uoguelph.ca/job-fair')

    def test_club_calendar_api_retains_dates_contact_and_venue_after_archive_failure(self):
        source = dict(id='uog-csa', url='https://csaonline.ca/events/')
        event = dict(title='Clubs Days', url='/events/clubs-days/', where='University Center Courtyard',
                     time='10 AM – 4 PM', day='2027-01-18', host='CSA Clubs', id=7301)
        def load(url):
            if url == source['url']:
                raise SourceError('Publisher returned HTTP 403')
            self.assertEqual(url, 'https://csaonline.ca/wp-json/csa/v1/events?from=2026-12-22&to=2027-12-22')
            return json.dumps([event, dict(event, where='Virtual')]).encode(), url
        row, = guelph_rows(source, date(2026, 12, 22), date(2027, 12, 22), load)
        self.assertEqual(row['venue'], event['where'])
        self.assertEqual(row['url'], 'https://csaonline.ca/events/clubs-days/')
        self.assertEqual(row['start'].isoformat(), '2027-01-18T10:00:00-05:00')
        self.assertEqual(row['end'].hour, 16)
        self.assertEqual(row['contacts'][0]['email'], 'csaclubs@uoguelph.ca')
        self.assertNotIn('externalId', row)

    def test_failed_club_archive_and_empty_feed_do_not_overwrite_last_success(self):
        with self.assertRaises(SourceError):
            self.rows('uog-csa', '[]')

    def test_fair_dates_in_serialized_page_and_missing_markup(self):
        item = '<li data-list-item-id="x"><a href="/winter">Winter Job Fair</a>January 7, 2027</li>'
        page = 'Job and Career Fairs<script>self.__next_f.push(' + json.dumps([1, item]) + ')</script>'
        row, = self.rows("uog-employers", page)
        self.assertEqual(row["start"], date(2027, 1, 7))
        with self.assertRaises(SourceError):
            self.rows("uog-employers", "Job and Career Fairs<script>invalid</script>")

    def test_main_calendar_rejects_offsite_online_and_missing_city(self):
        programs = [
            dict(title='Owl Prowl', venue='Arboretum', municipality='Guelph'),
            dict(title='Owl Program (Virtual)', venue='Arboretum', municipality='Guelph'),
            dict(title='Job fair', venue='Bingemans', municipality='Kitchener'),
            dict(title='Another session', venue='Unknown', municipality=None),
        ]
        with patch('guelph_campus._tribe_rows', return_value=programs):
            rows = self.rows('uog-events', arboretumContacts=[dict(role='Workshop registration')])
        self.assertEqual([r['title'] for r in rows], ['Owl Prowl'])
        self.assertEqual(rows[0]['contacts'][0]['role'], 'Workshop registration')
