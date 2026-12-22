import json
from datetime import date
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from event_sources import SourceError, _normalize  # noqa: E402
from toronto_festivals import _contacts, _records, festival_rows  # noqa: E402


class FestivalTests(unittest.TestCase):
    def test_split_utf8_empty_and_truncated_archives(self):
        rows = [{"name": "Fête"}, {"name": "メープル", "extra": [1, 2]}]
        data = json.dumps({"value": rows}, ensure_ascii=False).encode()
        self.assertEqual(list(_records(data[i:i+1] for i in range(len(data)))), rows)
        self.assertEqual(list(_records([b'{"value":[]}' ])), [])
        for body in (data[:-1], data[:-10], b'{"value":[{},]}', b'{"other":[]}'):
            with self.assertRaises(SourceError):
                list(_records([body]))

    def test_public_organizer_and_ticket_channels_remain_distinct(self):
        item = {
            "__Owner": "Private submitter",
            "partnerships": [
                {"value": "event_supported_by", "text": "Supporter"},
                {"value": "event_presented_by", "text": "Presenter"},
                {"value": "event_produced_by", "text": "Producer"},
            ],
            "event_email": "office@example.org", "event_telephone": "416-555-0100",
            "event_telephone_ext": "73", "event_website": "example.org/shows",
            "ticket_email": "tickets@example.org",
        }
        rows = _contacts(item, "https://example.org/calendar")
        self.assertEqual(rows[0]["name"], "Producer")
        self.assertEqual(rows[0]["phone"], "416-555-0100 ext 73")
        self.assertEqual(rows[0]["url"], "https://example.org/shows")
        self.assertEqual(rows[1]["name"], "")
        self.assertEqual(rows[1]["email"], "tickets@example.org")
        item["partnerships"] = item["partnerships"][:1]
        self.assertEqual(_contacts(item, "https://example.org")[0]["name"], "")

    def test_official_venue_contact_when_only_a_link_was_submitted(self):
        item = {"event_website": "https://example.org/exhibit",
                "event_locations": [{"location_name": "  Clark Centre for the Arts "}]}
        rows = _contacts(item, "https://example.org")
        self.assertEqual(rows[0]["role"], "Venue bookings")
        self.assertEqual(rows[0]["email"], "cca@toronto.ca")
        self.assertEqual(rows[0]["phone"], "416-396-4800")
        self.assertEqual(rows[1]["url"], "https://example.org/exhibit")
        item["event_locations"].append({"location_name": "Another gallery"})
        self.assertEqual(len(_contacts(item, "https://example.org")), 1)
        item["event_locations"] = [{"location_name": "Another Clark Centre for the Arts"}]
        self.assertEqual(len(_contacts(item, "https://example.org")), 1)

    def test_calendar_deduplication_and_contacts(self):
        source = {"url": "https://example.org/archive", "pageUrl": "https://example.org/calendar/"}
        span = {"event_frequency": "Single Date", "startdate": "2026-12-20",
                "enddate": "2026-12-25", "allday_chk": "Yes"}
        base = {"event_status": "Approved", "event_name": "Winter Market",
                "submission_id": "festival", "event_email": "events@example.org",
                "ticket_telephone": "416-555-0123", "instagram_url": "@festival",
                "facebook_url": "https://example.org/foo",
                "event_locations": [{"location_name": "Square", "location_dates": json.dumps([span])}]}
        weekly = {"event_frequency": "Weekly", "starttime": "12:00 PM", "endtime": "02:00 PM"}
        series = {**base, "submission_id": "weekly", "event_name": "Craft Workshops",
                  "event_locations": [{"location_name": "Hall", "location_dates": json.dumps([weekly])}]}
        data = [{**base, "calendar_date": f"2026-12-{day}T00:00:00-05:00"} for day in (22, 23)]
        data += [{**series, "calendar_date": f"2026-12-{day}T12:00:00-05:00"} for day in (15, 22, 29)]
        data += [{**data[0], "submission_id": "other", "event_status": "Cancelled"}]
        start, end = date(2026, 12, 22), date(2026, 12, 31)
        with patch("toronto_festivals._chunks", return_value=[json.dumps({"value": data}).encode()]):
            rows = [_normalize(row, source, source["url"], start, end)
                    for row in festival_rows(source, start, end)]
        self.assertEqual(len(rows), 3)
        self.assertEqual((rows[0]["start"], rows[0]["end"]), ("2026-12-20", "2026-12-26"))
        self.assertEqual(rows[0]["url"], "https://example.org/calendar/?event_id=festival")
        self.assertEqual([c["role"] for c in rows[0]["contacts"]], ["Event inquiries", "Tickets", "Instagram"])
        self.assertEqual(rows[1]["end"], "2026-12-22T14:00:00-05:00")
        self.assertEqual(rows[2]["start"], "2026-12-29T12:00:00-05:00")

    def test_single_overnight_bookings_and_distinct_shows_at_the_same_hour(self):
        source = {"url": "https://example.org/archive", "pageUrl": "https://example.org/calendar/"}
        data = []
        for name, hour, endtime in (("Tranzac", 21, "03:00 AM"), ("Waterfront", 22, "01:00 AM"),
                                    ("Distillery", 22, "12:15 AM"), ("Theatre", 19, "09:00 PM")):
            repeated = name == "Theatre"
            slot = {"event_frequency": "Weekly" if repeated else "Single Date",
                    "startdate": "2026-12-31", "enddate": "2026-12-31" if repeated else "2027-01-01",
                    "starttime": f"{hour - 12:02}:00 PM", "endtime": endtime,
                    "midnight_chk": "" if repeated else "Yes"}
            # The archive can list the second date before the first.
            for day in ("2027-01-01", "2026-12-31"):
                data.append({"event_status": "Approved", "event_name": name, "submission_id": name,
                             "calendar_date": f"{day}T{hour}:00:00-05:00",
                             "event_locations": [{"location_name": name, "location_dates": json.dumps([slot])}]})
        end = date(2027, 1, 2)
        for start in (date(2026, 12, 31), date(2027, 1, 1)):
            with patch("toronto_festivals._chunks", return_value=[json.dumps({"value": data}).encode()]):
                rows = [_normalize(row, source, source["url"], start, end)
                        for row in festival_rows(source, start, end)]
            self.assertEqual([(row["start"], row["end"]) for row in rows if row["title"] != "Theatre"], [
                ("2026-12-31T21:00:00-05:00", "2027-01-01T03:00:00-05:00"),
                ("2026-12-31T22:00:00-05:00", "2027-01-01T01:00:00-05:00"),
                ("2026-12-31T22:00:00-05:00", "2027-01-01T00:15:00-05:00"),
            ])
            self.assertEqual(sum(row["title"] == "Theatre" for row in rows), (end - start).days)

    def test_midnight_end_is_exclusive(self):
        source = {"url": "https://example.org/archive", "pageUrl": "https://example.org/calendar/"}
        slot = {"event_frequency": "Single Date", "startdate": "2027-01-22", "enddate": "2027-01-23",
                "starttime": "08:00 PM", "endtime": "12:00 AM", "midnight_chk": "Yes"}
        data = [{"submission_id": "party", "event_status": "Approved", "event_name": "Kitchen Party",
                 "calendar_date": f"2027-01-{day}T20:00:00-05:00",
                 "event_locations": [{"location_dates": json.dumps([slot])}]} for day in (22, 23)]
        start, end = date(2027, 1, 22), date(2027, 1, 24)
        with patch("toronto_festivals._chunks", return_value=[json.dumps({"value": data}).encode()]):
            rows = list(festival_rows(source, start, end))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["end"].isoformat(), "2027-01-23T00:00:00-05:00")
        self.assertIsNone(_normalize(rows[0], source, source["url"], date(2027, 1, 23), end))


if __name__ == "__main__":
    unittest.main()
