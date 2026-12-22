import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from hosting.pages import indexnow as service


class SearchNotifications(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / 'public'
        (self.root / 'data').mkdir(parents=True)
        (self.root / 'events').mkdir()
        self.pending = self.root.parent / 'changes.json'
        self.paths = ['/', '/events', '/events/toronto-page-2']
        self.sitemap(self.paths)
        for path in self.paths:
            file = 'index.html' if path == '/' else path[1:] + '.html'
            (self.root / file).write_text('Published event')
        self.server = {}
        self.posts = []
        def fake(url, body=None):
            if body is not None:
                self.assertEqual(url, service.API)
                self.posts.append(json.loads(body))
                return 202, b''
            self.assertTrue(url.startswith(service.SITE + '/'))
            name = url.split('?', 1)[0][len(service.SITE) + 1:]
            return 200, self.server.get(name, b'<!doctype html><title>Old fallback</title>')
        for fake_target in (patch.object(service, 'request', side_effect=fake),
                            patch.object(service.time, 'sleep'), patch('builtins.print')):
            fake_target.start()
            self.addCleanup(fake_target.stop)

    def sitemap(self, paths):
        urls = ''.join(f'<url><loc>{service.SITE}{path}</loc></url>' for path in paths)
        (self.root / 'sitemap.xml').write_text(
            f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>')

    def publish(self):
        service.prepare(self.root, self.pending)
        self.server = {k: (self.root / k).read_bytes() for k in (service.KEY, service.MANIFEST, service.BASELINE)}
        service.notify(self.root, self.pending)

    def test_first_verification_then_only_changed_and_retired_pages(self):
        self.publish()
        key = self.server[service.KEY].decode()
        self.assertRegex(key, r'^[a-f0-9]{32}$')
        self.assertEqual(self.posts, [{'host': service.HOST, 'key': key,
                                       'keyLocation': service.SITE + '/indexnow.txt',
                                       'urlList': [service.SITE + p for p in self.paths]}])
        self.publish()
        self.assertEqual(len(self.posts), 1)
        self.sitemap(self.paths[:2])
        (self.root / 'events.html').write_text('Updated events')
        self.publish()
        self.assertEqual(self.posts[1]['key'], key)
        self.assertEqual(self.posts[1]['urlList'], [service.SITE + p for p in self.paths[1:]])
        self.assertNotIn(self.paths[-1], json.loads(self.server[service.MANIFEST]))

    def test_invalid_loc_or_previous_state_cannot_announce_sensitive_pages(self):
        for bad in ['/saved', '/data/events.json', '/api/subscriptions', '/calendar?email=x',
                    '/events/item#payload', '.evil.example/events', '/events/../alerts', '/events/%2F']:
            self.sitemap(self.paths + [bad])
            with self.assertRaises(ValueError):
                service.prepare(self.root, self.pending)
        self.sitemap(self.paths)
        self.server[service.BASELINE] = b'{"/subscriptions/token":"123"}'
        with self.assertRaises(ValueError):
            service.prepare(self.root, self.pending)
        self.assertFalse(self.posts)

    def test_wait_for_live_manifest_and_key(self):
        service.prepare(self.root, self.pending)
        with self.assertRaises(OSError):
            service.notify(self.root, self.pending)
        self.server[service.MANIFEST] = (self.root / service.MANIFEST).read_bytes()
        with self.assertRaises(OSError):
            service.notify(self.root, self.pending)
        self.assertFalse(self.posts)

    def test_failed_refresh_does_not_swallow_first_notifications(self):
        path = self.root / 'data/events.json'
        path.write_text(json.dumps({'sources': [{'status':'unavailable'}]}))
        self.publish()
        self.assertFalse(self.posts)
        path.write_text(json.dumps({'sources': [{'status':'ok'}, {'status':'listed'}]}))
        self.publish()
        self.assertEqual(self.posts[0]['urlList'], [service.SITE + p for p in self.paths])

    def test_no_local_notification(self):
        with patch.dict(os.environ, {}, clear=True), patch('sys.argv', ['indexnow.py', 'notify']):
            service.main()
        service.request.assert_not_called()


class RateLimits(unittest.TestCase):
    def test_no_rapid_retries_on_throttle(self):
        with patch.object(service, 'build_opener') as request:
            request.return_value.open.side_effect = HTTPError(service.API, 429, 'Rate limit', {}, None)
            self.assertEqual(service.request(service.API, b'{}')[0], 429)
            self.assertEqual(request.return_value.open.call_count, 1)
