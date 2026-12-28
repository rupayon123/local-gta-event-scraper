import json
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from refresh import collect_with_backup, refresh, checked_today

NOW = datetime(2027, 1, 8, 12, tzinfo=timezone.utc)
ROW = dict(title='Outdoor Festival', start="2027-02-05", venue="Terra Cotta Conservation Area",
           municipality="Halton Hills", url="https://example.org/item")
SRC = dict(name="Terra Cotta", id="credit-valley-terra-cotta", kind="tribe", region="Halton", url="https://example.org")


class RecoveryTests(unittest.TestCase):
    def test_alternate_venue_retains_ids_and_first_seen_if_link_changes(self):
        with TemporaryDirectory() as folder:
            out = Path(folder) / "public.json"
            digest = Path(folder) / "digest.json"
            with patch("refresh.fetch_source", return_value=[dict(ROW, externalId="46")]):
                first = refresh([SRC], out, digest, NOW, 90)
            with patch("refresh.fetch_source", side_effect=[OSError("403"), [dict(ROW, url="https://example.org/other")]]):
                second = refresh([SRC], out, digest, NOW + timedelta(days=1), 90)
            self.assertEqual(second["sources"][0]["status"], "ok")
            self.assertEqual(second["sources"][0]["backup"], "In The Hills venue calendar")
            self.assertEqual(second["events"][0]["id"], first["events"][0]["id"])
            self.assertIsNone(second["events"][0]["discoveredAt"])

    def test_incomplete_backup_and_primary_outage_do_not_report_success(self):
        with patch("refresh.fetch_source", side_effect=[OSError("403"), []]):
            _, rows, error = collect_with_backup(SRC, NOW.date(), NOW.date() + timedelta(days=90), [], {})
        self.assertFalse(rows)
        self.assertIn("no verifiable events", error)

    def test_recovery_handles_unavailable_feeds_and_does_not_refetch_successes(self):
        sources = [dict(SRC, id=name) for name in ("one","two")]
        with TemporaryDirectory() as folder:
            out = Path(folder) / "public.json"
            digest = Path(folder) / "digest.json"
            def partial(source, *_):
                if source["id"]=="two":
                    raise OSError("temporary failure")
                return [ROW]
            with patch("refresh.fetch_source", side_effect=partial):
                first = refresh(sources, out, digest, NOW, 90)
            with patch("refresh.fetch_source", return_value=[dict(ROW, title="Career fair")]) as calls:
                second = refresh(sources, out, digest, NOW + timedelta(hours=2), 90, retry_missed=True)
                self.assertEqual([call.args[0]["id"] for call in calls.call_args_list], ["two"])
                self.assertEqual(first["sources"][0], second["sources"][0])
                self.assertEqual(len(second["events"]), 2)
                self.assertEqual(len(json.loads(digest.read_text())["events"]), 1)
                third = refresh(sources, out, digest, NOW + timedelta(hours=3), 90, retry_missed=True)
                self.assertEqual(third, second)
                self.assertEqual(calls.call_count, 1)
                refresh(sources, out, digest, NOW + timedelta(days=1), 90, retry_missed=True)
                self.assertEqual(calls.call_count, 3)

    def test_retry_without_any_new_success_preserves_publication_time(self):
        sources = [dict(SRC, id=name) for name in ("working", "unreachable")]
        with TemporaryDirectory() as folder:
            out = Path(folder) / "public.json"
            digest = Path(folder) / "digest.json"

            def partial(source, *_):
                if source["id"] == "unreachable":
                    raise OSError("temporary failure")
                return [ROW]

            with patch("refresh.fetch_source", side_effect=partial):
                first = refresh(sources, out, digest, NOW, 90)
                snapshots = {p: p.read_bytes() for p in Path(folder).glob("*.json")}
                retry = refresh(sources, out, digest, NOW + timedelta(hours=2), 90, retry_missed=True)
                self.assertEqual(first, retry)
                self.assertEqual(snapshots, {p: p.read_bytes() for p in Path(folder).glob("*.json")})

    def test_last_success_uses_toronto_date(self):
        tag = dict(lastSuccessAt="2027-01-08T03:00:00+00:00", status="ok")
        self.assertFalse(checked_today(tag, NOW.date()))
        self.assertTrue(checked_today(tag, NOW.date() - timedelta(days=1)))
        self.assertFalse(checked_today({"status":"ok","lastSuccessAt":"invalid"}, NOW.date()))

    def test_jsonld_empty_marker_is_fail_closed(self):
        from event_sources import SourceError, _jsonld_rows
        marker = "No upcoming events yet. Please check back soon."
        source = dict(id="ukraineinfo-oshawa", kind="jsonld", url="https://example.org/events", emptyMarker=marker)
        with patch("event_sources._load", return_value=(f"<html><body><p>{marker}</p></body></html>".encode(), source["url"])):
            self.assertEqual(list(_jsonld_rows(source)), [])
        with patch("event_sources._load", return_value=(b"<html><body>Unexpected layout</body></html>", source["url"])):
            with self.assertRaises(SourceError):
                list(_jsonld_rows(source))
        without_marker = dict(id="other", kind="jsonld", url="https://example.org/events")
        with patch("event_sources._load", return_value=(f"<html><body><p>{marker}</p></body></html>".encode(), source["url"])):
            with self.assertRaises(SourceError):
                list(_jsonld_rows(without_marker))
