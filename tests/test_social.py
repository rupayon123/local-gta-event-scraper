import json
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from social_sources import APPVIEW, SourceError, _discover_links, _publisher_rows, bluesky_rows

TODAY = date(2026, 12, 22)
ACTOR = "did:plc:local"
HOST = "organizer.ca"
VENUE = "https://organizer.ca/events/market"


def entry(text="", actor=ACTOR, created="2026-12-21T12:00:00Z"):
    record = {"$type": "app.bsky.feed.post", "createdAt": created, "text": text}
    return {"post": {"author": {"did": actor}, "record": record,
                     "uri": f"at://{actor}/app.bsky.feed.post/abc"}}


def discover(posts):
    return list(_discover_links(posts, ACTOR, {HOST}, date(2026, 12, 1), TODAY))


class SocialDiscoveryTests(unittest.TestCase):
    def test_plain_links_and_nested_cards_prioritize_events_and_drop_duplicates(self):
        nested = entry()
        nested["post"]["embed"] = {
            "$type": "app.bsky.embed.recordWithMedia#view",
            "media": {"$type": "app.bsky.embed.external#view", "external": {"uri": VENUE + "?utm_source=bsky"}},
        }
        links = discover([entry("https://organizer.ca/news"), nested, entry(f"Come to {VENUE}#section."),
                          entry(f"{VENUE}/schedule.pdf {VENUE}/incomplete... {VENUE}/cut…")])
        self.assertEqual([url for url, _ in links], [VENUE, "https://organizer.ca/news"])
        self.assertEqual(links[0][1], f"https://bsky.app/profile/{ACTOR}/post/abc")

    def test_rejects_reposts_replies_old_dates_and_spoofed_hosts(self):
        self.assertEqual([], discover([
            dict(entry(VENUE), reason={"$type": "repost"}), dict(entry(VENUE), reply={"parent": {}}),
            entry(VENUE, actor="did:plc:imposter"), entry(VENUE, created="2026-11-30T23:00:00Z"),
            entry(VENUE, created="2026-12-30T12:00:00Z"),
            entry("https://organizer.ca.example.net/ https://organizer.ca@other.ca/ "
                  "https://organizer.ca:80/events/ http://organizer.ca/"),
        ]))

    def test_dates_come_from_publisher_and_detail_budget_applies(self):
        feed = {"feed": [entry("https://organizer.ca/news"), entry("Dec 25! " + VENUE)]}
        event = {"@type": "Event", "name": "Market", "startDate": "2027-01-16",
                 "location": {"address": {"addressLocality": "Toronto", "addressRegion": "Ontario"}},
                 "url": "https://elsewhere.ca/tickets"}
        detail = f'<script type="application/ld+json">{json.dumps(event)}</script>'.encode()
        source = {"actor": ACTOR, "allowedHosts": [HOST], "maxDetails": 1}
        with patch("social_sources._load", side_effect=[(json.dumps(feed), APPVIEW), (detail, VENUE)]) as load:
            rows = list(bluesky_rows(source, TODAY))
        self.assertEqual(load.call_count, 2)
        load.assert_called_with(VENUE, allowed_hosts={HOST})
        self.assertEqual(rows[0]["url"], VENUE)
        self.assertEqual(rows[0]["start"], date(2027, 1, 16))
        self.assertEqual(rows[0]["discoveryPlatform"], "Bluesky")

    def test_unreachable_publisher_is_not_a_successful_empty_feed(self):
        with patch("social_sources._load", side_effect=[
            (json.dumps({"feed": [entry(VENUE)]}), APPVIEW), SourceError("refused")
        ]):
            with self.assertRaisesRegex(SourceError, "could not be reached"):
                list(bluesky_rows({"actor": ACTOR, "allowedHosts": [HOST]}, TODAY))


class PublicPublisherTests(unittest.TestCase):
    def test_oakville_uses_only_explicit_dates_in_matching_section(self):
        page = (b"<h2>Holiday Lights by the Lake</h2><p>Join us at Coronation Park from "
                b"December 1, 2026 to February 15, 2027. Admission is free!</p>")
        url = "https://www.oakville.ca/community-events/events/holiday-light-displays/"
        row, = _publisher_rows(page, url)
        self.assertEqual((row["municipality"], row["start"], row["end"], row["price"]),
                         ("Oakville", date(2026, 12, 1), date(2027, 2, 16), "free"))
        self.assertFalse(list(_publisher_rows(page, url.replace("oakville.ca", "example.ca"))))

    def test_market_requires_toronto_address_and_matching_weekday(self):
        page = (b"<h1>Book Market</h1><p>Saturday January 16th, 2027<br />11am - 5pm<br />"
                b"Ground Control<br />1279 Queen Street West, Toronto, ON</p>")
        url = "https://www.torontodarkartsmarket.com/winter-bookish-market/"
        row, = _publisher_rows(page, url)
        self.assertEqual(row["start"].isoformat(), "2027-01-16T11:00:00-05:00")
        self.assertEqual(row["end"].hour, 17)
        self.assertFalse(list(_publisher_rows(page.replace(b"Saturday", b"Monday"), url)))
        self.assertFalse(list(_publisher_rows(page.replace(b"Toronto", b"London"), url)))

    def test_bentway_only_generates_published_weekdays(self):
        page = ('<h1>Rental Thursdays</h1><div class="event-details__date">'
                'Date Thursdays, January 7 – February 25, 2027. 5:00 pm – 8:00 pm</div>'
                '<div class="event-details__location">Location Skate Trail, Toronto, ON, Canada</div>').encode()
        url = "https://thebentway.ca/event/rental-thursdays/"
        rows = list(_publisher_rows(page, url))
        self.assertEqual(len(rows), 8)
        self.assertTrue(all(row["start"].weekday() == 3 and row["end"].hour == 20 for row in rows))
        self.assertFalse(list(_publisher_rows(page.replace(b"Thursdays", b"Fridays"), url)))

    def test_talkbacks_exclude_unrelated_dates(self):
        page = (b'<h1>Play</h1><div class="location">Tarragon Theatre, Toronto, ON</div>'
                b'<h6>Cast and Creative Team Talkbacks</h6><p class="date">January 24, 2027</p>'
                b'<h6>Other</h6><p class="date">February 7, 2027</p>')
        row, = _publisher_rows(page, "https://studio180theatre.com/productions/play/")
        self.assertEqual(row["start"], date(2027, 1, 24))

    def test_skate_season_requires_weekday_and_weekend_hours(self):
        page = (b'<h1>Winter Skating</h1><div class="event-details__date">Date Dec 12, 2026 to Feb 28, 2027</div>'
                b'<div class="event-details__location">Location The Bentway, Toronto, ON, Canada</div>'
                b'Skate Trail Hours Daily noon. After holidays Monday to Friday 5pm, Saturday, Sunday, Holidays noon.')
        url = "https://thebentway.ca/event/winter-skating/"
        row, = _publisher_rows(page, url)
        self.assertEqual(row["end"], date(2027, 3, 1))
        self.assertFalse(list(_publisher_rows(page.replace(b"Monday to Friday", b"Fridays"), url)))
