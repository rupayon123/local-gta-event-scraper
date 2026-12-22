import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from event_dedup import deduplicate
from refresh import normalized


def record(source, venue):
    return dict(sourceId=source, id=source, venue=venue, title="Ottawa Outdoor & Adventure Travel Show", region="Ottawa",
                municipality="Nepean", start="2027-04-24", end="2027-04-26", localStartDay="2027-04-24",
                localEndDay="2027-04-25", allDay=True, url="https://example.org/" + source)


class OntarioOverlap(unittest.TestCase):
    def test_show_keeps_gate_hours_and_both_registration_links(self):
        main = record("lead-ottawa-outdoor-travel", "Nepean Sportsplex, 1701 Woodroffe Avenue")
        extra = record("ottawa-festivals", "Nepean Sportsplex Gate #4, 1701 Woodroffe Ave")
        extra.update(start="2027-04-24T10:00-04:00", end="2027-04-25T17:00-04:00", allDay=False)
        self.assertEqual(2, len(list(deduplicate([main, dict(extra, venue="Elsewhere")], normalized))))
        one, = deduplicate([main, extra], normalized)
        self.assertEqual(one["start"], extra["start"])
        self.assertEqual(one["url"], main["url"])
        self.assertEqual(one["contacts"][0]["url"], extra["url"])
