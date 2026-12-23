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
    def test_closures_and_cancelled_programs_are_not_events(self):
        from event_sources import _normalize
        def listing(title, name="Public Library"):
            return _normalize({"title": title, "start": "2026-12-25", "url": "https://example.com/holiday"},
                              {"name": name, "url": "https://example.com/"}, "https://example.com/",
                              datetime(2026, 12, 1).date(), datetime(2027, 1, 5).date())
        for title in ("Christmas Closure", "HAPPY HOLIDAYS (CLOSED)", "NEW YEAR’S DAY - All Locations Closed",
                      "New Year's Day", "*Cancelled* Teen Meetup", "Holiday Closures and Reduced Hours"):
            self.assertIsNone(listing(title), title)
        self.assertIsNotNone(listing("Christmas Day Concert"))
        self.assertIsNotNone(listing("New Year Day", "Community temple"))

    def test_themuseum_skips_schedule_notices_and_keeps_actual_programs(self):
        from event_sources import _normalize
        def listing(title, source="kitchener-themuseum"):
            return _normalize({"title": title, "start": "2026-12-31", "url": "https://example.org/event/"},
                              {"id": source}, "https://example.org/", datetime(2026, 12, 1).date(),
                              datetime(2027, 1, 5).date())
        for title in ("THEMUSEUM is Closed Today", "Winter Break Hours", "New Years Eve", "New Years Day",
                      "THEMUSEUM Holiday Hours", "March Break Hours", "Closed for maintenance"):
            self.assertIsNone(listing(title), title)
        for title in ("Noon Year 2027", "Museum After Hours", "New Year’s Eve Party", "StarLab Star Show"):
            self.assertIsNotNone(listing(title), title)
        self.assertIsNotNone(listing("New Years Eve", "city-waterfront"))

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
        registry[1]["winterHoliday"] = True
        registry[1]["interests"] = ["light-shows"]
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
            self.assertTrue(first["events"][0]["winterHoliday"])
            self.assertTrue(first["events"][0]["seasonal"])
            self.assertEqual(first["events"][0]["interests"], ["light-shows", "markets", "seasonal"])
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
               "audiences": ["doctors", "first responders", "doctors", "unverified"],
               "interests": ["accessibility", "unverified", "accessibility", "technology"]}
        stop = now.date() + timedelta(days=30)
        ordinary = event_record(raw, source, now.date(), stop)
        self.assertNotIn("audiences", ordinary)
        self.assertNotIn("audienceKeywords", ordinary)
        self.assertEqual(ordinary["interests"], [])

        curated = event_record(raw, {**source, "kind": "curated"}, now.date(), stop)
        self.assertEqual(curated["audiences"], ["first responders", "doctors"])
        self.assertEqual(curated["interests"], ["technology", "accessibility"])
        self.assertIn("physicians", curated["audienceKeywords"])
        self.assertNotIn("unverified", curated["audienceKeywords"])
        curated["discoveredAt"] = now.isoformat()
        with TemporaryDirectory() as directory:
            digest = Path(directory) / "digest-events.json"
            write_digest_snapshots(digest, [curated], now)
            saved = json.loads(digest.read_text())["events"][0]
        self.assertEqual(saved["audiences"], curated["audiences"])
        self.assertEqual(saved["audienceKeywords"], curated["audienceKeywords"])
        self.assertEqual(saved["interests"], curated["interests"])

    def test_topics_do_not_confuse_the_venue_or_access_details_with_the_event(self):
        source = {"id": "city", "name": "City", "url": "https://example.com/", "region": "Toronto"}
        start = datetime(2026, 10, 1).date()
        for title, interests in (
            ("Halloween Night Market", ["halloween", "markets", "seasonal"]),
            ("Open Banking Expo 2027", ["technology", "conventions", "finance"]),
            ("Youth Guide to Financial Literacy", ["finance"]),
            ("Budgeting and Saving", ["finance"]),
            ("Investing 101", ["finance"]),
            ("LSP: Income Tax Information Session", ["finance"]),
            ("Startup Financing Workshop", ["finance"]),
            ("Financial District Architecture", []),
            ("Capital Markets", ["finance"]),
            ("Port Credit Harbour Exploration", []),
            ("Community Food Bank", []),
            ("Creating a Money Plan", ["finance"]),
            ("Fintech Summit", ["technology", "finance"]),
            ("Haunted Forest", ["halloween", "seasonal"]),
            ("Durga Puja", ["religion", "culture", "seasonal"]),
            ("Durga Pujo", ["religion", "culture", "seasonal"]),
            ("Interfaith gathering", ["religion"]),
            ("Reviving the Islamic Spirit Convention", ["religion", "culture", "conventions"]),
            ("Eid Bazaar", ["religion", "culture", "markets", "seasonal"]),
            ("Vaisakhi Parade", ["religion", "culture", "seasonal"]),
            ("Pet Expo", ["pets", "conventions"]),
            ("Tech Showcase", ["technology"]),
            ("Robotics and AI Summit", ["technology"]),
            ("Conference on Assistive Technology", ["technology", "accessibility"]),
            ("Disability Conference", ["accessibility"]),
            ("Disability Support Group", ["accessibility"]),
            ("Drive-through Light Show", ["light-shows"]),
            ("Movie night with wheelchair access", []),
            ("Tech help at the library", []),
            ("Canadian Job Market Trends", []),
            ("A Christmas Carol", ["seasonal"]),
            ("Poetry workshop with Laboni Islam", []),
            ("Blind Date with a Book", []),
        ):
            with self.subTest(title=title):
                raw = {"title": title, "start": "2026-10-18", "accessibility": True,
                       "venue": "Church Street Convention Centre",
                       "description": "Wheelchair access. Contact us for accessibility details."}
                row = event_record(raw, source, start, start + timedelta(days=30))
                self.assertEqual(row["interests"], interests)
                self.assertTrue(row["accessibility"])
                self.assertEqual(row["seasonal"], "seasonal" in interests)

    def test_scraped_audiences_require_a_named_group(self):
        source = {"id": "city", "name": "City", "url": "https://example.com/", "region": "Toronto"}
        start = datetime(2027, 1, 1).date()
        for title, expected in (
            ("First responders’ appreciation night", ["first responders"]),
            ("Emergency Services Career Expo", ["first responders"]),
            ("Teachers’ Conference", ["teachers"]),
            ("Training for educators", ["teachers"]),
            ("University Student Networking", ["post-secondary students"]),
            ("Post-secondary student orientation", ["post-secondary students"]),
            ("Nursing Student Career Fair", ["post-secondary students"]),
            ("Family Physician Summit", ["doctors"]),
            ("Nurse Practitioner Conference", ["nurses"]),
            ("Meet a Police Officer", []),
            ("Thank You Teacher Apples", []),
            ("After-school Reading Club for Students", []),
            ("Coding Workshop with Ontario Tech University (Grades 5-8)", []),
            ("Nursing Home Open House", []),
            ("Support for nursing mothers", []),
        ):
            with self.subTest(title=title):
                row = event_record({"title": title, "start": "2027-01-03"}, source, start, start + timedelta(days=5))
                self.assertEqual(row.get("audiences", []), expected)

    def test_winter_holidays_are_distinct_from_other_seasons_and_retained_in_digests(self):
        source = {"id": "city", "name": "City", "url": "https://example.com/", "region": "Toronto"}
        now = datetime(2026, 10, 1, tzinfo=timezone.utc)
        rows = []
        for title, expected in (
            ("Vaughan Celebrates Winterfest", True),
            ("The Distillery Winter Village", True),
            ("Holiday Market", True),
            ("Drive-through Holiday Lights", True),
            ("Festival of Lights", True),
            ("Kwanzaa Celebration", True),
            ("Hanukkah Festival", True),
            ("Lunar New Year Gala", True),
            ("Halloween Festival", False),
            ("Christmas Day – All Locations Closed", False),
            ("New Year’s Eve", False),
            ("Winter 2027 Student and Employer Networking", False),
            ("Conference at Holiday Inn", False),
            ("Winter Light: The Memoir of a Child", False),
        ):
            with self.subTest(title=title):
                row = event_record({"title": title, "start": "2026-12-20"}, source,
                                   now.date(), now.date() + timedelta(days=90))
                self.assertEqual(row.get("winterHoliday", False), expected)
                if expected:
                    self.assertTrue(row["seasonal"])
                    rows.append({**row, "discoveredAt": now.isoformat()})
        with TemporaryDirectory() as directory:
            digest = Path(directory) / "digest-events.json"
            write_digest_snapshots(digest, rows, now)
            for suffix in ("", "-weekly", "-monthly"):
                path = digest.with_name(f"digest-events{suffix}.json")
                saved = json.loads(path.read_text())["events"]
                self.assertEqual(len(saved), len(rows))
                self.assertTrue(all(item["winterHoliday"] for item in saved))
                self.assertTrue(all("seasonal" in item["interests"] for item in saved))


    def test_opportunity_inference_avoids_claiming_organizer_invitation(self):
        link = "https://example.com/event"
        source = {"kind": "ics"}
        for title, kind in (
            ("Community Durga Puja", "cultural-festivals"),
            ("Spring Canadian Pet Expo", "pet-shows"),
            ("Drive-through Holiday Lights", "drive-through"),
            ("Vaughan Holiday Market", "holiday-markets"),
            ("Disability Tech Summit", "tech-accessibility"),
            ("Assistive Technology Showcase", "tech-accessibility"),
            ("Reviving the Islamic Spirit Convention", "cultural-festivals"),
            ("Halloween Festival", "halloween"),
            ("Winter Bookish Market", "holiday-markets"),
            ("Startup Pitch Events Toronto", "tech-accessibility"),
            ("Alumni Gala", "community-events"),
            ("hEDGE Financial Services Conference 2027", "public-expos"),
            ("2027 National Mortgage Conference", "public-expos"),
            ("Canadian Reinsurance Conference", "public-expos"),
            ("Holiday Lights by the Lake", "community-events"),
        ):
            with self.subTest(title=title):
                record = event_opportunity({}, source, title, "community", link)
                self.assertEqual(record["type"], kind)
                self.assertEqual(record["status"], "review")
                self.assertEqual(record["actionUrl"], link)
        self.assertIsNone(event_opportunity({}, {"name": "Ajax Public Library"}, "Science Fair How To", "learning", link))
        self.assertIsNone(event_opportunity({}, source, "Halloween Storytime", "family", link))
        self.assertIsNone(event_opportunity({}, {"name": "Ajax Public Library"},
                                            "Financial Literacy Workshop", "learning", link))
        self.assertIsNone(event_opportunity({}, source, "Tax Clinic", "community", link))
        mtcc = {"id": "metro-toronto-convention-centre"}
        conference = event_opportunity({}, mtcc, "Real Capital 2027", "community", link)
        self.assertEqual(conference["type"], "public-expos")
        self.assertEqual(conference["status"], "review")
        self.assertIsNone(event_opportunity({}, source, "Real Capital 2027", "community", link))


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
