"""Offline regression coverage for the calendars using the hosted reader."""
from datetime import date, datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from event_sources import SourceError
from refresh import collect_with_backup, refresh
from regional_calendar import HOST, regional_rows


START = date(2027, 1, 8)
END = START + timedelta(days=90)
HALTON = dict(id="halton-region", region="Halton", name="Halton Region", kind="kentico",
              url="https://www.halton.ca/api/events/GetEventsForCalendar", calendarPath="/The-Region/Events")
WORKSHOP = dict(title="Workshop", startDate="2027-01-19T14:00:00", city="Oakville",
                pageURL="https://www.halton.ca/the-region/events/2027/workshop", contactEmail="smallbusiness@halton.ca")
COLLEGE = dict(id="conestoga-public-events", url="https://blogs1.conestogac.on.ca/events/")
NIGHT = dict(title="Discover Night", venue="Cambridge", time="5:30 p.m. - 7:00 p.m.", day="2027-01-19",
             url=COLLEGE["url"] + "2027/01/discover.php")


def response(source, data, **changes):
    record = dict(id=source["id"], start=START.isoformat(), end=END.isoformat(), page=1,
                  checkedAt=datetime.now(timezone.utc).isoformat(), data=data)
    return json.dumps({**record, **changes}).encode()


class RegionalReaderTests(unittest.TestCase):
    def test_wrong_feed_date_page_host_or_stale_cache_cannot_count_as_success(self):
        now = datetime.now(timezone.utc)
        for change in (dict(id="uog-csa"), dict(start="2027-01-07"), dict(end="2027-04-07"),
                       dict(page=2), dict(checkedAt=(now - timedelta(minutes=36)).isoformat()),
                       dict(checkedAt=(now + timedelta(minutes=3)).isoformat()),
                       dict(checkedAt=now.replace(tzinfo=None).isoformat()), dict(data=[])):
            with self.subTest(change=change), self.assertRaises(SourceError):
                regional_rows(HALTON, START, END, lambda path, **_: (response(HALTON, **{"data": [WORKSHOP], **change}), path))
        with self.assertRaises(SourceError):
            regional_rows(HALTON, START, END, lambda *a, **kw: (response(HALTON, [WORKSHOP]), "https://other.example/"))
        with self.assertRaises(SourceError):
            regional_rows(dict(id="not-supported"), START, END, lambda *a, **kw: self.fail("unexpected request"))

    def test_tribe_requires_every_page_and_a_distinct_entry_for_each_occurrence(self):
        item = dict(id=9, title="Lights", start_date="2027-01-19 17:00:00", url="https://example.org/lights")
        first = dict(total=2, total_pages=2, events=[item], next_rest_url=True)
        last = dict(first, next_rest_url=False, events=[dict(item, start_date="2027-01-20 17:00:00")])
        for identifier in ("credit-valley-terra-cotta", "conservation-halton", "ottawa-cohere-centre", "explore-huntsville-events"):
            source = dict(id=identifier, url="https://example.org/events")

            def read(pages):
                def load(path, *, allowed_hosts):
                    self.assertEqual(allowed_hosts, {HOST})
                    page = int(path.rsplit("/", 1)[1])
                    self.assertEqual(path, f"https://{HOST}/api/calendars/{identifier}/{page}")
                    return response(source, pages[page - 1], page=page), path
                return regional_rows(source, START, END, load)

            self.assertEqual(len(read([first, last])), 2)
            for partial in ([dict(first, next_rest_url=False)], [dict(first, total_pages=1, next_rest_url=False)],
                            [first, dict(last, events=[item])], [first, dict(last, total=3)], [first, dict(last, events=[])]):
                with self.subTest(identifier=identifier, partial=partial), self.assertRaises(SourceError):
                    read(partial)

    def test_college_rejects_dates_outside_the_window_and_unrelated_details(self):
        def read(item):
            return regional_rows(COLLEGE, START, END, lambda path, **_: (response(COLLEGE, [item]), path))

        row, = read(NIGHT)
        self.assertEqual(row["start"].strftime("%H:%M"), "17:30")
        self.assertEqual(row["contacts"][0]["email"], "tours@conestogac.on.ca")
        for bad in (dict(day="2027-01-07"), dict(day=END.isoformat(), url=COLLEGE["url"] + "2027/04/discover.php"),
                    dict(url=COLLEGE["url"] + "2027/02/discover.php"), dict(url="https://other.example/discover.php")):
            with self.subTest(bad=bad), self.assertRaises(SourceError):
                read(dict(NIGHT, **bad))

    def test_simcoe_data_keeps_only_links_from_the_designated_city(self):
        source = dict(id="barrie-community", url="https://www.barrie.ca/community")
        def read(item):
            return regional_rows(source, START, END, lambda path, **_: (response(source,[item]), path))
        row = dict(title="Community event", start="2027-01-12", url="https://www.barrie.ca/community/fair")
        self.assertEqual(read(row), [row])
        with self.assertRaises(SourceError):
            read(dict(row, url="https://www.barrie.ca.example.org/"))

    def test_guelph_uses_organization_and_local_time_from_the_publisher(self):
        source = dict(id="uog-csa", url="https://csaonline.ca/events/")
        item = dict(day="2027-01-18", time="10 AM – 4 PM", title="Clubs Days", url="/events/clubs-days/",
                    where="University of Guelph", host="CSA Clubs")
        row, = regional_rows(source, START, END, lambda path, **_: (response(source, [item]), path))
        self.assertEqual(row["start"].isoformat(), "2027-01-18T10:00:00-05:00")
        self.assertEqual(row["url"], "https://csaonline.ca/events/clubs-days/")
        self.assertEqual(row["contacts"][0]["email"], "csaclubs@uoguelph.ca")

    @patch.dict(os.environ, GTA_REGIONAL_READER="1")
    def test_refresh_marks_verified_source_and_retains_publisher_link_and_contact(self):
        def load(path, *, allowed_hosts):
            self.assertEqual(allowed_hosts, {HOST})
            self.assertEqual(path, f"https://{HOST}/api/calendars/halton-region")
            return response(HALTON, [WORKSHOP]), path

        with TemporaryDirectory() as folder, patch("event_sources._load", side_effect=load) as requests:
            now = datetime(2027, 1, 8, 15, tzinfo=timezone.utc)
            snapshot = refresh([HALTON], Path(folder) / "events.json", Path(folder) / "digest.json", now, 90)
        requests.assert_called_once()
        state, = snapshot["sources"]
        self.assertEqual((state["reader"], state["status"], state["eventCount"]), ("regional", "ok", 1))
        event, = snapshot["events"]
        self.assertEqual(event["url"], WORKSHOP["pageURL"])
        self.assertEqual(event["contacts"][0]["email"], WORKSHOP["contactEmail"])
        self.assertNotIn("_regional", HALTON)
        self.assertNotIn("reader", HALTON)

    @patch.dict(os.environ, GTA_REGIONAL_READER="1")
    def test_unusable_regional_response_retries_direct_before_marking_current(self):
        def load(path, **kwargs):
            if path.startswith(f"https://{HOST}/"):
                return response(HALTON, [dict(WORKSHOP, startDate="2026-12-19")]), path
            self.assertTrue(path.startswith(HALTON["url"] + "?"))
            return json.dumps([WORKSHOP]).encode(), path

        with patch("event_sources._load", side_effect=load) as requests:
            source, items, error = collect_with_backup(HALTON, START, END, [], {})
        self.assertIsNone(error)
        self.assertEqual(requests.call_count, 2)
        self.assertEqual([row["localStartDay"] for row in items], ["2027-01-19"])
        self.assertNotIn("reader", source)

    @patch.dict(os.environ, GTA_REGIONAL_READER="1")
    def test_partial_outage_does_not_count_yesterdays_data_as_a_fresh_check(self):
        with patch("event_sources._load", side_effect=SourceError("Publisher offline")):
            source, rows, error = collect_with_backup(HALTON, START, END, [{"url": WORKSHOP["pageURL"]}], {})
        self.assertTrue(error)
        self.assertFalse(rows)
        self.assertNotIn("reader", source)


class KitchenerCalendarTest(unittest.TestCase):
    def test_parse_dated_museum_program(self):
        source = dict(id="kitchener-themuseum", kind="ics", url="https://themuseum.ca/events/ical/")
        content = ("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nUID:1@themuseum.ca\r\n"
                   "DTSTART;TZID=America/Toronto:20270112T133000\r\nSUMMARY:Science day\r\n"
                   "URL:https://themuseum.ca/events/science-day/\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n")
        rows = regional_rows(source, START, END, lambda path, **_: (response(source, {"ics":content}), path))
        self.assertEqual([str(row["title"]) for row in rows], ["Science day"])
        with self.assertRaises(SourceError):
            regional_rows(source, START, END, lambda path, **_: (response(source, ["unknown"]), path))
