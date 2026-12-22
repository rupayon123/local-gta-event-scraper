import json
import sys
from datetime import date
from pathlib import Path
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from event_sources import SourceError
from refresh import collect
from meetup_source import CC0, HOST, togather_rows


SOURCE = {"url": f"https://{HOST}/api/v1/events?domain=arts"}
ITEM = {
    "@type": "Event", "name": "Creative Coding Meetup",
    "url": "https://www.meetup.com/creative-coding/events/12345/",
    "license": CC0, "sel:licenseStatus": "cc0",
    "startDate": "2027-03-04T11:00:00-05:00",
    "eventAttendanceMode": "https://schema.org/OfflineEventAttendanceMode",
    "location": {"@type": "Place", "name": "Studio", "address": {
        "addressLocality": "Mississauga", "addressCountry": "CA", "addressRegion": "ON"}},
}
START, END = date(2027, 3, 1), date(2027, 3, 5)


class PublicListings(unittest.TestCase):
    def test_cursor_and_public_platforms(self):
        requests = []

        def load(url, *, allowed_hosts):
            self.assertEqual(allowed_hosts, {HOST})
            requests.append(parse_qs(urlsplit(url).query))
            data = ({"items": [ITEM], "next_cursor": "go&next"} if len(requests) == 1 else
                    {"items": [dict(ITEM, url="https://facebook.com/events/5432/"),
                               dict(ITEM, url="https://www.eventbrite.ca/e/creative-night-123")],
                     "next_cursor": ""})
            return json.dumps(data).encode(), url

        rows = list(togather_rows(SOURCE, START, END, load))
        self.assertEqual([row["discoveryPlatform"] for row in rows], ["Meetup", "Facebook", "Eventbrite"])
        self.assertEqual(rows[0]["municipality"], "Mississauga")
        self.assertEqual(requests[0]["domain"], ["arts"])
        self.assertEqual(requests[0]["endDate"], ["2027-03-04"])
        self.assertEqual(requests[1]["after"], ["go&next"])

    def test_rejects_unlicensed_non_event_and_uncertain_locations(self):
        records = [dict(ITEM, **override) for override in [
            {"sel:licenseStatus": "unknown"}, {"license": "CC-BY"},
            {"tombstone": True}, {"takedownRequested": True},
            {"name": "Virtual coding"}, {"eventAttendanceMode": "OnlineEventAttendanceMode"},
            {"url": "https://www.facebook.com/organizer"},
            {"url": "https://www.meetup.com/events/12345"},
            {"url": "https://www.meetup.com.fake.org/creative-coding/events/12345/"},
            {"location": {"name": "Online"}}, {"location": {"name": "Studio",
             "address": {"addressLocality": "Toronto", "addressRegion": "OH", "addressCountry": "US"}}},
            {"url": "https://downsviewpark.ca/events/french-language-programs"},
        ]]
        body = json.dumps({"items": records}).encode()
        self.assertEqual(list(togather_rows(SOURCE, START, END, lambda url, **_: (body, url))), [])

    def test_real_pipeline_maps_london_and_excludes_unsupported_cities(self):
        source = dict(SOURCE, id="open-listings", name="Togather", region="Toronto",
                      requireKnownCity=True, kind="togather")
        london = dict(ITEM, location={"name": "Studio", "address": {
            "addressLocality": "London", "addressCountry": "CA", "addressRegion": "ON"}})
        outside = dict(ITEM, location={"name": "Studio", "address": {
            "addressLocality": "Thunder Bay", "addressCountry": "CA", "addressRegion": "ON"}})
        records = [ITEM, london, outside, dict(ITEM, eventStatus="https://schema.org/EventCancelled"),
                   dict(ITEM, url="https://facebook.com/events/12345/")]
        body = json.dumps({"items": records}).encode()
        with patch("event_sources._load", return_value=(body, source["url"])):
            _, events, error = collect(source, START, END)
        self.assertIsNone(error)
        self.assertEqual([e["discoveryPlatform"] for e in events], ["Meetup", "Meetup", "Facebook"])
        self.assertEqual([e["region"] for e in events], ["Peel", "London", "Peel"])
        self.assertEqual(events[0]["discoveryUrl"], ITEM["url"])
        self.assertEqual(events[0]["description"], "")

    def test_malformed_and_repeated_cursor_fail_cleanly(self):
        for body in (b'{}', b'{"items":[],"next_cursor":"repeated"}'):
            with self.assertRaises(SourceError):
                list(togather_rows(SOURCE, START, END, lambda url, **_: (body, url)))
