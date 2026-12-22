import importlib.util
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch


script = Path(__file__).resolve().parents[1] / "site/agent-skill/local-gta-events/scripts/search_events.py"
spec = importlib.util.spec_from_file_location("search_events", script)
agent = importlib.util.module_from_spec(spec)
spec.loader.exec_module(agent)


class AgentFocusTest(unittest.TestCase):
    def search(self, *args):
        with patch("sys.argv", ["search_events.py", *args]):
            _, filters = agent.arguments()
        now = datetime(2026, 12, 5, 12, tzinfo=timezone.utc)
        base = {"start": "2026-12-05", "region": "York"}
        events = [
            dict(base, title="Teaching expo", audiences=["teachers", "post-secondary students"],
                 interests=["conventions"], accessibility=["Wheelchair access"]),
            dict(base, title="Medical forum", audiences=["doctors", "nurses"], interests=["accessibility"]),
            dict(base, title="Emergency expo", audiences=["first responders"], region="Toronto"),
            dict(base, title="Light show", winterHoliday=True, seasonal=True, interests=["light-shows", "seasonal"],
                 opportunity={"type": "drive-through", "status": "drive-through-visit"}),
            dict(base, title="Winter term", seasonal=True, winterHoliday="false", audiences="teachers",
                 interests="markets"),
            dict(base, title="Halloween pet market", interests=["halloween", "pets", "markets"]),
            dict(base, title="Faith festival", interests=["religion", "culture"]),
            dict(base, title="Tech summit", interests=["technology", "markets-extra"]),
        ]
        total, rows = agent.search_results({"events": events}, filters, now, now.date(), now.date(), None)
        self.assertEqual(total, len(rows))
        return {row["title"]: row for row in rows}

    def test_audience_choices_match_exact_tags(self):
        for key, title in (
            ("teachers", "Teaching expo"), ("students", "Teaching expo"),
            ("doctors", "Medical forum"), ("nurses", "Medical forum"),
            ("first-responders", "Emergency expo"),
        ):
            with self.subTest(key=key):
                self.assertEqual(list(self.search("--focus", key)), [title])

    def test_combined_selection_and_region(self):
        rows = self.search("--focus", "teachers", "--focus", "students", "--focus", "first-responders",
                           "--focus", "winter-holidays", "--focus", "culture", "--region", "York")
        self.assertEqual(set(rows), {"Teaching expo", "Light show", "Faith festival"})
        self.assertIs(rows["Light show"]["winterHoliday"], True)

    def test_topic_choices_match_only_exact_tags(self):
        for key, title in (
            ("halloween", "Halloween pet market"), ("pets", "Halloween pet market"),
            ("markets", "Halloween pet market"), ("religion", "Faith festival"), ("culture", "Faith festival"),
            ("conventions", "Teaching expo"), ("accessibility", "Medical forum"), ("technology", "Tech summit"),
            ("light-shows", "Light show"), ("seasonal", "Light show"),
        ):
            with self.subTest(key=key):
                rows = self.search("--focus", key)
                self.assertEqual(list(rows), [title])
                self.assertIn(key, rows[title]["interests"])

    def test_access_features_and_topic_are_separate(self):
        self.assertEqual(list(self.search("--accessibility")), ["Teaching expo"])
        self.assertFalse(self.search("--focus", "accessibility", "--accessibility"))

    def test_opportunity_type_restricts_selected_topics(self):
        args = ("--focus", "culture", "--focus", "light-shows")
        self.assertEqual(set(self.search(*args)), {"Faith festival", "Light show"})
        self.assertEqual(list(self.search(*args, "--type", "drive-through")), ["Light show"])
        self.assertFalse(self.search("--focus", "pets", "--type", "drive-through"))

    def test_winter_holidays_and_general_seasonal_are_distinct(self):
        self.assertEqual(list(self.search("--focus", "winter-holidays")), ["Light show"])
        self.assertEqual(set(self.search("--seasonal")), {"Light show", "Winter term"})
        self.assertEqual(len(self.search()), 8)


class AgentParticipationTest(unittest.TestCase):
    @staticmethod
    def search(events, *args):
        with patch("sys.argv", ["search_events.py", *args]):
            _, filters = agent.arguments()
        now = datetime(2026, 12, 5, 12, tzinfo=timezone.utc)
        rows = [{"start": "2026-12-05", "region": "York", **event} for event in events]
        return agent.search_results({"events": rows}, filters, now, now.date(), now.date(), None)

    def test_combined_healthcare_and_finance_keep_original_audiences(self):
        events = [
            {"title": "Physician forum", "audiences": ["doctors"]},
            {"title": "Nursing summit", "audiences": ["nurses"]},
            {"title": "Joint event", "audiences": ["doctors", "nurses"]},
            {"title": "Investing 101", "interests": ["finance"]},
            {"title": "Banking expo", "interests": ["finance"], "region": "Toronto"},
            {"title": "Unrelated", "interests": ["financial-district"]},
        ]
        for key, names in (
            ("healthcare", {"Physician forum", "Nursing summit", "Joint event"}),
            ("doctors", {"Physician forum", "Joint event"}),
            ("nurses", {"Nursing summit", "Joint event"}),
            ("finance", {"Investing 101", "Banking expo"}),
        ):
            count, rows = self.search(events, "--focus", key)
            self.assertEqual(count, len(names))
            self.assertEqual({row["title"] for row in rows}, names)
        self.assertEqual(self.search(events, "--focus", "healthcare", "--focus", "finance",
                                     "--region", "York")[0], 4)
        self.assertEqual(self.search(events, "--focus", "finance", "--query", "money")[0], 2)

    def test_action_intersection_with_format_topic_and_region(self):
        expo = {"type": "public-expos", "status": "organizer-invites"}
        entries = [
            {"title": "Tech summit", "interests": ["technology"],
             "opportunity": dict(expo, actions=["sponsor", "exhibit", "exhibit", "unknown"])},
            {"title": "Winter market", "interests": ["winter-holidays"],
             "opportunity": dict(expo, type="holiday-markets", actions=["vendor"])},
            {"title": "Sponsor meeting", "opportunity": dict(expo, actions="sponsor")},
            {"title": "No actions", "opportunity": expo},
            {"title": "General event"},
        ]
        args = ("--action", "vendor", "--action", "sponsor", "--action", "exhibit")
        count, rows = self.search(entries, *args, "--limit", "1")
        self.assertEqual(count, 2)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["opportunity"]["actions"], ["exhibit", "sponsor"])
        count, rows = self.search(entries, *args, "--focus", "technology", "--type", "public-expos")
        self.assertEqual(count, 1)
        self.assertEqual(rows[0]["title"], "Tech summit")
        self.assertEqual(self.search(entries, *args, "--region", "Peel"), (0, []))
        self.assertEqual(self.search(entries, "--action", "sponsor", "--type", "holiday-markets"), (0, []))
        self.assertEqual(self.search(entries, "--opportunities")[0], 4)

    def test_all_actions_supported(self):
        for action in ("exhibit", "vendor", "sponsor", "partner", "recruit", "volunteer", "present", "visit", "inquire"):
            with self.subTest(action=action):
                entry = {"title": "Show", "opportunity": {"status": "review", "type": "public-expos", "actions": [action]}}
                self.assertEqual(self.search([entry], "--action", action)[0], 1)

    def test_public_phone_extensions_survive_in_shortlist(self):
        phone = "905-555-0100 ext. 3002"
        entries = [{"title": "Market", "contacts": [{"phone": phone}, {"phone": "not a phone"}]}]
        _, rows = self.search(entries)
        self.assertEqual(rows[0]["contacts"], [{"phone": phone}])

    def test_campus_matches_official_institution_independently_of_student_audience(self):
        entries = [
            {"title": "Open gallery", "campus": "Sheridan College"},
            {"title": "Frosh", "campus": "York University", "audiences": ["post-secondary students"]},
            {"title": "Off-site student fair", "audiences": ["post-secondary students"]},
            {"title": "Sheridan event", "campus": ["Sheridan College"]},
            {"title": "Blank institution", "campus": "  "},
        ]
        self.assertEqual(self.search(entries, "--campus")[0], 2)
        self.assertEqual(self.search(entries, "--focus", "students")[0], 2)
        count, rows = self.search(entries, "--campus", "--focus", "students")
        self.assertEqual((count, rows[0]["campus"]), (1, "York University"))
        count, rows = self.search(entries, "--campus", "sHERIdan")
        self.assertEqual((count, rows[0]["campus"]), (1, "Sheridan College"))
        self.assertEqual(self.search(entries, "--campus", "York Uni", "--region", "Peel"), (0, []))
        self.assertEqual(self.search(entries, "--query", "Sheridan College")[0], 1)
        self.assertEqual(self.search(entries, "--query", "campus")[0], 2)

    def test_orientation_with_campus_and_community_event_filters(self):
        entries = [
            {"title": "Welcome week", "campus": "Sheridan College", "interests": ["orientation"],
             "opportunity": {"type": "community-events", "status": "review", "actions": ["inquire"]}},
            {"title": "Frosh", "campus": "York University", "interests": ["orientation"]},
            {"title": "Volunteer orientation", "campus": "Sheridan College", "interests": ["orientation-extra"]},
            {"title": "Wrong shape", "interests": "orientation"},
        ]
        self.assertEqual(self.search(entries, "--focus", "orientation")[0], 2)
        count, rows = self.search(entries, "--campus", "Sheridan", "--focus", "orientation",
                                  "--type", "community-events", "--action", "inquire")
        self.assertEqual(count, 1)
        self.assertEqual(rows[0]["title"], "Welcome week")
        self.assertEqual(rows[0]["interests"], ["orientation"])

    def test_social_requires_a_supported_discovery_platform(self):
        platforms = ("Luma", "Bluesky", "Facebook", "Eventbrite", "Meetup")
        entries = [{"title": platform + " event", "discoveryPlatform": platform,
                    "discoveryUrl": "https://example.org/event"} for platform in platforms]
        entries += [
            {"title": "Social gathering", "source": "Luma", "discoveryUrl": "https://luma.com/example"},
            {"title": "Other", "discoveryPlatform": "unknown"},
            {"title": "Wrong shape", "discoveryPlatform": ["Facebook"]},
        ]
        entries[0]["opportunity"] = {"type": "public-expos", "status": "review", "actions": ["inquire"]}
        count, rows = self.search(entries, "--social")
        self.assertEqual(count, len(platforms))
        self.assertEqual({row["discoveryPlatform"] for row in rows}, set(platforms))
        self.assertTrue(all(row["discoveryUrl"] == "https://example.org/event" for row in rows))
        self.assertEqual(self.search(entries, "--social", "--action", "inquire")[0], 1)
        self.assertEqual(self.search(entries, "--social", "--query", "meetup")[0], 1)
        self.assertEqual(self.search(entries)[0], len(entries))
