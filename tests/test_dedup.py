import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from event_dedup import deduplicate  # noqa: E402
from event_sources import _tpl_rows  # noqa: E402
from refresh import normalized  # noqa: E402


def listing(identifier, source, title="Outdoor Expo", venue="Enercare Centre", **overrides):
    event = {
        "id": identifier, "sourceId": source, "title": title, "venue": venue,
        "url": "https://example.com/" + source, "region": "Toronto", "municipality": "Toronto",
        "localStartDay": "2027-02-19", "localEndDay": "2027-02-21",
        "allDay": True, "start": "2027-02-19", "end": "2027-02-22",
        "discoveredAt": "2026-12-23T12:00:00+00:00"
    }
    event.update(overrides)
    return event


def daily(identifier, day, hour, **overrides):
    return listing(identifier, "toronto-festivals", "Outdoor Expo 2027", allDay=False,
                   localStartDay=day, localEndDay=day, start=f"{day}T{hour}:00-05:00", end=None,
                   **overrides)


class DedupTests(unittest.TestCase):
    def test_closed_aliases_never_duplicate_library_entries(self):
        original = {"EventID": "1234", "LocationName": "Bloor/Gladstone", "Title": "Toddler Time"}
        closed = dict(original, LocationName="Bloor/Gladstone - Closed")
        rows = list(_tpl_rows(json.dumps([closed, original])))
        self.assertEqual([row["venue"] for row in rows], ["Bloor/Gladstone"])

    def test_daily_city_hours_and_venue_are_consolidated_into_the_organizer_listing(self):
        lead = listing("original", "lead-expo", venue="Enercare Centre, Hall D",
                       opportunity={"status": "organizer-invites"}, interests=["conventions"],
                       contacts=[{"role": "Sponsorship", "url": "https://example.com/sponsor"}])
        venue = listing("building", "exhibition-place", discoveredAt=None)
        city = [daily(str(day), f"2027-02-{day}", "10",
                      venue="Enercare Centre - Exhibition Grounds, 100 Princes' Blvd, Toronto, ON",
                      contacts=[{"role": "Tickets", "url": "https://example.com/tickets"}],
                      interests=["pets"]) for day in range(19, 22)]
        result = list(deduplicate([venue, *city, lead], normalized))
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["id"], "original")
        self.assertIsNone(result[0]["discoveredAt"])
        self.assertEqual(result[0]["interests"], ["conventions", "pets"])
        self.assertEqual([item["role"] for item in result[0]["contacts"]], ["Sponsorship", "Daily hours", "Tickets"])
        self.assertEqual(result[0]["opportunity"]["status"], "organizer-invites")

    def test_separate_showtimes_venues_dates_and_cities_survive(self):
        lead = listing("primary", "lead-expo", venue="Enercare Centre, Hall A")
        other_hall = listing("different hall", "exhibition-place", venue="Enercare Centre, Hall B")
        other_venue = listing("different venue", "exhibition-place", venue="The International Centre")
        other_city = listing("different city", "listing", municipality="Etobicoke")
        morning = daily("morning", "2027-02-20", "10")
        evening = daily("evening", "2027-02-20", "19")
        later = daily("later", "2027-02-22", "10")
        events = [lead, other_hall, other_venue, other_city, morning, evening, later]
        self.assertCountEqual(list(deduplicate(events, normalized)), events)

    def test_ambiguous_venues_are_not_collapsed(self):
        events = [listing("a", "lead-a", venue="Enercare Centre, Hall A"),
                  listing("b", "lead-b", venue="Enercare Centre, Hall B"),
                  listing("general", "exhibition-place")]
        self.assertCountEqual(list(deduplicate(events, normalized)), events)

    def test_tourism_alias_retains_announcement_and_original_discovery(self):
        place = dict(region="Halton", municipality="Oakville")
        social = listing("organizer", "social-oakville", "Holiday Lights by the Lake", "Coronation Park",
                         discoveryPlatform="Bluesky", discoveryUrl="https://example.com/post", **place)
        copy = listing("tourism", "visit-oakville", "Holiday Lights by the Lake 2027", "",
                       discoveredAt="2026-12-10T12:00:00+00:00", winterHoliday=True, **place)
        result = list(deduplicate([social, copy], normalized))
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["discoveryUrl"], "https://example.com/post")
        self.assertEqual(result[0]["discoveredAt"], copy["discoveredAt"])
        self.assertTrue(result[0]["winterHoliday"])

    def test_auto_show_alias_is_restricted_to_the_convention_centre(self):
        venue = "Metro Toronto Convention Centre"
        lead = listing("official", "lead-autoshow", "Canadian International AutoShow", venue)
        known = listing("alt", "metro-toronto-convention-centre", "Auto Show 2027", venue + " · North Building")
        unrelated = listing("other", "unrelated", "Auto Show 2027", venue)
        result = list(deduplicate([known, lead, unrelated], normalized))
        self.assertCountEqual([item["id"] for item in result], ["official", "other"])

    def test_matching_venue_names_with_different_addresses_are_distinct(self):
        events = [listing("main", "lead-expo", venue="The Arena, 100 Main Street"),
                  listing("alt", "venue", venue="The Arena, 250 King Street")]
        self.assertCountEqual(list(deduplicate(events, normalized)), events)

    def test_city_and_togather_need_same_showtime_and_same_organizer_link(self):
        partner = listing("other", "togather-arts", venue="Harbourfront Centre")
        city = listing("city", "toronto-festivals", venue="Harbourfront Centre, 235 Queens Quay",
                       contacts=[{"url": partner["url"]}])
        self.assertEqual(list(deduplicate([partner, city], normalized)), [city])
        partner["url"] = "https://example.com/unrelated-event"
        self.assertEqual(len(list(deduplicate([partner, city], normalized))), 2)

    def test_performing_arts_venue_wins_only_for_the_same_performance(self):
        place = dict(municipality="Burlington", region="Halton", allDay=False)
        primary = listing("venue", "burlington-performing-arts", venue="Main Theatre", **place)
        copy = listing("tourism", "discover-burlington", venue="Burlington Performing Arts Centre", **place)
        self.assertEqual(list(deduplicate([copy, primary], normalized)), [primary])
        copy["start"] = "2027-02-19T21:00-05:00"
        self.assertEqual(len(list(deduplicate([copy, primary], normalized))), 2)
