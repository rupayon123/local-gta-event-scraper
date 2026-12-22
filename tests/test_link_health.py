from pathlib import Path
from urllib.robotparser import RobotFileParser
from unittest.mock import patch
import sys, time, unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from link_health import apply_results, audit, key, probe, queue_for

A = 'https://example.org/listing'
B = 'https://example.org/register'
C = 'https://example.org/listing2'
STAMP = '2026-12-22'


def sample():
    return {'events': [
        {'id': 'a', 'url': A, 'region': 'Peel', 'opportunity': {'actionUrl': B},
         'contacts': [{'name':'Office', 'url':B, 'phone':'905-555-0100'}]},
        {'id': 'b', 'url': C, 'region': 'Toronto'},
    ], 'coverage': {'regions': {'Peel': 1, 'Toronto': 1}}}


class LinkHealthTests(unittest.TestCase):
    def test_dead_listing_hidden_and_live_record_unaffected(self):
        snapshot = sample()
        self.assertEqual(apply_results(snapshot, {key(A):[STAMP, 'missing']}), 1)
        self.assertEqual([e['id'] for e in snapshot['events']], ['b'])
        self.assertEqual(snapshot['coverage']['regions']['Peel'], 0)
        self.assertEqual(snapshot['linkUpdates'][A], '')

    def test_leave_good_number_and_replace_unavailable_action_link(self):
        snapshot = sample()
        apply_results(snapshot, {key(B):[STAMP,'missing']})
        event = snapshot['events'][0]
        self.assertEqual(event['opportunity']['actionUrl'], A)
        self.assertEqual(event['opportunity']['actions'], ['inquire'])
        self.assertFalse(event['contacts'][0]['url'])
        self.assertTrue(event['contacts'][0]['phone'])

    def test_official_repair_and_discovery_fallback(self):
        snapshot = sample()
        snapshot['events'][0]['url']='https://heritagetrust.on.ca/ewg/calendar/cinderella'
        snapshot['events'][1]['discoveryUrl']=A
        apply_results(snapshot, {key(C):[STAMP,'missing']})
        self.assertEqual(snapshot['events'][0]['url'],'https://www.heritagetrust.on.ca/ewg/calendar/cinderella')
        self.assertEqual(snapshot['events'][1]['url'],A)

    def test_rotates_checks_prioritizing_opportunities(self):
        events=sample()['events']
        queue,_=queue_for(events,{key(A):[STAMP,'ok']},STAMP,1)
        self.assertEqual(queue['example.org'],[B])
        self.assertFalse(queue_for(events,{key(x):[STAMP,'ok'] for x in [A,B,C]},STAMP,10)[0])

    def test_missing_page_requires_two_failed_checks_and_respects_robots(self):
        rules=RobotFileParser()
        rules.parse(['User-agent: *','Disallow: /register'])
        with patch('link_health.policy', return_value=rules), patch('link_health.time.sleep'):
            with patch('link_health.probe',side_effect=['missing','missing']) as req:
                self.assertEqual(audit([A,B],time.monotonic()+30),{A:'missing',B:'unknown'})
                self.assertEqual(req.call_count, 2)
            with patch('link_health.probe',side_effect=['missing','ok']):
                self.assertEqual(audit([A],time.monotonic()+30),{A:'ok'})
            with patch('link_health.probe', return_value='blocked') as req:
                self.assertEqual(audit([A,C],time.monotonic()+30),{A:'unknown'})
                self.assertEqual(req.call_count,1)

    def test_distinguishes_unavailable_and_missing_html(self):
        for code,html,state in [(404,'','missing'), (410,'','missing'),(403,'','blocked'),(503,'','blocked'),
                               (200,'<title>Page not found | Centre</title>','missing'),
                               (200,'<title>Writing class</title><p>A 404 page</p>','ok')]:
            with patch('link_health.get_page',return_value=(code,html)):
                self.assertEqual(probe(A),state)
