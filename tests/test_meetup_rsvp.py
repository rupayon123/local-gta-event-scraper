from datetime import date
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from event_sources import SourceError, _normalize
from meetup_source import MAX_GROUPS, attach_meetup_rsvps


def listing(group, event):
    return {"discoveryPlatform": "Meetup", "url": f"https://www.meetup.com/{group}/events/{event}/"}


def card(group, event, text, origin="group_upcoming_events"):
    return (f'<a data-event-label="Event Card" href="/{group}/events/{event}/?eventOrigin={origin}">'
            '<div><a href="https://example.org"><span>18 attendees</span></a></div>'
            f'<div><span>3 seats left</span><span>{text}</span></div></a>')


class MeetupRSVP(unittest.TestCase):
    def test_public_counts_matched_to_upcoming_group_and_event_only(self):
        rows = [listing("art", i) for i in range(1, 9)]
        rows[0]["attendance"] = {"kind": "capacity", "count": 60}
        rows[7]["attendance"] = {"kind": "registered", "count": 7}
        body = "".join((
            "<span>520 attendees</span>", card("art", 1, "1 attendee"),
            card("art", 2, "1,023 attendees"), card("other", 3, "24 attendees"),
            card("art", 4, "12 attendees", "group_past_events"), card("art", 5, "3 seats left"),
            card("art", 6, "12 attendees"), card("art", 6, "3 attendees"),
            card("art", 7, "3,42 attendees"), card("art", 8, "8 attendees"),
        ))
        requests = []

        def load(url, *, allowed_hosts):
            requests.append((url, allowed_hosts))
            return body.encode(), url

        attach_meetup_rsvps(rows, load)
        self.assertEqual(requests, [("https://www.meetup.com/art/", {"www.meetup.com"})])
        source = "https://www.meetup.com/art/"
        self.assertEqual(rows[0]["attendance"], {"kind": "rsvp", "count": 1, "sourceUrl": source})
        self.assertEqual(rows[1]["attendance"], {"kind": "rsvp", "count": 1023, "sourceUrl": source})
        normalized = _normalize(dict(rows[0], title="Art meetup", start="2027-01-01"), {}, source,
                                date(2026, 12, 20), date(2027, 1, 10))
        self.assertEqual(normalized["attendance"], rows[0]["attendance"])
        for row in rows[2:7]:
            self.assertNotIn("attendance", row)
        self.assertEqual(rows[7]["attendance"], {"kind": "registered", "count": 7})

    def test_requests_are_bounded_and_optional(self):
        rows = [
            {"discoveryPlatform": "Meetup", "url": "https://www.meetup.com.example.com/art/events/4/"},
            listing("..", 1), listing("art", "not-a-number"),
            {**listing("other", 2), "discoveryPlatform": "Facebook"},
            *(listing(f"g{i}", 1) for i in range(MAX_GROUPS + 3)),
        ]
        requests = []

        def load(url, *, allowed_hosts):
            requests.append(url)
            if len(requests) == 1:
                raise SourceError("offline")
            return card("g1", 1, "25 attendees").encode(), "https://www.meetup.com/unrelated/"

        attach_meetup_rsvps(rows, load)
        self.assertEqual(requests, [f"https://www.meetup.com/g{i}/" for i in range(MAX_GROUPS)])
        self.assertFalse(any("attendance" in row for row in rows))


if __name__ == "__main__":
    unittest.main()
