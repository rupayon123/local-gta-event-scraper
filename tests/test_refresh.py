import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from refresh import refresh  # noqa: E402


class RefreshTests(unittest.TestCase):
    def test_first_refresh_then_new_events_and_partial_outage(self):
        registry = [
            {"id": name, "name": name, "url": f"https://example.com/{name}", "region": region}
            for name, region in [("city", "Toronto"), ("town", "Peel")]
        ]
        now = datetime(2027, 3, 13, 17, tzinfo=timezone.utc)
        base = {
            "title": "Spring festival",
            "start": "2027-03-15",
            "end": "2027-03-18",
            "allDay": True,
            "venue": "Community Centre",
            "price": "free",
        }
        later = {**base, "title": "Jazz concert", "start": "2027-03-17T18:00:00-04:00", "end": None}

        with TemporaryDirectory() as directory:
            output = Path(directory) / "events.json"
            digest = Path(directory) / "digest-events.json"
            with patch("refresh.fetch_source", side_effect=lambda source, *_: [base, base] if source["id"] == "city" else [base]):
                first = refresh(registry, output, digest, now, 90)
            self.assertEqual(len(first["events"]), 2)
            self.assertEqual(first["events"][0]["localEndDay"], "2027-03-17")
            self.assertTrue(first["events"][0]["seasonal"])
            self.assertEqual(json.loads(digest.read_text())["events"], [])

            def partial(source, *_):
                if source["id"] == "town":
                    raise OSError("temporarily offline")
                return [base, later]

            with patch("refresh.fetch_source", side_effect=partial):
                second = refresh(registry, output, digest, now + timedelta(days=1), 90)
            self.assertEqual(len(second["events"]), 3)
            self.assertEqual(second["sources"][1]["status"], "stale")
            self.assertEqual(second["sources"][1]["lastSuccessAt"], first["updatedAt"])
            self.assertEqual([row["title"] for row in json.loads(digest.read_text())["events"]], ["Jazz concert"])

            before = output.read_bytes()
            with patch("refresh.fetch_source", side_effect=OSError("temporarily offline")):
                with self.assertRaisesRegex(RuntimeError, "Every source failed"):
                    refresh(registry, output, digest, now + timedelta(days=2), 90)
            self.assertEqual(output.read_bytes(), before)

    def test_dedup_preserves_discovery_after_provider_changes(self):
        registry = [
            {"id": name, "name": name, "url": f"https://example.com/{name}", "region": "Toronto"}
            for name in ("one", "two")
        ]
        now = datetime(2027, 12, 1, 12, tzinfo=timezone.utc)
        event = {"title": "Markets", "start": "2027-12-06", "allDay": True}

        with TemporaryDirectory() as directory:
            output = Path(directory) / "events.json"
            digest = Path(directory) / "digest-events.json"
            with patch("refresh.fetch_source", return_value=[event]):
                first = refresh(registry, output, digest, now, 90)
            self.assertEqual(len(first["events"]), 1)
            with patch("refresh.fetch_source", side_effect=lambda source, *_: [event] if source["id"] == "two" else []):
                second = refresh(registry, output, digest, now + timedelta(days=1), 90)
            self.assertEqual(len(second["events"]), 1)
            self.assertEqual(second["events"][0]["sourceId"], "two")
            self.assertIsNone(second["events"][0]["discoveredAt"])


if __name__ == "__main__":
    unittest.main()
