import json
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory
import unittest


class DigestPagesTests(unittest.TestCase):
    def test_opportunity_snapshots_preserve_each_cadences_contacts_order_and_stamp(self):
        script = Path(__file__).resolve().parents[1] / "hosting/pages/prepare-samples.py"
        prepare = runpy.run_path(str(script))["write_opportunity_digests"]
        with TemporaryDirectory() as directory:
            root = Path(directory)
            data = {}
            for suffix in ("", "-weekly", "-monthly"):
                events = [
                    {"id": "second" + suffix, "opportunity": {"type": "public-expos"},
                     "contacts": [{"name": "Main team"}, {"name": "Backup"}]},
                    {"id": "general", "opportunity": None},
                    {"id": "regular"},
                    {"id": "first" + suffix, "opportunity": {"type": "pet-shows"}},
                ]
                data[suffix] = {"updatedAt": "2026-12-22T15:00:00+00:00", "events": events}
                (root / f"digest-events{suffix}.json").write_text(json.dumps(data[suffix]))
            prepare(root)
            for suffix, full in data.items():
                self.assertEqual(json.loads((root / f"digest-events{suffix}.json").read_text()), full)
                small = json.loads((root / f"digest-opportunities{suffix}.json").read_text())
                self.assertEqual(small["updatedAt"], full["updatedAt"])
                self.assertEqual(small["events"], [full["events"][0], full["events"][-1]])

    def test_office_download_uses_full_feed_independent_of_alert_cadences(self):
        script = Path(__file__).resolve().parents[1] / "hosting/pages/prepare-samples.py"
        write = runpy.run_path(str(script))["write_opportunities"]
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = {"id": "city", "name": "Public calendar"}
            event = {"id": "1", "sourceId": "city", "opportunity": {"type": "public-expos"},
                     "contacts": [{"name": "Bookings"}, {"name": "General inquiries"}]}
            data = {"updatedAt": "2027-01-02T12:00:00Z", "events": [event, {"id": "2"}],
                    "sources": [{"id": "other"}, source]}
            write(data, root)
            selected = json.loads((root / "opportunities.json").read_text())
            self.assertEqual(selected, {"updatedAt": data["updatedAt"], "events": [event], "sources": [source]})
            self.assertEqual(len(data["events"]), 2)
