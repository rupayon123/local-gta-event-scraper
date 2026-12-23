"""Participant information is in the initial HTML, including date-specific figures."""
from pathlib import Path
import sys
import unittest
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "hosting/pages"))
from directory import listing
from event_details import detail


def event(day, attendance=None):
    date = f"2027-04-{day:02}"
    row = dict(id=str(day).zfill(24), title="Spring market", region="Peel", allDay=True,
               start=date, localStartDay=date, localEndDay=date, url=f"https://example.org/{day}")
    if attendance is not None:
        row["attendance"] = attendance
    return row


class AttendanceDirectoryTests(unittest.TestCase):
    def test_counts_on_first_and_recurring_dates(self):
        rows = [event(1, dict(kind="registered", count=43)), event(2, dict(kind="capacity", count=70)),
                event(3)]
        item = ElementTree.fromstring(listing(rows))
        self.assertIn("43", item.find("./a/span/span[@class='entry-attendance']").text)
        repeats = item.findall("./details/ul/li/a/span[@class='entry-attendance']")
        self.assertEqual(len(repeats), 2)
        self.assertIn("70", repeats[0].text)
        self.assertIn("capacit", repeats[0].text.lower())
        self.assertNotIn("43", repeats[1].text)
        self.assertIn("not published", repeats[1].text.lower())
        self.assertEqual(len(item.findall(".//a")), len(rows))

    def test_detail_and_related_events_include_attendance_without_scripts(self):
        event_page = dict(event(1, dict(kind="expected", count=123, sourceUrl="https://example.org/size?a=1&b=2")),
                          opportunity={"type": "community-events"})
        html = detail(event_page, {}, [event(2, dict(kind="rsvp", count=67))])
        self.assertIn("<dt>Attendance</dt>", html)
        self.assertIn("123", html)
        self.assertIn('href="https://example.org/size?a=1&amp;b=2"', html)
        self.assertRegex(html, r'<span class="entry-attendance">[^<]*67')
        event_page["attendance"]["sourceUrl"] = 'javascript:alert(1)'
        self.assertNotIn("javascript:", detail(event_page, {}, []))
