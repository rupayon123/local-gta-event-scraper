import json
import sys
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from event_dedup import deduplicate
from refresh import event_record, normalized, write_digest_snapshots


class CampusScopeTests(unittest.TestCase):
    def listing(self, title, **args):
        raw = dict(title=title, start="2027-01-19", end="2027-01-20",
                   venue="Room 7", url="https://example.org/frosh-week")
        source = dict(id="school", name="Student union", kind="ics", url="https://example.org",
                      region="Toronto", municipality="Toronto", audiences=["post-secondary students"])
        return event_record(raw, {**source, **args}, date(2027, 1, 1), date(2027, 2, 1))

    def test_student_interest_does_not_introduce_unverified_schools(self):
        event = self.listing("Volunteer orientation")
        self.assertNotIn("campus", event)
        self.assertNotIn("orientation", event.get("interests", []))
        self.assertIn("post-secondary students", event["audiences"])

    def test_welcome_event_is_not_automatically_an_opportunity(self):
        for name in ["Frosh Week", "Frosh Winterverse", "YFS Frost Week", "Student orientation", "Welcome Days"]:
            event = self.listing(name, campus="York University")
            self.assertIn("orientation", event["interests"])
            self.assertIsNone(event["opportunity"])

    def test_contacts_and_campus_reach_all_three_digests(self):
        event = self.listing("Welcome Booth", campus="York University",
                             contacts=[dict(role="Student union", email="events@example.org")])
        now = datetime(2027, 1, 1, tzinfo=timezone.utc)
        event["discoveredAt"] = now.isoformat()
        with TemporaryDirectory() as tmp:
            write_digest_snapshots(Path(tmp) / "events.json", [event], now)
            for name in ["events.json", "events-weekly.json", "events-monthly.json"]:
                row = json.loads((Path(tmp) / name).read_text())["events"][0]
                self.assertEqual(row["campus"], "York University")
                self.assertEqual(row["contacts"][0]["email"], "events@example.org")
                self.assertIn("orientation", row["interests"])

    def test_deduplicate_same_organizer_url_and_dates_only(self):
        a = self.listing("Welcome Booth", campus="York University")
        b = dict(a, id="alternate", sourceId="lead-week", venue="Building A")
        self.assertEqual(list(deduplicate([a, b], normalized)), [b])
        b["url"] = "https://example.org/other-event"
        self.assertEqual(len(list(deduplicate([a, b], normalized))), 2)
