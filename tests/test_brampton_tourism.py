import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from brampton_tourism import brampton_rows  # noqa: E402
from event_sources import SourceError  # noqa: E402


class BramptonTests(unittest.TestCase):
    def test_card_local_time_and_invalid_links(self):
        card = """<li><div class="post-card post-card--sc_event">
            <a class="card-link" href="/events/winter-market/"></a>
            <p id="card-1-eyebrow">Seasonal</p>
            <span id="card-1-title">Winter &amp; Light Market</span><span>Duplicate</span>
            <time datetime="2026-12-31T19:00:00+00:00">Dec 31</time>
            <span class="hidden sm:inline-flex">Garden Square</span></div></li>"""
        content = (card + card.replace('/events/', 'https://other.example/events/')).encode()
        rows = brampton_rows({"url": "https://experiencebrampton.ca/events/"}, lambda _: (content, None))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["start"].isoformat(), "2026-12-31T19:00:00-05:00")
        self.assertEqual(rows[0]["title"], "Winter & Light Market")
        self.assertEqual(rows[0]["venue"], "Garden Square")
        with self.assertRaises(SourceError):
            brampton_rows({"url": "https://experiencebrampton.ca/events/"}, lambda _: (b"<html>", None))


if __name__ == "__main__":
    unittest.main()
