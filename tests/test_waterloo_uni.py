"""Public feed parsing, local dates, pagination and institution-specific filters."""

from datetime import date
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from event_sources import SourceError
from waterloo_uni import _schedule, waterloo_rows


class WaterlooUniversityTests(unittest.TestCase):
    source = {"id": "uw-career", "url": "https://uwaterloo.ca/career-development/events"}
    start = date(2026, 12, 22)
    end = date(2027, 5, 10)

    def test_all_day_end_is_exclusive_and_local_clock_observes_daylight_saving(self):
        begin, end = _schedule("Friday, March 12, 2027 - Sunday, March 14, 2027 (all day)")
        self.assertEqual((begin, end), (date(2027, 3, 12), date(2027, 3, 15)))
        begin, end = _schedule("Friday, March 19, 2027 12:00 pm - 3:30 pm EDT (GMT -04:00)")
        self.assertEqual(begin.isoformat(), "2027-03-19T12:00:00-04:00")
        self.assertEqual(end.hour, 15)

    def test_career_fair_not_preparation_session_and_location_from_detail(self):
        def load(url, *, allowed_hosts):
            self.assertEqual(allowed_hosts, {"uwaterloo.ca"})
            if "page=0" in url:
                return b"""<div class="card__date"><span class="uw-date">
                     Friday, January 22, 2027 10:00 am - 12:00 pm EST (GMT -05:00)</span></div>
                     <h2 class="card__title"><a href="/career-development/events/prep">
                     Preparing for the P4E job fair</a></h2>
                     <div class="card__content">Preparation</div>
                     <a class="pager__link--next">Next</a>""", url
            if "page=1" in url:
                return b"""<div class="card__date"><span class="uw-date">
                     Wednesday, February 3, 2027 9:30 am - 3:30 pm EST (GMT -05:00)</span></div>
                     <h2 class="card__title"><a href="/career-development/events/p4e-job-fair">
                     P4E Job Fair</a></h2>
                     <div class="card__content">Hiring fair</div>""", url
            self.assertTrue(url.endswith("/p4e-job-fair"))
            return b"""<div class="card__address"><span>Location Address:</span>
                      Bingemans <br/>425 Bingemans Centre Dr<br/>Kitchener, ON, CA</div>""", url

        events = list(waterloo_rows(self.source, self.start, self.end, load))
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["municipality"], "Kitchener")
        self.assertIn("Bingemans", events[0]["venue"])
        self.assertIn("fair-registration", events[0]["opportunity"]["actionUrl"])

    def test_empty_term_is_distinct_from_broken_calendar(self):
        def rows(body):
            return list(waterloo_rows(self.source, self.start, self.end, lambda url, **kw: (body, url)))
        self.assertEqual(rows(b"No events found using the current filter settings."), [])
        with self.assertRaises(SourceError):
            rows(b"<h1>Unavailable</h1>")

    @patch("waterloo_uni._tribe_rows")
    def test_welcome_partnership_is_separate_from_other_student_events(self, tribe):
        tribe.return_value = [
            {"venue": "SLC Great Hall", "title": "First Day Bites", "tags": ["Welcome Week"]},
            {"venue": "Hagey Hall", "title": "Mock Trial", "tags": []},
            {"venue": "", "title": "Texas Invitational", "tags": []},
        ]
        source = {"url": "https://wusa.ca/wp-json/tribe/events/v1/events"}
        events = list(waterloo_rows(source, self.start, self.end, None))
        self.assertEqual(len(events), 2)
        self.assertIn("orientation", events[0]["interests"])
        self.assertEqual(events[0]["contacts"][0]["email"], "partnerships@wusa.ca")
        self.assertNotIn("opportunity", events[1])
