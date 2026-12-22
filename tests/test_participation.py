import io
import sys
import unittest
from contextlib import redirect_stderr
from datetime import date, datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from participation import label_actions  # noqa: E402
from refresh import event_record, refresh  # noqa: E402


class ParticipationTests(unittest.TestCase):
    def classify(self, label, detail="", url="", status="organizer-invites"):
        route = {"label": label, "detail": detail, "actionUrl": url, "status": status}
        label_actions({"opportunity": route}, curated=True)
        return route["actions"]

    def test_label_link_and_explicit_secondary_route(self):
        self.assertEqual(self.classify("Ask about a booth or sponsorship", url="https://example.org/vendors/"),
                         ["exhibit", "vendor", "sponsor"])
        self.assertEqual(self.classify("Review booth categories", "The organizer accepts sponsorship inquiries."),
                         ["exhibit", "sponsor"])
        self.assertEqual(self.classify("Review maker application"), ["vendor"])
        self.assertEqual(self.classify("Review the call for conference proposals"), ["present"])
        self.assertEqual(self.classify("Submit employer interest"), ["recruit"])
        self.assertEqual(self.classify("Ask about collaboration"), ["partner"])
        self.assertEqual(self.classify("Request to attend", "The event brings together educators and employers."),
                         ["visit"])

    def test_closed_role_does_not_replace_an_independent_route(self):
        self.assertEqual(self.classify("Sponsorship inquiries and 2027 vendor updates",
                                       "Vendor applications for this season have closed."), ["sponsor"])
        self.assertEqual(self.classify("Free drive-through and volunteer shifts",
                                       "The business-display setup deadline has passed.",
                                       status="drive-through-visit"), ["volunteer", "visit"])
        self.assertEqual(self.classify("Apply for a booth", "Booths are sold out."), ["inquire"])
        self.assertEqual(self.classify("Ask about participation", "Confirm whether partnerships are welcome."),
                         ["inquire"])

    def test_event_record_keeps_format_and_contact_separate_from_actions(self):
        source = {"kind": "curated", "id": "fair", "name": "Fair", "region": "Toronto",
                  "url": "https://example.org/fair/"}
        raw = {"title": "2027 Community Fair", "start": "2027-03-15", "contacts": [
                   {"role": "Organizer", "email": "organizer@example.org"}],
               "opportunity": {"type": "public-expos", "status": "organizer-invites",
                               "label": "Discuss a partnership"}}
        record = event_record(raw, source, date(2027, 3, 1), date(2027, 4, 1))
        self.assertEqual(record["opportunity"]["type"], "public-expos")
        self.assertEqual(record["opportunity"]["actions"], ["partner"])
        self.assertEqual(record["contacts"][0]["email"], "organizer@example.org")
        self.assertNotIn("actions", raw["opportunity"])

    def test_automatic_feed_retains_inquiry_only_during_outage(self):
        registry = [{"id": name, "name": name, "url": "https://example.org/vendors/", "region": "Toronto"}
                    for name in ["fair", "other"]]
        sample = {"title": "Vendor Expo", "url": registry[0]["url"], "start": "2027-03-15"}
        now = datetime(2027, 3, 13, 17, tzinfo=timezone.utc)
        with TemporaryDirectory() as directory:
            arguments = (registry, Path(directory) / "feed.json", Path(directory) / "digest.json", now, 90)
            for rows in ([sample], OSError("offline")):
                with patch("refresh.fetch_source", side_effect=[rows, []]), redirect_stderr(io.StringIO()):
                    data = refresh(*arguments)
                self.assertEqual(data["events"][0]["opportunity"]["actions"], ["inquire"])
            self.assertEqual(data["sources"][0]["status"], "stale")
