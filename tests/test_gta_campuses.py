import sys
from pathlib import Path
import unittest
from datetime import date
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from gta_campuses import gta_rows, gta_other_rows


class AdditionalGtaCampusesTests(unittest.TestCase):
    def rows(self, key, markup):
        source = dict(id=key, url="https://example.org/events")
        return list(gta_rows(source, date(2027, 1, 1), date(2027, 3, 1),
                             lambda url: (markup.encode(), url)))

    def test_boreal_omits_other_municipalities(self):
        rows = self.rows("boreal-toronto", """<p>Cliniques mobiles Service Canada</p>
            <p>Campus de Sudbury : 7 janvier 2027</p>
            <p>Campus de Toronto : 8 janvier 2027 et 22 janvier 2027</p><hr/>""")
        self.assertEqual([r["start"] for r in rows], [date(2027,1,8), date(2027,1,22)])

    def test_mississauga_keeps_public_events_only(self):
        card = """<a class="events--link" href="/fair">
            <span class="field field-name-title">Wellness Expo</span>
            <div class="events--date">January 20 - January 20, 2027</div>
            <div class="events--time">11:00 am - 3:00 pm | RAWC Gym, UTM</div>
            <div class="field field-name-field-whats-on-audience">for all audiences</div></a>"""
        row, = self.rows("utm-campus-life", card + card.replace("all audiences", "faculty and staff"))
        self.assertEqual((row["start"].hour, row["end"].hour, row["venue"]), (11, 15, "RAWC Gym, UTM"))

    def test_guelph_humber_dated_hybrid_events(self):
        card = """<div class="description-wrapper no-image">
            <div class="field field--name-field-event-type">hybrid</div>
            <a href="/news-events/events/fair" rel="bookmark"><span>WORKSHOP</span></a>
            <div class="date-start-end-wrapper">Tuesday, January 12, 2027 11:45 AM to 12:40 PM</div></div>"""
        row, = self.rows("guelph-humber-events", card + card.replace("hybrid", "Online"))
        self.assertEqual((row["title"], row["start"].hour, row["end"].minute), ("Workshop",11,40))

    def test_tyndale_utc_times_and_venue(self):
        card = """<div class="fp-event"><h2 class="event-title-v"><a href="/visit">Visit</a></h2>
            <p><time datetime="2027-01-26T15:45:00Z">Jan 26</time></p>
            <img src="/map-pin.svg"/> Tyndale University &nbsp; <img src="/tag.svg"/></div>"""
        row, = self.rows("tyndale-events", card + card.replace("Tyndale University", "Online only"))
        self.assertEqual(row["start"].hour,10)
        self.assertEqual(row["url"],"https://example.org/visit")

    def test_tribe_excludes_administrative_and_online_sessions(self):
        with patch("gta_campuses._tribe_rows", return_value=[
                {"title": "Collegium Meeting"}, {"title":"Virtual Session"},
                {"title":"Conversation","url":"https://stmikes.utoronto.ca/event/talk"}]):
            row, = self.rows("uoft-st-michaels", "Alumni Hall 100 (AH100)<br>121 St. Joseph Street")
        self.assertIn("Alumni Hall", row["venue"])


class OtherGtaSchoolTests(unittest.TestCase):
    def rows(self, key, markup):
        source = dict(id=key, url='https://example.org/events')
        return list(gta_other_rows(source, date(2027, 1, 1), date(2027, 3, 1),
                                   lambda url: (markup.encode(), url)))

    def test_concert_distinct_performances(self):
        card = '<div class="tps-card-item-date-inner">Jan 23, 2027 {} PM</div></div><a class="tps-card-item-title h4" href="/concert/duet">Duet</a>'
        rows = self.rows('rcm-concerts', ''.join(card.format(t) for t in ['7:00','7:00','9:00']))
        self.assertEqual([r['start'].hour for r in rows], [19, 21])
        self.assertEqual(rows[0]['url'], 'https://example.org/concert/duet')

    def test_open_house(self):
        row, = self.rows('cmcc-open-house', '<h1>Winter Open House</h1> Saturday, January 23, 2027 · 10:00 a.m. - 2:00 p.m. Cost Free')
        self.assertEqual((row['start'].hour, row['end'].hour, row['price']), (10, 14, 'free'))

    def test_hiring_inquiry_excludes_archives(self):
        row, = self.rows('cmcc-events', 'Practice OpportUnity! Save the Date: In-person - Wednesday, February 17, 2027, Virtual - TBD Previous Event: Wednesday, February 11, 2026')
        self.assertEqual(row['start'], date(2027, 2, 17))
        self.assertEqual(row['opportunity']['status'], 'review')
