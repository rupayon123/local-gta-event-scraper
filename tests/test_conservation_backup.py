from datetime import date
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from conservation_backup import conservation_rows
from event_sources import SourceError, _normalize


START, END = date(2026, 12, 22), date(2027, 3, 22)
SITEMAP = "https://mygta.ca/sitemaps/events.xml"
TERRA = "https://mygta.ca/events/outdoor-activity-calbe-100"
ISLAND = "https://mygta.ca/events/another-activity-calbe-102"
VENUE = "Terra Cotta Conservation Area"
CVC = "https://cvc.ca/event/outdoor-activity/"
MONTH = "https://www.conservationhalton.ca/events-listing/month/"
DEC, JAN = MONTH + "2026-12/", MONTH + "2027-01/"
HALTON = "https://www.conservationhalton.ca/event/workshop/"
LAST = '<button class="tribe-events-c-top-bar__nav-link--next" disabled></button>'


def script(data):
    return '<script type="application/ld+json">' + json.dumps(data) + '</script>'


def sitemap(*urls):
    items = "".join(f"<url><loc>{url}</loc></url>" for url in urls)
    return f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{items}</urlset>'.encode()


def detail(link=TERRA, venue=VENUE, official=CVC):
    return script({
        "@type": "Event", "name": "Outdoor activity", "url": link,
        "startDate": "2027-01-09T23:30:00Z", "endDate": "2027-01-10T02:00:00Z",
        "location": {"name": venue, "address": {"addressLocality": "Caledon"}},
        "organizer": {"url": official},
    }).encode()


def calendar(month, days, pagination):
    events = [{"@type": "Event", "name": "Workshop", "url": HALTON + day + "/",
               "startDate": day + "T10:00:00-05:00"} for day in days]
    return (f'<time datetime="{month}-01"></time>' + script({"@graph": events[:-1]})
            + script(events[-1:]) + pagination).encode()


class BackupTests(unittest.TestCase):
    def setUp(self):
        nap = patch("conservation_backup.sleep")
        nap.start()
        self.addCleanup(nap.stop)
        self.calls = []
        self.pages = {
            SITEMAP: sitemap(TERRA, ISLAND, TERRA, TERRA.replace("mygta.ca", "other.example")),
            TERRA: detail(), ISLAND: detail(ISLAND, "Island Lake Conservation Area"),
            DEC: calendar("2026-12", ["2026-12-30", "2027-01-01"], f'<a href="{JAN}">Next</a>'),
            JAN: calendar("2027-01", ["2027-01-01", "2027-01-02"], LAST),
        }

    def load(self, url, *, allowed_hosts):
        self.calls.append(url)
        self.assertEqual(allowed_hosts, {urlsplit(url).hostname})
        if url not in self.pages:
            raise SourceError("Calendar unavailable")
        return self.pages[url], url

    def test_discovers_by_sitemap_and_verifies_venue_and_organizer(self):
        source = {"kind": "terra-cotta-mygta"}
        rows = conservation_rows(source, START, END, self.load)
        self.assertCountEqual(self.calls, [SITEMAP, TERRA, ISLAND])
        self.assertEqual(len(rows), 1)
        event = _normalize(rows[0], source, SITEMAP, START, END)
        self.assertEqual(event["url"], CVC)
        self.assertEqual(event["venue"], VENUE)
        self.assertNotIn("municipality", event)
        self.assertEqual(event["start"], "2027-01-09T18:30:00-05:00")
        self.assertEqual(event["end"], "2027-01-09T21:00:00-05:00")

    def test_missing_or_untrusted_details_cannot_refresh_the_source(self):
        for body in [detail(official="https://cvc.ca.example/event/other/"),
                     b"Temporarily unavailable", detail(venue="Island Lake Conservation Area")]:
            self.pages[TERRA] = body
            with self.assertRaises(SourceError):
                conservation_rows({"kind": "terra-cotta-mygta"}, START, END, self.load)

    def test_partial_directory_cannot_replace_prior_listings(self):
        item = {"url": CVC + "2027-01-16/", "localStartDay": "2027-01-16", "localEndDay": "2027-01-16"}
        source = {"kind": "terra-cotta-mygta", "_previous": [item]}
        with self.assertRaisesRegex(SourceError, "Incomplete"):
            conservation_rows(source, START, END, self.load)
        item["localEndDay"] = item["localStartDay"] = "2026-12-18"
        self.assertEqual(len(conservation_rows(source, START, END, self.load)), 1)

    def test_halton_counts_occurrences_once_across_month_and_year_boundaries(self):
        rows = conservation_rows({"kind": "halton-monthly"}, START, END, self.load)
        self.assertEqual(self.calls, [DEC, JAN])
        self.assertEqual([row["start"].date().isoformat() for row in rows],
                         ["2026-12-30", "2027-01-01", "2027-01-02"])

    def test_halton_stops_before_the_exclusive_end(self):
        conservation_rows({"kind": "halton-monthly"}, START, date(2027, 1, 1), self.load)
        self.assertEqual(self.calls, [DEC])

    def test_halton_does_not_publish_a_partial_calendar(self):
        for body in [b"Unavailable", self.pages[DEC], calendar("2027-01", [], LAST),
                     calendar("2027-01", ["2027-01-02"], ""),
                     self.pages[JAN] + f'<a href="{HALTON}other/">Missing</a>'.encode()]:
            self.pages[JAN] = body
            with self.assertRaises(SourceError):
                conservation_rows({"kind": "halton-monthly"}, START, END, self.load)
        del self.pages[JAN]
        with self.assertRaisesRegex(SourceError, "unavailable"):
            conservation_rows({"kind": "halton-monthly"}, START, END, self.load)
