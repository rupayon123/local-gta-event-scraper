import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from refresh import event_opportunity, event_record, refresh, write_digest_snapshots  # noqa: E402


class RefreshTests(unittest.TestCase):
    def test_first_refresh_then_new_events_and_partial_outage(self):
        registry = [
            {"id": name, "name": name, "url": f"https://example.com/{name}", "region": region}
            for name, region in [("city", "Toronto"), ("town", "Peel")]
        ]
        now = datetime(2027, 3, 13, 17, tzinfo=timezone.utc)
        base = {
            "title": "Spring festival",
            "start": "2027-03-15",
            "end": "2027-03-18",
            "allDay": True,
            "venue": "Community Centre",
            "price": "free",
        }
        later = {**base, "title": "Jazz concert", "start": "2027-03-17T18:00:00-04:00", "end": None}

        with TemporaryDirectory() as directory:
            output = Path(directory) / "events.json"
            digest = Path(directory) / "digest-events.json"
            with patch("refresh.fetch_source", side_effect=lambda source, *_: [base, base] if source["id"] == "city" else [base]):
                first = refresh(registry, output, digest, now, 90)
            self.assertEqual(len(first["events"]), 2)
            self.assertEqual(first["events"][0]["localEndDay"], "2027-03-17")
            self.assertTrue(first["events"][0]["seasonal"])
            self.assertEqual(json.loads(digest.read_text())["events"], [])

            def partial(source, *_):
                if source["id"] == "town":
                    raise OSError("temporarily offline")
                return [base, later]

            with patch("refresh.fetch_source", side_effect=partial):
                second = refresh(registry, output, digest, now + timedelta(days=1), 90)
            self.assertEqual(len(second["events"]), 3)
            self.assertEqual(second["sources"][1]["status"], "stale")
            self.assertEqual(second["sources"][1]["lastSuccessAt"], first["updatedAt"])
            self.assertEqual([row["title"] for row in json.loads(digest.read_text())["events"]], ["Jazz concert"])

            before = output.read_bytes()
            with patch("refresh.fetch_source", side_effect=OSError("temporarily offline")):
                with self.assertRaisesRegex(RuntimeError, "Every source failed"):
                    refresh(registry, output, digest, now + timedelta(days=2), 90)
            self.assertEqual(output.read_bytes(), before)

    def test_digest_archives_preserve_the_right_age_for_each_frequency(self):
        now = datetime(2027, 2, 1, 14, 43, tzinfo=timezone.utc)
        events = [
            {"id": str(days), "discoveredAt": (now - timedelta(days=days)).isoformat()}
            for days in (4, 5, 10, 11, 35, 36)
        ] + [{"id": "baseline", "discoveredAt": None}]

        with TemporaryDirectory() as directory:
            digest = Path(directory) / "digest-events.json"
            write_digest_snapshots(digest, events, now)
            for suffix, expected in (
                ("", ["4"]), ("-weekly", ["4", "5", "10"]),
                ("-monthly", ["4", "5", "10", "11", "35"]),
            ):
                with self.subTest(suffix=suffix):
                    path = digest.with_name(f"digest-events{suffix}.json")
                    stored = json.loads(path.read_text())
                    self.assertEqual([event["id"] for event in stored["events"]], expected)

    def test_dedup_preserves_discovery_after_provider_changes(self):
        registry = [
            {"id": name, "name": name, "url": f"https://example.com/{name}", "region": "Toronto"}
            for name in ("one", "two")
        ]
        registry[1]["audiences"] = ["teachers"]
        now = datetime(2027, 12, 1, 12, tzinfo=timezone.utc)
        event = {"title": "Markets", "start": "2027-12-06", "allDay": True}

        with TemporaryDirectory() as directory:
            output = Path(directory) / "events.json"
            digest = Path(directory) / "digest-events.json"
            with patch("refresh.fetch_source", return_value=[event]):
                first = refresh(registry, output, digest, now, 90)
            self.assertEqual(len(first["events"]), 1)
            self.assertEqual(first["events"][0]["sourceId"], "one")
            self.assertEqual(first["events"][0]["audiences"], ["teachers"])
            self.assertIn("educators", first["events"][0]["audienceKeywords"])
            with patch("refresh.fetch_source", side_effect=lambda source, *_: [event] if source["id"] == "two" else []):
                second = refresh(registry, output, digest, now + timedelta(days=1), 90)
            self.assertEqual(len(second["events"]), 1)
            self.assertEqual(second["events"][0]["sourceId"], "two")
            self.assertIsNone(second["events"][0]["discoveredAt"])

    def test_declared_audiences_are_searchable_and_kept_in_digest(self):
        now = datetime(2027, 3, 13, 17, tzinfo=timezone.utc)
        source = {"id": "one", "name": "Organizer", "url": "https://example.com/calendar",
                  "region": "Toronto", "kind": "ics"}
        raw = {"title": "Spring conference", "start": "2027-03-15",
               "audiences": ["doctors", "first responders", "doctors", "unverified"]}
        stop = now.date() + timedelta(days=30)
        ordinary = event_record(raw, source, now.date(), stop)
        self.assertNotIn("audiences", ordinary)
        self.assertNotIn("audienceKeywords", ordinary)

        curated = event_record(raw, {**source, "kind": "curated"}, now.date(), stop)
        self.assertEqual(curated["audiences"], ["first responders", "doctors"])
        self.assertIn("physicians", curated["audienceKeywords"])
        self.assertNotIn("unverified", curated["audienceKeywords"])
        curated["discoveredAt"] = now.isoformat()
        with TemporaryDirectory() as directory:
            digest = Path(directory) / "digest-events.json"
            write_digest_snapshots(digest, [curated], now)
            saved = json.loads(digest.read_text())["events"][0]
        self.assertEqual(saved["audiences"], curated["audiences"])
        self.assertEqual(saved["audienceKeywords"], curated["audienceKeywords"])


    def test_opportunity_inference_avoids_claiming_organizer_invitation(self):
        link = "https://example.com/event"
        source = {"kind": "ics"}
        for title, kind in (
            ("Community Durga Puja", "cultural-festivals"),
            ("Spring Canadian Pet Expo", "pet-shows"),
            ("Drive-through Holiday Lights", "drive-through"),
            ("Vaughan Holiday Market", "holiday-markets"),
            ("Disability Tech Summit", "tech-accessibility"),
            ("Halloween Festival", "halloween"),
        ):
            with self.subTest(title=title):
                record = event_opportunity({}, source, title, "community", link)
                self.assertEqual(record["type"], kind)
                self.assertEqual(record["status"], "review")
                self.assertEqual(record["actionUrl"], link)
        self.assertIsNone(event_opportunity({}, source, "Halloween Storytime", "family", link))


    def test_direct_published_contacts_are_in_brief_metadata(self):
        source = {"id": "one", "name": "Organizer", "url": "https://example.com/calendar",
                  "region": "Toronto", "municipality": "Toronto", "kind": "ics"}
        event = {"title": "Pet Expo", "start": "2027-03-13", "municipality": "Mississauga, ON",
                 "contacts": [{"name": "Exhibitor desk", "email": "expo@example.com",
                               "phone": "905-555-0100 ext. 40", "url": "https://example.com/exhibit"},
                              {"name": "Alternate", "email": "<invalid@example.com>", "phone": "unknown"}]}
        start = datetime(2027, 3, 1).date()
        end = datetime(2027, 4, 1).date()
        record = event_record(event, source, start, end)
        self.assertEqual(record["region"], "Peel")
        self.assertEqual(record["sourceUrl"], source["url"])
        self.assertEqual(record["contacts"][0]["phone"], "905-555-0100 ext. 40")
        self.assertEqual(record["contacts"][1]["email"], "")
        self.assertIsNone(event_record({**event, "municipality": "Vancouver"}, source, start, end))


if __name__ == "__main__":
    unittest.main()
