import json
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from event_sources import SourceError, _tribe_rows, fetch_source
from tccsa_feed import tccsa_rows


BASE = "https://tccsa.on.ca/wp-json/tribe/events/v1/events"
START = date(2027, 1, 1)
END = START + timedelta(days=90)


def source(categories):
    return {"kind": "tccsa", "url": BASE + "?categories=" + categories}


class TccsaCalendarTests(unittest.TestCase):
    def test_centres_share_one_paginated_request_and_retain_cross_postings(self):
        def item(number, *centres):
            return {"id": number, "title": f"Event {number}", "start_date": "2027-01-07",
                    "url": "https://tccsa.on.ca/activities", "all_day": True,
                    "categories": [{"id": centre, "name": "Program"} for centre in centres]}

        pages = [
            {"events": [item(1, 1418), item(2, 1419, 1417), item(3, 1420)],
             "total_pages": 2, "next_rest_url": BASE},
            {"events": [item(4, 1418, 1419), item(5, 1441), item(6, 1430)], "total_pages": 2},
        ]
        replies = [(json.dumps(page).encode(), BASE) for page in pages]
        with patch("tccsa_feed._recent", None), patch("event_sources._load", side_effect=replies) as load:
            with ThreadPoolExecutor(max_workers=4) as pool:
                results = list(pool.map(lambda ids: fetch_source(source(ids), START, END),
                                        ("1418,1419", "1420", "1417", "1441")))
            self.assertEqual(load.call_count, 2)
            for call in load.call_args_list:
                self.assertNotIn("categories=", call.args[0])
            self.assertEqual([[r["externalId"] for r in group] for group in results],
                             [["1", "2", "4"], ["3"], ["2"], ["5"]])
            self.assertTrue(all("_categoryIds" not in r for group in results for r in group))

    def test_incomplete_fetch_never_publishes_a_partial_success(self):
        calls = []
        def loader(*args):
            calls.append(args)
            yield {"_categoryIds": ["1418"]}
            if len(calls) == 1:
                raise SourceError("Publisher request failed")

        with patch("tccsa_feed._recent", None), patch("tccsa_feed.monotonic", return_value=100) as clock:
            for ids in ["1418", "1420"]:
                with self.assertRaises(SourceError):
                    list(tccsa_rows(source(ids), START, END, loader))
            self.assertEqual(len(calls), 1)
            clock.return_value += 4
            self.assertEqual(len(list(tccsa_rows(source("1418"), START, END, loader))), 1)
            list(tccsa_rows(source("1418"), START, END + timedelta(days=1), loader))
            clock.return_value += 121
            list(tccsa_rows(source("1418"), START, END + timedelta(days=1), loader))
            self.assertEqual(len(calls), 4)

    def test_missing_categories_and_unrecognized_queries_fail_closed(self):
        with self.assertRaises(SourceError):
            list(tccsa_rows(source("1418"), START, END, lambda *args: [{"title": "No category"}]))
        with self.assertRaises(SourceError):
            list(tccsa_rows(source("1418&extra=2"), START, END, _tribe_rows))
