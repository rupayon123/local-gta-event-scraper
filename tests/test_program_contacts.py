"""Public program and venue contacts, independent of the backup directory."""
from datetime import date
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from event_sources import _inquiry_email, _schema_contacts, fetch_source
from refresh import event_record

START, END = date(2027, 1, 1), date(2027, 2, 1)
CAL = "https://library.example.org/calendar"
LINK = "https://library.example.org/activity"


def calendar_row(fields, **extra):
    source = dict(kind="ics", url=CAL, id="library", name="City Library", region="York", **extra)
    body = f"""BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
UID:session
SUMMARY:Library workshop
DTSTART:20270106T120000Z
DTEND:20270106T140000Z
URL:{LINK}
{fields}
END:VEVENT
END:VCALENDAR"""
    with patch("event_sources._load", return_value=(body.encode(), CAL)):
        row, = fetch_source(source, START, END)
    return event_record(row, source, START, END)


class ProgramContacts(unittest.TestCase):
    def test_explicit_public_contact_then_calendar_organizer(self):
        row = calendar_row(
            r"CONTACT:Program team\, team@example.org\, 9055550123" "\n"
            'ORGANIZER;CN="Event office":MAILTO:events@example.org\n'
            'ATTENDEE;CN=Guest:mailto:attendee@example.org')
        direct, alternate = row['contacts']
        self.assertEqual(direct, dict(name="Program team", role="Program inquiries",
                                      email="team@example.org", phone="905-555-0123", url=LINK))
        self.assertEqual(alternate["email"], "events@example.org")
        self.assertEqual(alternate["name"], "Event office")

    def test_contacts_are_not_inferred_from_calendar_invites_or_description(self):
        row = calendar_row("ORGANIZER;CN=Events:mailto:no-reply@example.org\n"
                           "ATTENDEE;CN=Member:mailto:private@example.org\n"
                           "DESCRIPTION:Review user@example.org")
        self.assertFalse(row.get("contacts"))
        for bad in ["MAILTO:calendar-invite@lu.ma", "noreply222@example.org", "a..b@example.org",
                    "team@example.org?bcc=bad@example.org", "abc@group.calendar.google.com",
                    "notify@example.org\nCc:hi@example.org", "DO_NOT_REPLY@example.org"]:
            self.assertFalse(_inquiry_email(bad))
        row = calendar_row("CLASS:PRIVATE\nCONTACT:members@example.org")
        self.assertFalse(row.get("contacts"))

    def test_luma_uses_host_link_without_relay_address(self):
        row = calendar_row('ORGANIZER;CN="Demo Club":MAILTO:calendar-invite@lu.ma', icalLinkStyle="luma")
        host, = row["contacts"]
        self.assertEqual(host["name"], "Demo Club")
        self.assertFalse(host["email"])
        self.assertEqual(host["url"], LINK)

    def test_same_contact_appearing_twice_is_not_a_backup(self):
        row = calendar_row("CONTACT:program@example.org\n"
                           "ORGANIZER;CN=Program:mailto:Program@example.org")
        contact, = row["contacts"]
        self.assertEqual(contact["name"], "City Library")
        self.assertEqual(contact["email"], "program@example.org")

    def test_tribe_separates_organizer_and_venue(self):
        source = dict(kind="tribe", url=CAL, id="arts", name="Arts", region="York")
        item = dict(title="Concert", id=12, url=LINK, start_date="2027-01-09 12:00:00",
                    organizer=[dict(organizer="Show &amp; Co", email="tickets@example.org",
                                    url="/organizer/show"), None],
                    venue=dict(venue="Main hall", phone="(416) 555-0111 extension 42", url="javascript:bad"))
        with patch("event_sources._load", return_value=(json.dumps({"events": [item]}).encode(), CAL)):
            raw, = fetch_source(source, START, END)
        organizer, venue = event_record(raw, source, START, END)["contacts"]
        self.assertEqual(organizer["name"], "Show & Co")
        self.assertEqual(organizer["email"], "tickets@example.org")
        self.assertEqual(organizer["url"], "https://library.example.org/organizer/show")
        self.assertEqual(venue["role"], "Venue inquiries")
        self.assertEqual(venue["url"], LINK)
        self.assertEqual(venue["phone"], "(416) 555-0111 ext. 42")

    def test_schema_accepts_real_contact_point_and_omits_bounce_sender(self):
        node = {"organizer": {"@type": "Organization", "name": "Fair", "email": "bounce@example.org",
                              "contactPoint": [{"email": "booths@example.org",
                                                "contactType": "Exhibitors", "telephone": "416-555-0141"}]}}
        contact, = _schema_contacts(node, LINK)
        self.assertEqual(contact["role"], "Exhibitors")
        self.assertEqual(contact["phone"], "416-555-0141")
        self.assertEqual(contact["email"], "booths@example.org")

    def test_library_rss_publishes_program_name_and_phone_extension(self):
        source = dict(kind="rss", url=CAL, id="library", name="City Library", region="York")
        feed = b"""<rss xmlns:bc="https://example.org"><channel>
        <author>ignore@example.org</author><item><title>Open House</title>
        <bc:startDate>2027-01-02</bc:startDate><link>https://library.example.org/open</link>
        <bc:contact><bc:name>Program staff</bc:name><bc:phone>+1-905-555-0142;ext=233</bc:phone>
        <bc:email>events@example.org</bc:email></bc:contact>
        <bc:contact><bc:email>wrong@example,org</bc:email></bc:contact>
        </item></channel></rss>"""
        with patch("event_sources._load", return_value=(feed, CAL)):
            raw, = fetch_source(source, START, END)
        contact, = event_record(raw, source, START, END)["contacts"]
        self.assertEqual(contact["name"], "Program staff")
        self.assertEqual(contact["phone"], "+1-905-555-0142 ext. 233")
        self.assertEqual(contact["email"], "events@example.org")
