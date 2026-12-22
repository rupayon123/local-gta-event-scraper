from datetime import date, datetime
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from event_sources import SourceError, _normalize
from halton_calendar import halton_rows


SOURCE = {"url": "https://www.halton.ca/googlesitemap.xml", "name": "Halton Region"}
EVENT = "https://www.halton.ca/the-region/events/2027/intro-january-13,-2027"
START, END = date(2027, 1, 1), date(2027, 2, 1)
DETAIL = b"""<div class="hal-event-detail-main-card">
<div class="hal-event-detail-main-card-item-title">Price</div>
<div class="hal-event-detail-main-card-item-value">$29.57 &#x2B;HST (per seminar)</div>
<a href="mailto:events@halton.ca">Contact</a>
<a onclick="cal_single.download('event')"></a></div>
<script>cal_single.addEvent(
  `Intro &#x2013; 2027`, ``, `1151 Bronte Road, Oakville, L6M3L1`,
  `2027-01-13 13:00:00`, `2027-01-13 14:30:00`,
);</script>"""


def sitemap(*urls):
    entries = "".join(f"<url><loc>{u}</loc><lastmod>2026-12-10T18:00:00-05:00</lastmod></url>" for u in urls)
    return f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{entries}</urlset>'.encode()


class HaltonCalendarTests(unittest.TestCase):
    def setUp(self):
        sleep = patch("halton_calendar.sleep")
        sleep.start()
        self.addCleanup(sleep.stop)
        self.requests = []
        self.pages = {SOURCE["url"]: sitemap(EVENT), EVENT: DETAIL}

    def load(self, url, *, allowed_hosts):
        self.requests.append(url)
        self.assertEqual(allowed_hosts, {"www.halton.ca"})
        return self.pages[url], url

    def test_only_request_upcoming_region_pages_and_keep_published_details(self):
        self.pages[SOURCE["url"]] = sitemap(
            EVENT, EVENT, EVENT.replace("www.halton.ca", "unrelated.example"),
            EVENT.replace("january", "february"), EVENT.replace("https:", "http:"),
        )
        rows = halton_rows(SOURCE, START, END, self.load)
        self.assertEqual(self.requests, [SOURCE["url"], EVENT])
        self.assertEqual(len(rows), 1)
        row = _normalize(rows[0], SOURCE, SOURCE["url"], START, END)
        self.assertEqual(row["title"], "Intro – 2027")
        self.assertEqual(row["venue"], "1151 Bronte Road")
        self.assertEqual(row["municipality"], "Oakville")
        self.assertEqual(row["price"], "paid")
        self.assertEqual(row["contacts"][0]["email"], "events@halton.ca")
        self.assertEqual(row["start"], "2027-01-13T13:00:00-05:00")

    def test_reuse_only_after_confirming_modification_dates_and_skip_removed_pages(self):
        old = dict(url=EVENT, title="Old name")
        source = dict(SOURCE, _previousAt="2026-12-11T00:00:00Z", _previous=[old, {"url": EVENT + "-deleted"}])
        self.assertEqual(halton_rows(source, START, END, self.load), [old])
        self.assertEqual(self.requests, [SOURCE["url"]])
        source["_previousAt"] = "2026-12-10T22:59:59Z"
        updated = halton_rows(source, START, END, self.load)
        self.assertEqual(updated[0]["start"], datetime(2027, 1, 13, 13, 0))
        self.assertEqual(self.requests, [SOURCE["url"], SOURCE["url"], EVENT])

    def test_refuse_incomplete_detail_or_broken_sitemap(self):
        self.pages[EVENT] = b"No calendar here"
        with self.assertRaises(SourceError):
            halton_rows(SOURCE, START, END, self.load)
        self.pages[SOURCE["url"]] = sitemap("https://www.halton.ca/")
        with self.assertRaises(SourceError):
            halton_rows(SOURCE, START, END, self.load)

    def test_request_budget_applies_before_fetching_details(self):
        self.pages[SOURCE["url"]] = sitemap(*(EVENT + str(i) for i in range(41)))
        with self.assertRaises(SourceError):
            halton_rows(SOURCE, START, END, self.load)
        self.assertEqual(self.requests, [SOURCE["url"]])
