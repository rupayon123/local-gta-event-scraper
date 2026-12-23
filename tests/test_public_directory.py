from pathlib import Path
import json
import re
import sys
from tempfile import TemporaryDirectory
import unittest
from urllib.parse import parse_qs, urlsplit
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "hosting/pages"))
from directory import build, BASE, REGIONS, topics, listing
from event_details import event_path


class PublicDirectoryTests(unittest.TestCase):
    def assert_report_dialog(self, page, context):
        links = re.findall(r'<a [^>]*href="[^"]+/report\?[^"]+".*?</a>', page, re.S)
        self.assertEqual(len(links), 1)
        link = ElementTree.fromstring(links[0])
        self.assertEqual("".join(link.itertext()).strip(), "Get help / Submit a ticket")
        self.assertIsNone(link.get("aria-label"))  # derive the accessible name from the visible action
        self.assertEqual(link.get("aria-haspopup"), "dialog")
        self.assertIsNotNone(link.find("svg[@aria-hidden='true']/path"))
        url = urlsplit(link.get("href"))
        self.assertEqual(url.scheme, "https")
        self.assertEqual(url.hostname, "rupayon-mission-control.rupayon123.chatgpt.site")
        self.assertEqual(url.path, "/report")
        self.assertEqual(parse_qs(url.query), {
            "project": ["local-gta-events"], "source": ["web"], "context": [context]
        })
        self.assertEqual(page.count('src="/mission-control.js"'), 1)

    def test_report_uses_ticket_form_across_site(self):
        pages = {"index": "Welcome", "explore": "Explore", "calendar": "Calendar",
                 "saved": "Saved events", "how-to": "How to", "alerts": "Email alerts"}
        self.assertIn('Created by <strong>R.H.</strong>', (ROOT / 'site/index.html').read_text())
        dialog = (ROOT / 'site/mission-control.js').read_text()
        self.assertIn('<option value="feature">Suggestion</option>', dialog)
        self.assertIn('id="invitation"', dialog)
        self.assertNotIn("What went wrong?", dialog)
        self.assertIn("This goes directly to Rupayon.", dialog)
        self.assertNotIn("This goes directly to R.H.", dialog)
        for name, context in pages.items():
            with self.subTest(name=name):
                self.assert_report_dialog((ROOT / f"site/{name}.html").read_text(), context)

    def test_help_explains_traffic_counts_and_browser_opt_out(self):
        guide = (ROOT / "site/how-to.html").read_text()
        privacy = re.search(r'<section id="privacy".*?</section>', guide, re.S)
        self.assertIsNotNone(privacy)
        for detail in ("ticket form", "five-minute totals", "30 days", "no cookies",
                       "no page URLs", "Do Not Track", "Global Privacy Control"):
            self.assertIn(detail, privacy.group())

    def test_canonical_sitemap_and_links_stay_in_sync(self):
        registry = json.loads((ROOT / "config/sources.json").read_text())
        self.assertEqual(set(REGIONS), {s["region"] for s in registry})
        events = [dict(id=str(i).zfill(24), title="Festival & <event> " + str(i), localStartDay="2027-02-03",
                       localEndDay="2027-02-03", start="2027-02-03", allDay=True, url="https://example.org/",
                       municipality="London", sourceId="example", region="London") for i in range(62)]
        events[0]["opportunity"] = {"type": "community-events", "status": "review"}
        events[1]["audiences"] = ["post-secondary students"]
        events[-1]["localEndDay"] = "2026-02-03"
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "how-to.html").write_text((ROOT / "site/how-to.html").read_text())
            paths = build(root, dict(events=events, sources=[], updatedAt="2027-01-03T00:00:00Z"))
            urls = [item.text for item in ElementTree.parse(root / "sitemap.xml").findall("{*}url/{*}loc")]
            self.assertEqual(urls, [BASE + path for path in paths])
            for path in ["/events/london", "/events/london-page-2", "/events/students", event_path(events[0])]:
                self.assertIn(path, paths)
                page = (root / (path[1:] + ".html")).read_text()
                self.assertIn('rel="canonical" href="' + BASE + path + '"', page)
                self.assertNotIn('<event>', page)
                self.assert_report_dialog(page, path)
            self.assertNotIn('/saved', paths)
            self.assertNotIn('/events/york', paths)
            missing = (root / "404.html").read_text()
            self.assertIn('noindex', missing)
            self.assert_report_dialog(missing, "Page unavailable")

    def test_tags_and_non_http_links(self):
        self.assertEqual(topics(dict(interests=["finance"], audiences=["doctors"], winterHoliday=True)),
                         {"healthcare", "winter-holidays", "finance"})
        row = dict(start="2027-02-04", allDay=True, title="Show", region="Hamilton",
                   url="javascript:alert(0)", localStartDay="2027-02-04", localEndDay="2027-02-05")
        self.assertNotIn("javascript:", listing([row]))
