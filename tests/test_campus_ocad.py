import base64
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from campus_ocad import ocad_rows
from event_sources import SourceError


class OcadTests(unittest.TestCase):
    def setUp(self):
        self.url = "https://www.ocadu.ca/events"
        self.card = '<div class="news-title"><a href="/events-and-exhibitions/gradex">GradEx</a></div>'
        self.ics = ("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\n"
                    "DTSTART:20270505T040000Z\r\nDTEND:20270510T035959Z\r\n"
                    "END:VEVENT\r\nEND:VCALENDAR")
        self.detail = ('<h1>GradEx</h1><label class="location">Great Hall</label>100 McCaul St.</div>'
                       '<a href="data:text/calendar;charset=utf8;base64,{}">Add to Calendar</a>')

    def rows(self):
        def load(url):
            if url == self.url:
                return self.card.encode(), url
            self.assertEqual(url, "https://www.ocadu.ca/events-and-exhibitions/gradex")
            return self.detail.format(base64.b64encode(self.ics.encode()).decode()).encode(), url
        return ocad_rows({"url": self.url}, load)

    def test_multiday_and_external_link(self):
        self.card += self.card.replace('href="/', 'href="https://outside.example/')
        rows = self.rows()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["start"].isoformat(), "2027-05-05")
        self.assertEqual(rows[0]["end"].isoformat(), "2027-05-10")

    def test_local_time_and_outside_city(self):
        self.ics = self.ics.replace("040000Z", "170000Z").replace("10T035959Z", "05T200000Z")
        self.assertEqual(self.rows()[0]["start"].isoformat(), "2027-05-05T13:00:00-04:00")
        self.detail = self.detail.replace("100 McCaul St.", "Windsor, Ontario")
        with self.assertRaises(SourceError):
            self.rows()

    def test_student_union_excludes_past_cards(self):
        card = ('<a href="/events-collection/social"><div class="special-text">Jan 15, 2027</div>'
                '<h2>Meet &amp; Greet</h2></a>')
        body = card + '<div class="group-header-wrapper past-events"></div>' + card
        def load(url):
            text = body if url == self.url else "3:00 PM – 6:00 PM at 115 McCaul Street."
            return text.encode(), url
        rows = ocad_rows({"url": self.url, "studentUnion": True}, load)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["title"], "Meet & Greet")
        self.assertEqual(rows[0]["end"].isoformat(), "2027-01-15T18:00:00-05:00")
