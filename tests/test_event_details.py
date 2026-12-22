"""Public event pages remain readable, factual and safe without JavaScript."""
from pathlib import Path
import runpy
import unittest


RENDERER = runpy.run_path(str(Path(__file__).resolve().parents[1] / "hosting/pages/event_details.py"))
event_path, detail, event_ld = (RENDERER[k] for k in ("event_path", "detail", "event_ld"))
EVENT = {
    "id": "abcdef0123456789", "title": "Festival d’été & local makers",
    "region": "Peel", "municipality": "Mississauga",
    "venue": "Community Hall, 123 Main Street, Mississauga, ON L5B 2C9, Canada",
    "start": "2027-01-01", "end": "2027-01-04", "allDay": True,
    "price": "free", "url": "https://example.org/festival?x=1&view=public",
    "description": "Meet local makers.",
    "opportunity": {"type": "holiday-markets", "status": "organizer-invites",
                    "label": "Apply to exhibit", "detail": "Vendor applications close in November.",
                    "actionUrl": "https://example.org/participate"},
    "contacts": [{"name": "Vendor team", "role": "Exhibitor services",
                  "email": "hello@example.org", "phone": "416-555-0100", "url": "https://example.org/contact"}],
}
SOURCE = {"name": "Municipal calendar", "page": "https://example.org/events"}


class EventPageTests(unittest.TestCase):
    def test_slug_is_deterministic_and_distinguishes_repeated_titles(self):
        self.assertEqual(event_path(EVENT), "/events/festival-d-ete-local-makers-abcdef012345")
        self.assertNotEqual(event_path(EVENT), event_path(dict(EVENT, id="1234567890abcdef")))
        self.assertRegex(event_path(dict(EVENT, id="../", title="光")), r"^/events/event-[a-f0-9]{12}$")

    def test_visible_information_and_navigation(self):
        other = dict(EVENT, title="Food market", id="food")
        html = detail(EVENT, SOURCE, [other])
        for match in ('<h1>Festival d’été &amp; local makers</h1>', 'href="/events/peel"',
                      'href="https://example.org/festival?x=1&amp;view=public"', 'href="https://example.org/participate"',
                      "January 1, 2027", "January 3, 2027", "Meet local makers.", "Vendor applications",
                      "Vendor team", "Exhibitor services", 'href="https://example.org/contact"',
                      "Municipal calendar", event_path(other), 'id="detail-save"', 'id="detail-copy"',
                      'data-event-id="abcdef0123456789"', 'id="detail-status" role="status"'):
            self.assertIn(match, html)
        for absent in ("January 4, 2027", "hello@example.org", "416-555-0100", "<script"):
            self.assertNotIn(absent, html)

    def test_exclusive_day_boundary_is_inclusive_in_both_representations(self):
        for event in [EVENT, dict(EVENT, localStartDay="2027-01-01", localEndDay="2027-01-03")]:
            ld = event_ld(event, SOURCE)
            self.assertEqual(ld["startDate"], "2027-01-01")
            self.assertEqual(ld["endDate"], "2027-01-03")
            self.assertIn('datetime="2027-01-03"', detail(event, SOURCE, []))
            self.assertTrue(ld["url"].endswith(event_path(event)))
            self.assertEqual(ld["location"]["name"], "Community Hall")
            self.assertEqual(ld["location"]["address"]["streetAddress"], "123 Main Street")
            self.assertEqual(ld["location"]["address"]["postalCode"], "L5B 2C9")
            self.assertNotIn("offers", ld)

    def test_toronto_offsets_and_overnight_times(self):
        row = dict(EVENT, allDay=False, start="2027-06-01T01:00Z", end="2027-06-01T05:00Z")
        ld = event_ld(row, SOURCE)
        self.assertEqual(ld["startDate"], "2027-05-31T21:00:00-04:00")
        self.assertEqual(ld["endDate"], "2027-06-01T01:00:00-04:00")
        html = detail(row, SOURCE, [])
        self.assertIn("May 31, 2027, 9:00 PM", html)
        self.assertIn("June 1, 2027, 1:00 AM", html)
        winter = dict(row, start="2027-01-01T15:00Z", end=None)
        ld = event_ld(winter, SOURCE)
        self.assertEqual(ld["startDate"], "2027-01-01T10:00:00-05:00")
        self.assertNotIn("endDate", ld)

    def test_omit_structured_data_on_incomplete_or_restricted_records(self):
        for change in ({"venue": "Community Hall"}, {"venue": "123 Main Street"},
                       {"title": "Private gala"}, {"description": "Members only"},
                       {"municipality": ""}, {"start": "TBD"}, {"campus": "Local college"},
                       {"price": "unknown"}, {"url": "javascript:alert(1)"}):
            with self.subTest(change=change):
                self.assertIsNone(event_ld(dict(EVENT, **change), SOURCE))

    def test_untrusted_feed_never_produces_active_markup(self):
        bad = dict(EVENT, id='x" autofocus="true', title="<svg onload=alert(1)>",
                   description='</p><script>1</script>', url="javascript:alert(1)",
                   contacts=[{"name": "Test", "url": "https://display.invalid@hidden.invalid/"}],
                   opportunity={"label": "<b>text</b>", "actionUrl": "data:text/html,hi"})
        html = detail(bad, {"name": "<u>", "page": "https://["}, [])
        self.assertIn("&lt;svg onload=alert(1)&gt;", html)
        for fragment in ('" autofocus=', "<svg", "<script>", "<b>", "javascript:", "data:text", "hidden.invalid", "<u>"):
            self.assertNotIn(fragment, html)
