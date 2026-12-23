"""The packaged search and the website share region, attendance and outreach semantics."""
from datetime import datetime, timezone
from pathlib import Path
import unittest
import sys
from unittest.mock import patch
import io
import json

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'site/agent-skill/local-gta-events/scripts'))
import search_events as skill


class OutreachTest(unittest.TestCase):
    now = datetime(2027, 1, 2, 15, tzinfo=timezone.utc)

    def setUp(self):
        self.base = dict(id="a", title="Campus market", municipality="Waterloo", region="Waterloo",
                         start="2027-01-03", url="https://example.org/market")
        self.lead = dict(self.base, id="b", title="Robotics Fair", municipality="Kitchener", start="2027-01-19",
                         url="https://example.org/robotics",
                         contacts=[dict(email="hello@example.org",role="Exhibitor team"),dict(phone="519-555-0100")],
                         attendance={"kind":"expected","count":900,"label":"900 expected","sourceUrl":"https://example.org/visits"},
                         opportunity=dict(type="public-expos", status="organizer-invites", actions=["sponsor","exhibit"]))

    def search(self, args, events=None):
        with patch("sys.argv", ["search_events.py", *args]):
            _, filters = skill.arguments()
        return skill.search_results(dict(events=events or [self.base,self.lead]), filters, self.now,
                                    self.now.date(), self.now.date().replace(day=31), None)

    def test_kitchener_stays_in_waterloo_and_uses_its_own_city_filter(self):
        self.assertEqual(self.search(["--region","Waterloo"])[0],2)
        self.assertEqual(self.search(["--region","Kitchener"])[0],1)
        _, results=self.search(["--near","Kitchener","--radius-km","1"])
        self.assertEqual([r["id"] for r in results],["b"])
        self.assertEqual(results[0]["distanceKm"],0)

    def test_priority_and_draft_with_provenance(self):
        _, results = self.search(["--brief","--prefer","robotics","--offer","a demo","--business","Example Inc"])
        row=results[0]
        self.assertEqual(row["id"],"b")
        self.assertEqual(row["attendance"],"900 expected")
        self.assertEqual(row["attendanceSource"],"https://example.org/visits")
        self.assertEqual(row["leadDays"],17)
        self.assertIn("Matches robotics", row["fitSignals"])
        self.assertIn("Example Inc",row["firstTouch"]["body"])
        self.assertIn("a demo",row["firstTouch"]["body"])
        self.assertEqual(row["firstTouch"]["status"],"draft")
        self.assertIn("exhibiting", self.search(["--brief","--action","exhibit"])[1][0]["firstTouch"]["subject"])
        self.assertEqual(self.search(["--exclude-id","b"])[1][0]["attendance"],"Attendance not published")
        self.assertNotIn("firstTouch", self.search([])[1][0])

    def test_no_duplicate_pitch_or_implied_participation(self):
        visit = dict(self.base, opportunity={"type":"drive-through","status":"drive-through-visit","actions":["visit"]})
        count,rows=self.search(["--brief"],[self.lead,dict(self.lead,id="next",start="2027-01-20"),visit])
        self.assertEqual(count,3)
        self.assertEqual(len(rows),2)
        self.assertNotIn("firstTouch", next(row for row in rows if row["id"]=="a"))

    def test_notice_and_local_only_inputs(self):
        output = io.StringIO()
        with patch("sys.argv",["search_events.py","--brief","--business","Example Corp"]), \
             patch("update_skill.start_update_check",return_value=lambda:{"available":"new"}), \
             patch.object(skill,"load_feed",return_value={"events":[]}) as load, patch("sys.stdout",output):
            self.assertEqual(skill.main(),0)
            load.assert_called_once_with()
        data=json.loads(output.getvalue())
        self.assertEqual(data["skillUpdate"]["available"],"new")
        self.assertTrue(data["brief"]["draftsOnly"])
        self.assertNotIn("Example Corp",output.getvalue())

    def test_radius_requires_a_centre(self):
        with patch("sys.stderr",io.StringIO()),self.assertRaises(SystemExit):
            self.search(["--radius-km","25"])
