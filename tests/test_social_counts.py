from datetime import date
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from event_sources import SourceError, _jsonld_parse, _schema_events, fetch_source
from social_sources import attach_luma_rsvps


CALENDAR = "https://luma.com/club"
LINK = "https://luma.com/meet-january"
START = "2027-01-07T18:00:00-05:00"
EVENT = {"@type": "Event", "name": "January social", "url": LINK, "startDate": START}


def entry(count=35, **extra):
    event = dict(url="meet-january", start_at="2027-01-07T23:00:00.000Z",
                 show_guest_list=True, hide_rsvp=False, visibility="public")
    return {"event": {**event, **extra}, "guest_count": count, "ticket_count": 123,
            "featured_guests": [{"name": "Not published in feed"}]}


def page(data):
    body = {"props": {"pageProps": {"initialData": {"data": data}}}}
    return ('<div>+30</div><script id="__NEXT_DATA__" type="application/json" crossorigin="anonymous">'
            + json.dumps(body) + '</script>').encode()


class PublicAttendance(unittest.TestCase):
    def test_event_capacity_is_a_limit_only(self):
        rows = list(_schema_events(dict(EVENT, maximumAttendeeCapacity="120",
                                        remainingAttendeeCapacity=12), LINK))
        self.assertEqual(rows[0]["attendance"], {"kind": "capacity", "count": 120})
        mixed = dict(EVENT, eventAttendanceMode="https://schema.org/MixedEventAttendanceMode",
                     maximumAttendeeCapacity=1000, maximumVirtualAttendeeCapacity=900)
        self.assertNotIn("attendance", next(_schema_events(mixed, LINK)))
        mixed["maximumPhysicalAttendeeCapacity"] = 100
        self.assertEqual(next(_schema_events(mixed, LINK))["attendance"], {"kind": "capacity", "count": 100})

    def test_ignores_venue_capacity_virtual_seats_invitees_and_ticket_inventory(self):
        for extra in [
            {"location": {"@type": "Place", "maximumAttendeeCapacity": 510}},
            {"eventAttendanceMode": "https://schema.org/OnlineEventAttendanceMode", "maximumAttendeeCapacity": 300},
            {"maximumVirtualAttendeeCapacity": 500}, {"remainingAttendeeCapacity": 12},
            {"attendee": [{"@type": "Person"}]}, {"offers": {"inventoryLevel": 50}},
            *[{"maximumAttendeeCapacity": value} for value in (True, 0, -1, 2.3, "12 places", [], "1"*9000)],
        ]:
            with self.subTest(extra=str(extra)[:50]):
                self.assertNotIn("attendance", next(_schema_events({**EVENT, **extra}, LINK)))

    def test_luma_calendar_single_request_matches_the_same_event_and_instant(self):
        source = dict(kind="ics", id="luma-example", name="Public Luma calendar",
                      url="https://api.luma.com/ics/get", pageUrl=CALENDAR, icalLinkStyle="luma")
        calendar = b"""BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
UID:1
DTSTART:20270107T230000Z
DTEND:20270108T010000Z
SUMMARY:January social
DESCRIPTION:Get up-to-date information at: https://luma.com/meet-january
END:VEVENT
BEGIN:VEVENT
UID:2
DTSTART:20270114T230000Z
DTEND:20270115T010000Z
SUMMARY:January social
DESCRIPTION:Get up-to-date information at: https://luma.com/meet-january
END:VEVENT
END:VCALENDAR"""
        response = page({"upcoming": {"entries": [entry()]}})
        with patch("event_sources._load", return_value=(calendar, source["url"])), \
                patch("social_sources._load", return_value=(response, CALENDAR)) as detail:
            first, later = fetch_source(source, date(2027, 1, 1), date(2027, 2, 1))
        detail.assert_called_once_with(CALENDAR, allowed_hosts={"luma.com"})
        self.assertEqual(first["attendance"], {"kind": "rsvp", "count": 35, "sourceUrl": LINK})
        self.assertNotIn("attendance", later)
        self.assertNotIn("Not published in feed", str(first))

    def test_luma_jsonld_uses_same_public_page_without_extra_requests(self):
        event = dict(EVENT, maximumAttendeeCapacity=180)
        response = page({"events": [entry()]}) + (
            '<script type="application/ld+json">' + json.dumps(event) + '</script>').encode()
        with patch("social_sources._load") as detail:
            rows, _ = _jsonld_parse(response, CALENDAR)
        detail.assert_not_called()
        self.assertEqual(rows[0]["attendance"], {"kind": "rsvp", "count": 35, "sourceUrl": LINK})

    def test_unavailable_hidden_and_unmatched_counts_leave_rows_intact(self):
        rows = [dict(url=LINK, start=START)]
        with patch("social_sources._load", side_effect=SourceError("unavailable")) as load:
            attach_luma_rsvps(rows, "https://luma.com.other.example/club")
            load.assert_not_called()
            attach_luma_rsvps(rows, CALENDAR)
        for item in [entry(show_guest_list=False), entry(hide_rsvp=True), entry(visibility="private"),
                     entry(url="wrong-event"), entry(start_at=None), entry(start_at="2027-01-07T23:00:00"),
                     entry(0), entry(-1), entry(True), entry(3.5), entry("125"), {}, None]:
            attach_luma_rsvps(rows, CALENDAR, page({"events": [item]}))
        attach_luma_rsvps(rows, CALENDAR, page({"events": [entry(12), entry(16)]}))
        for bad in [b"", page({}), page({"events": 42}), page({"upcoming": None}),
                    b'<script id="__NEXT_DATA__">no JSON</script>']:
            attach_luma_rsvps(rows, CALENDAR, bad)
        self.assertEqual(rows, [dict(url=LINK, start=START)])
