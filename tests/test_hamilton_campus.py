import sys
import unittest
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from hamilton_campus import hamilton_rows


class HamiltonCampusTests(unittest.TestCase):
    def rows(self, host, *pages):
        base = 'https://' + host + '/events/'
        calls = []

        def get(url):
            calls.append(url)
            return pages[len(calls) - 1].encode(), url

        rows = list(hamilton_rows({'url': base}, date(2026, 12, 22), date(2027, 3, 22), get))
        self.assertEqual(len(calls), len(pages))
        return rows

    def test_drupal_local_time_pagination_and_employer_invitation(self):
        card = """<div class="view-id-events">
            <li class="event-list"><h2><a href="/events/orientation-stoney-creek">Academic Orientation Day - Stoney Creek</a></h2>
            <div><time datetime="2027-01-08T09:00:00Z">01/08/2027 9:00 am</time></div> &ndash; 1:00 pm</li>"""
        first = card + '<li class="pager__item--next">'
        second = card.replace('Academic Orientation Day - Stoney Creek', 'Connect to Careers').replace(
            'orientation-stoney-creek', 'career-development/connect-to')
        rows = self.rows('www.mohawkcollege.ca', first, second)
        self.assertEqual(rows[0]['start'], datetime(2027, 1, 8, 9))
        self.assertEqual(rows[0]['end'].hour, 13)
        self.assertEqual(rows[0]['interests'], ['orientation'])
        self.assertEqual(rows[1]['opportunity']['status'], 'organizer-invites')

    def test_university_multiday_dates_and_out_of_region_trips(self):
        card = """<!-- Title --><a href='https://www.redeemer.ca/events/exhibit'>Exhibit</a>
            <!-- Date --><div>November 12, 2026 - January 14, 2027</div>"""
        rows = self.rows('www.redeemer.ca', card + card.replace('Exhibit', 'Royals on the Road'))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['end'], date(2027, 1, 15))

    def test_msa_rolls_year_and_handles_inline_separator(self):
        card = """<article class="msa-event msa-event--list">
            <span class="msa-event__badge-month">Jan</span><span class="msa-event__badge-day">12</span>
            <p><span class="msa-event__meta-item--time">9:00 AM <span class="msa-event__sep">&ndash;</span> 5:00 PM</span></p>
            <h3 class="msa-event__title"><a href="/events/activities">Activities (3 Days)</a></h3></article>"""
        row = self.rows('mohawkstudents.ca', card)[0]
        self.assertEqual(row['start'], datetime(2027, 1, 12, 9))
        self.assertEqual(row['end'], datetime(2027, 1, 14, 17))

    def test_msa_does_not_assume_an_overnight_event(self):
        card = """<article class="msa-event msa-event--list">
            <span class="msa-event__badge-month">Jan</span><span class="msa-event__badge-day">12</span>
            <p><span class="msa-event__meta-item--time">10:00 AM to 4:30 AM</span></p>
            <h3 class="msa-event__title"><a href="/events/social">Social</a></h3></article>"""
        self.assertIsNone(self.rows('mohawkstudents.ca', card)[0]['end'])

    def test_mcmaster_public_calendar(self):
        row = self.rows('news.mcmaster.ca', """<h3 class="card-title mb-3"><a href="/event">Open night</a>
                         </h3><strong>Jan 21, 2027 <br> 5:00PM to 8:00PM</strong>""")[0]
        self.assertEqual(row['start'], datetime(2027, 1, 21, 17))

    def test_mcmaster_libcal_and_student_success(self):
        library = self.rows('libcal.mcmaster.ca', """
            <div class="media s-lc-c-evt"><a href="/event/8888">Workshop</a><span>Online</span>
            <dl><dt>Date:</dt><dd>Thursday, January 7, 2027</dd><dt>Time:</dt><dd>1:00pm - 2:30pm</dd></dl>""")[0]
        self.assertEqual(library['end'], datetime(2027, 1, 7, 14, 30))
        self.assertTrue(library['online'])
        session = self.rows('studentsuccess.mcmaster.ca', """
            <h2 class='card-title-alt card-title'><a href='/exam'>Exam Prep</a></h2>
            <time>November 27, 2026 to December 23, 2026</time>""")[0]
        self.assertEqual(session['end'], date(2026, 12, 24))
