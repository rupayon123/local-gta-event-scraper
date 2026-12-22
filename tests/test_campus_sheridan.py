import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from campus_sheridan import sheridan_rows  # noqa: E402
from event_sources import TORONTO  # noqa: E402
from datetime import datetime  # noqa: E402


def ms(day, hour):
    return int(datetime.fromisoformat(f"{day}T{hour}:00").replace(tzinfo=TORONTO).timestamp() * 1000)


def parse(**updates):
    item = dict(id="1", title="Welcome Day (All Campuses)", fullUrl="/event",
                startDate=ms("2026-12-28", "11"), endDate=ms("2027-01-08", "16"),
                body="<b>Sheridan Students Only</b> December 28th @ DAV January 8 @ TRAF")
    item.update(updates)
    source = dict(url="https://www.thessu.ca/", pageUrl="https://www.thessu.ca/")
    return list(sheridan_rows(source, lambda url: (json.dumps({"upcoming": [item]}), url)))


class SheridanTests(unittest.TestCase):
    def test_tour_is_individual_visits_never_a_continuous_span(self):
        rows = parse()
        self.assertEqual([r["municipality"] for r in rows], ["Brampton", "Oakville"])
        self.assertEqual(rows[1]["start"].isoformat(), "2027-01-08T11:00:00-05:00")
        self.assertEqual(rows[0]["end"].isoformat(), "2026-12-28T16:00:00-05:00")
        self.assertEqual(rows[1]["description"], "Sheridan students only.")
        self.assertNotEqual(rows[0]["externalId"], rows[1]["externalId"])

    def test_unknown_or_out_of_window_dates_are_not_invented(self):
        self.assertEqual(parse(body="December 25 @ HMC January 32 @ DAV"), [])
        self.assertEqual(len(parse(body="January 8 @ DAV January 8 @ DAV")), 1)

    def test_specific_campus_beats_inaccurate_all_campuses_category(self):
        row, = parse(title="Frosh workshop (HMC)", categories=["All campuses"])
        self.assertEqual(row["municipality"], "Mississauga")
        self.assertEqual(row["contacts"][0]["email"], "ssui.hmc@sheridancollege.ca")

    def test_off_campus_address_is_preserved(self):
        row, = parse(title="Hockey night", location={"addressLine2": "Toronto, ON"})
        self.assertEqual(row["municipality"], "Toronto")

    def test_missing_feed_raises(self):
        with self.assertRaises(ValueError):
            list(sheridan_rows({"url": "https://www.thessu.ca/"}, lambda _: ("{}", None)))


if __name__ == "__main__":
    unittest.main()
