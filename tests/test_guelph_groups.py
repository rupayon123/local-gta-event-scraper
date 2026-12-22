from datetime import date
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from event_sources import SourceError, _normalize
from guelph_groups import CSA_FEED, csa_backup_rows
from guelph_campus import _union_session, guelph_rows
from refresh import event_record


START, END = date(2026, 12, 22), date(2027, 12, 22)
SOURCE = dict(id="uog-csa", url="https://csaonline.ca/events/", name="CSA", kind="guelph-campus",
              region="Guelph", municipality="Guelph")
VENUE = "University Center Courtyard, U.C. Room 243, University of Guelph"


def entry(day=18, event_id=382254, host="CSA Clubs Office", venue=VENUE):
    return f"""BEGIN:VEVENT
UID:{event_id}@campusgroups.com
ORGANIZER;CN="{host}":mailto:noreply@uoguelph.campusgroups.com
DTSTART:202701{day}T150000Z
DTEND:202701{day}T210000Z
SUMMARY;ENCODING=QUOTED-PRINTABLE:Clubs Days Winter 2027
LOCATION:{venue}, 50 Stone Road East, Guelph, Ont N1G 2W1, Canada
URL:https://uoguelph.campusgroups.com/rsvp?id={event_id}
END:VEVENT
"""


def feed(*entries):
    text = "BEGIN:VCALENDAR\nVERSION:2.0\n" + "".join(entries) + "END:VCALENDAR\n"
    return text.replace("\n", "\r\n").encode()


class GuelphGroupsTests(unittest.TestCase):
    def test_uses_independent_feed_after_both_publisher_paths_fail(self):
        calls = []

        def load(url):
            calls.append(url)
            if url != CSA_FEED:
                raise SourceError("Publisher returned HTTP 403")
            return feed(entry(), entry(19, 382295)), url

        rows = guelph_rows(SOURCE, START, END, load)
        self.assertEqual(calls, [SOURCE["url"], f"https://csaonline.ca/wp-json/csa/v1/events?from={START}&to={END}",
                                 CSA_FEED])
        self.assertEqual([row["start"].isoformat() for row in rows],
                         ["2027-01-18T10:00:00-05:00", "2027-01-19T10:00:00-05:00"])
        self.assertEqual(rows[1]["end"].hour, 16)
        self.assertEqual(rows[1]["url"], "https://uoguelph.campusgroups.com/rsvp?id=382295")
        self.assertEqual(rows[0]["contacts"][0]["email"], "csaclubs@uoguelph.ca")
        self.assertEqual(rows[0]["venue"], VENUE)

        def saved_id(row):
            raw = _normalize(row, SOURCE, SOURCE["url"], START, END)
            return event_record(raw, SOURCE, START, END)["id"]

        primary, = _union_session("2027-01-18", "Clubs Days Winter 2027",
                                  "https://csaonline.ca/events/clubs-days-winter-2027/", VENUE, "10 AM – 4 PM", True)
        self.assertEqual(saved_id(rows[0]), saved_id(primary))

    def test_rejects_other_organizers_offsite_cancelled_and_out_of_range_entries(self):
        data = feed(entry(host="Unrelated Club"), entry(venue="Toronto"), entry(venue="Virtual"),
                    entry().replace("DTSTART:", "STATUS:CANCELLED\nDTSTART:"),
                    entry().replace("20270118T", "20260118T"),
                    entry().replace("https://uoguelph.campusgroups.com", "https://other.example"),
                    entry(19, 382295, host="Central Student Association"))
        row, = csa_backup_rows(START, END, lambda url: (data, url))
        self.assertEqual(row["start"].day, 19)
        self.assertNotIn("contacts", row)

    def test_does_not_confirm_an_empty_or_invalid_backup(self):
        for body in [feed(), b"<html>Sign in</html>", feed(entry(host="Unrelated Club"))]:
            with self.subTest(body=body), self.assertRaises(SourceError):
                csa_backup_rows(START, END, lambda url: (body, url))
