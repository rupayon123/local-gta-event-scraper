"""Offline distance estimates for the downloadable Local GTA Events skill."""

import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "site/agent-skill/local-gta-events/scripts/radius.py"
SPEC = importlib.util.spec_from_file_location("skill_radius", SCRIPT)
radius = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(radius)


class RadiusTests(unittest.TestCase):
    def test_centres_are_local_and_can_be_entered_with_common_spelling(self):
        with patch("socket.create_connection", side_effect=AssertionError("must stay offline")):
            self.assertEqual(radius.resolve_origin("  st catharines, ON "), "St. Catharines")
            self.assertEqual(radius.resolve_origin("orleans, Ontario, Canada"), "Orléans")
            self.assertEqual(radius.resolve_origin("whitchurch stouffville"), "Whitchurch-Stouffville")
            self.assertEqual(radius.resolve_origin("Niagara‑on‑the‑Lake"), "Niagara-on-the-Lake")
            self.assertEqual(radius.resolve_origin("sudbury"), "Sudbury")
            self.assertEqual(radius.resolve_origin("KING"), "King")
            self.assertEqual(radius.resolve_origin("King City"), "King City")
            self.assertGreaterEqual(len(radius.locations()), 100)
            for origin in radius.locations():
                self.assertEqual(radius.resolve_origin(origin), origin)
                self.assertEqual(radius.distance_km(origin, {"municipality": origin}), 0.0)

    def test_kilometres_and_outreach_boundaries(self):
        self.assertAlmostEqual(radius.distance_km("Toronto", {"municipality": "Mississauga"}), 28.7, places=1)
        self.assertAlmostEqual(radius.distance_km("Mississauga", {"municipality": "toronto, on"}), 28.7, places=1)
        self.assertLess(radius.distance_km("Toronto", {"municipality": "Waterloo"}), 100)
        self.assertGreater(radius.distance_km("Toronto", {"municipality": "Hamilton"}), 50)
        self.assertGreater(radius.distance_km("Toronto", {"municipality": "London"}), 150)
        self.assertLess(radius.distance_km("Toronto", {"municipality": "Ottawa"}), 400)

    def test_ambiguous_unknown_and_malformed_origins_fail_closed(self):
        for value in ["", None, "GTA", "York", "Toronto, Ohio", "123 Address, Toronto", {}, "London UK"]:
            with self.assertRaises(ValueError):
                radius.resolve_origin(value)

    def test_do_not_assign_a_distance_from_a_source_region_or_virtual_office(self):
        for e in [{}, None, {"region": "Toronto"}, {"venue": "Toronto City Hall"},
                  {"municipality": "unknown"}, {"municipality": "Toronto, Ohio"}]:
            self.assertIsNone(radius.distance_km("Hamilton", e))
        for venue in ["Virtual -", "Online", "Virtual via Zoom", "Virtual - Online program, Online",
                      "Digital Library (Virtual Only) -", "Virtual Branch - Virtual Room 1", "Online – webinar"]:
            self.assertIsNone(radius.distance_km("Toronto", {"municipality": "Toronto", "venue": venue}))
        hybrid = {"municipality": "Toronto", "venue": "In person at Tyndale University and Online"}
        self.assertEqual(radius.distance_km("Toronto", hybrid), 0.0)

    def test_core_municipalities_from_the_public_calendar(self):
        for name in ["Brock", "Clarington", "Scugog", "Sharon", "Ancaster", "Kingston", "King", "Newmarket",
                     "St. Catharines", "Markham", "Whitby", "Guelph", "Goderich", "Greater Sudbury", "Innisfil",
                     "Thornhill", "Huntsville", "Vaughan", "East Gwillimbury", "Barrie", "Etobicoke", "Nepean"]:
            self.assertIsNotNone(radius.distance_km("Kitchener", {"municipality": name}), name)
