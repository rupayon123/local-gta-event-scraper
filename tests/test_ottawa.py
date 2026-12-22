"""Exercise location, date and publication checks without contacting the publisher."""
import json
import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from event_sources import SourceError, _normalize
from ottawa_source import ottawa_rows

SOURCE = {"url": "https://www.ottawafestivals.ca/calendar", "kind": "ottawa-festivals"}
SAMPLE = {
    "address": {"city": "Ottawa", "subdivision": "ON", "formatted": "100 Example St, Nepean, ON"},
    "title": "Adventure show", "location": "Nepean Sportsplex", "eventStartDate": "2027-04-24",
    "eventEndDate": "2027-04-25", "link-event-calendar-1-title": "/calendar/adventure",
    "emailAddress": "hello@example.org", "phoneNumber": "613-555-0111", "specialDetails": ["Free Event"],
}


def fixture(*records):
    collection = {str(index): row for index, row in enumerate(records)}
    store = {"recordsByCollectionId": {"EventCalendar": collection}}
    data = {"appsWarmupData": {"dataBinding": {"dataStore": store}}}
    html = '<script id="wix-warmup-data">' + json.dumps(data) + '</script><a href="/calendar/adventure">Adventure</a>'
    return lambda url: (html.encode(), url)


class OttawaTests(unittest.TestCase):
    def test_ottawa_only_and_visible_link(self):
        other = dict(SAMPLE, address={"city": "Gatineau", "subdivision": "QC"})
        unpublished = {**SAMPLE, "link-event-calendar-1-title": "/calendar/no-link"}
        rows = list(ottawa_rows(SOURCE, fixture(SAMPLE, other, unpublished)))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["municipality"], "Nepean")
        self.assertEqual(rows[0]["end"], date(2027, 4, 26))
        self.assertEqual(rows[0]["price"], "free")
        self.assertEqual(rows[0]["contacts"][0]["email"], "hello@example.org")

    def test_toronto_time_and_event_link(self):
        event = dict(SAMPLE, startTime="10:00:00.000", endTime="17:00:00.000")
        raw = next(ottawa_rows(SOURCE, fixture(event)))
        row = _normalize(raw, SOURCE, SOURCE["url"], date(2027, 1, 1), date(2027, 6, 1))
        self.assertEqual(row["start"], "2027-04-24T10:00:00-04:00")
        self.assertEqual(row["end"], "2027-04-25T17:00:00-04:00")
        self.assertEqual(row["url"], "https://www.ottawafestivals.ca/calendar/adventure")

    def test_page_change_is_reported(self):
        with self.assertRaises(SourceError):
            list(ottawa_rows(SOURCE, lambda url: (b"<html>Unavailable</html>", url)))

    def test_convention_requires_explicit_year_and_publisher_url(self):
        card = ('<a href="https://rogers-centreottawa.ca/events/show">'
                '<p class="pl-cards__eyebrow h4 font--red">Jan 25-27</p>'
                '<h3 class="pl-cards__card-title">Conference 2027</h3></a>')
        html = card + card.replace("2027", "") + card.replace("Conference", "Virtual conference")
        source = {"id": "ottawa-conventions", "url": "https://rogers-centreottawa.ca/attendees/events"}
        rows = list(ottawa_rows(source, lambda url: (html.encode(), url)))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["start"], date(2027, 1, 25))
        self.assertEqual(rows[0]["end"], date(2027, 1, 28))
