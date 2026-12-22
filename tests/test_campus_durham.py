import json
from datetime import date
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from campus_durham import _student_union, _ontario_tech, durham_rows
from event_sources import SourceError


class StudentActivities(unittest.TestCase):
    def test_otsu_uses_local_date_and_public_campus_slots(self):
        row = {"_type": "event", "slug": {"current": "winter-fest"},
               "startDate": "2027-01-20T01:00:00Z", "title": "Winter Fest",
               "timesPlaces": [{"campus": "North", "startDate": "2027-01-20T01:00:00Z"},
                               {"campus": "Off-site"}]}
        chunk = json.dumps({"events": [row, dict(row, hidden=True)]})
        page = "self.__next_f.push(" + json.dumps([1, chunk]) + ")"
        events = list(_student_union(page.encode()))
        self.assertEqual(len(events), 1)
        self.assertTrue(events[0]["url"].endswith("/2027/01/19/winter-fest"))
        with self.assertRaises(SourceError):
            list(_student_union(b"no calendar here"))

    def test_university_excludes_courses_and_preserves_inclusive_span(self):
        row = {"title": "Welcome week", "allDay": "true", "filter2": ["Current students"],
               "startDate": "2027-01-11T23:59-0500", "endDate": "2027-01-13T23:59-0500"}
        data = {"events": [row, dict(row, filter1=["Academic schedule"]), dict(row, filter2=["Employees"])]}
        events = list(_ontario_tech(json.dumps(data)))
        self.assertEqual([e["end"] for e in events], [date(2027, 1, 14)])

    def test_college_rejects_deadlines_and_matches_whitby(self):
        rows = [{"title": t, "venue": "", "municipality": None} for t in
                ["Final grades", "Whitby Campus Club Fair", "Registration opens"]]
        with patch("campus_durham._tribe_rows", return_value=rows):
            events = list(durham_rows({"url": "https://durhamcollege.ca/"}, None, None, None))
        self.assertEqual([e["municipality"] for e in events], ["Whitby"])
