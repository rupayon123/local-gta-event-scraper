from datetime import date
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from verified_performances import correct_performances

TODAY = date(2026, 12, 22)
CITY = "https://www.toronto.ca/calendar/?event_id=a2894d0f-4999-41e4-ac50-e6111313e99b"
ARCHIVE = "https://heritagetrust.on.ca/ewg/calendar/cinderella"


def event(day, time, key):
    return dict(id=key, title="Cinderella", sourceId="toronto-festivals" if time else "togather-culture",
                url=CITY if time else ARCHIVE, start=day + time, localStartDay=day, allDay=not time)


class VerifiedPerformanceTests(unittest.TestCase):
    def test_real_slots_stable_ids_contacts_and_no_duplicate_records(self):
        day = "2026-12-26"
        rows = [event(day, "T17:00-05:00", "timed"), event(day, "", "floating")]
        output = correct_performances(rows, TODAY)
        self.assertEqual([x["id"] for x in output], ["floating", "timed"])
        self.assertEqual(output[0]["start"], day + "T12:00-05:00")
        self.assertEqual(output[0]["end"], day + "T13:40-05:00")
        self.assertEqual(output[1]["url"], "https://www.canadianstage.com/show/cinderella")
        self.assertEqual(output[1]["contacts"][1]["email"], "boxoffice@canadianstage.com")
        self.assertEqual(correct_performances(output, TODAY), output)

    def test_evening_template_yields_two_confirmed_shows_and_stable_ids(self):
        row = event("2026-12-23", "T19:00-05:00", "city")
        out = correct_performances([row], TODAY)
        self.assertEqual([x["start"][11:16] for x in out], ["12:00", "17:00"])
        self.assertEqual(out[1]["id"], "city")
        self.assertEqual(len(out[0]["id"]), 24)
        self.assertEqual(correct_performances([row], TODAY), out)

    def test_expired_closed_and_unrelated(self):
        old = event("2026-12-22", "", "before-today")
        closed = [event(day, "T19:00-05:00", day) for day in ("2026-12-25", "2027-01-01")]
        unrelated = [dict(old, url="https://example.org/other"), dict(old, title="Another show"),
                     event("2027-12-24", "", "another-year")]
        self.assertEqual(correct_performances([old] + closed + unrelated, date(2026, 12, 23)), unrelated)
