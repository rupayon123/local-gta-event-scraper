import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from utsc_source import utsc_rows


class UTSCWelcomeTest(unittest.TestCase):
    def test_welcome_dates_contacts_and_separate_career_fair(self):
        template = ('<div class="event-details"><h2>{}</h2><time datetime="2027-01-12T12:00:00Z">'
                    'Jan 12</time><span class="location">Hall &amp; Lobby</span>'
                    '<div class="details-content">Includes a clubs fair.</div></div></li>')
        body = "".join(template.format(title) for title in ["Winter Expo","Summer and Full-Time Job Fair","ASKme Booths"])
        rows = list(utsc_rows({"url":"https://example.org/"}, lambda url: (body.encode(),url)))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["title"],"UTSC Winter Expo and Clubs Fair")
        self.assertEqual(rows[0]["venue"],"Hall & Lobby")
        self.assertEqual(rows[0]["start"],date(2027,1,12))
        self.assertEqual(rows[0]["end"],date(2027,1,13))
        self.assertEqual(len(rows[0]["contacts"]), 2)
        self.assertEqual(rows[0]["opportunity"]["status"],"review")

    def test_unrecognized_page(self):
        with self.assertRaises(ValueError):
            list(utsc_rows({"url":"https://example.org/"},lambda url: ("",url)))
