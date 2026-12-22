import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from campus_colleges import college_rows


class CollegeCalendarTests(unittest.TestCase):
    def rows(self, host, body, **extra):
        source = dict(url="https://" + host + "/", **extra)
        return list(college_rows(source, date(2027, 1, 1), date(2027, 2, 1),
                                 lambda url: (body.encode(), url)))

    def test_drupal_local_times(self):
        rows = self.rows("www.georgebrown.ca", """
            <div class="description-wrapper">
            <time datetime="2027-01-06T16:00:00Z">January 6, 2027, 11:00 a.m.</time>
            <time datetime="2027-01-06T14:00:00Z">02:00 p.m.</time>
            <a href="/event/orientation">Winter Orientation</a>
            <div class="views-field-field-description"><div>St. James — January 6</div></div>
            </div>""")
        self.assertEqual(rows[0]["start"].hour, 11)
        self.assertEqual(rows[0]["end"].hour, 14)
        self.assertEqual(rows[0]["venue"], "St. James Campus")

    def test_unpadded_eventon_dates(self):
        rows = self.rows("ccsai.ca", """
            <script type="application/ld+json">
            [{"@type":"Event","name":"Club Fest 📍Progress Campus","startDate":"2027-1-8T11:00-5:00"},
             {"@type":"Event","name":"Applications Open","startDate":"2027-1-9T11:00-5:00"}]
            </script>""")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["start"].isoformat(), "2027-01-08T11:00:00-05:00")
        self.assertEqual(rows[0]["venue"], "Progress Campus")

    def test_ssf_numeric_timezone(self):
        rows = self.rows("ssfinc.ca", """BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
UID:4
SUMMARY:Welcome Day
DTSTART;TZID=+00:00:20270111T120000
DTEND;TZID=+00:00:20270111T160000
URL:https://ssfinc.ca/events/welcome-day/
END:VEVENT
END:VCALENDAR""", campusVenue="Newnham Campus")
        self.assertEqual(rows[0]["start"].hour, 12)
        self.assertEqual(rows[0]["venue"], "Newnham Campus")

    def test_bad_end_does_not_become_start_or_duplicate_an_untimed_listing(self):
        rows = self.rows("ssfinc.ca", """BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
UID:5
SUMMARY:Frosh Week
DTSTART;TZID=+00:00:20270119T123000
DTEND;TZID=+00:00:20270119T023000
END:VEVENT
BEGIN:VEVENT
UID:6
SUMMARY:Frosh Week
DTSTART;VALUE=DATE:20270119
DTEND;VALUE=DATE:20270120
END:VEVENT
BEGIN:VEVENT
UID:7
SUMMARY:Niagara Falls Trip
DTSTART;VALUE=DATE:20270120
END:VEVENT
END:VCALENDAR""", id="seneca-ssf-king")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['start'].hour, 12)
        self.assertEqual(rows[0]['start'].minute, 30)
