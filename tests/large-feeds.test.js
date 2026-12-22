import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {copyFileSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import test from 'node:test';
import {pathToFileURL} from 'node:url';

test('oversize Pages feeds retain exact bytes and fail closed if an asset is missing', async t => {
  const root = mkdtempSync(join(tmpdir(), 'large-feeds-'));
  t.after(() => rmSync(root, {recursive: true, force: true}));
  const path = name => join(root, name);
  mkdirSync(path('data'));
  copyFileSync('hosting/pages/proxy.js', path('_worker.js'));
  copyFileSync('hosting/pages/routes.json', path('_routes.json'));
  const original = JSON.parse(readFileSync(path('_routes.json')));
  const build = () => execFileSync('python3', ['-c', `
from pathlib import Path
import runpy, sys
runpy.run_path('hosting/pages/large-feeds.py')['prepare'](Path(sys.argv[1]), limit=12)
`, root]);
  writeFileSync(path('data/small.json'), '["12345678"]');
  build();
  assert.deepEqual(JSON.parse(readFileSync(path('_routes.json'))), original);
  // The first cut splits a multibyte character.
  const body = Buffer.from('["123456789龍","à","🗓️"]');
  writeFileSync(path('data/events.json'), body);
  build();
  assert.equal(existsSync(path('data/events.json')), false);
  assert.equal(readFileSync(path('data/small.json'), 'utf8'), '["12345678"]');
  assert.deepEqual(JSON.parse(readFileSync(path('_routes.json'))), {
    ...original, include: [...original.include, '/data/events.json'],
  });
  // Cloudflare provides this native stream. Assert its declared length in Node.
  globalThis.FixedLengthStream = class extends TransformStream {
    constructor(length) { super(); assert.equal(length, body.length); }
  };
  t.after(() => { delete globalThis.FixedLengthStream; });
  const {default: worker} = await import(pathToFileURL(path('_worker.js')));
  const request = (method, broken) => worker.fetch(new Request('https://example.org/data/events.json?v=1', {
    method, headers: {Cookie: 'private', Range: 'bytes=0-5'},
  }), {ASSETS: {fetch(req) {
    const url = new URL(req.url);
    assert.equal(url.search, '');
    assert.equal(req.headers.has('Cookie') || req.headers.has('Range'), false);
    const bytes = readFileSync(path(url.pathname));
    if (broken && bytes.length < 12) return broken();
    return new Response(bytes, {headers: {'Content-Type': 'application/octet-stream'}});
  }}});
  const response = await request('GET');
  assert.equal(response.status, 200);
  assert.match(response.headers.get('Content-Type'), /^application\/json/);
  assert.equal(Number(response.headers.get('Content-Length')), body.length);
  assert.deepEqual(Buffer.from(await response.arrayBuffer()), body);
  assert.equal((await request('HEAD')).body, null);
  assert.equal((await request('POST')).status, 405);
  for (const bad of [
    () => new Response('missing', {status: 404}),
    () => new Response('<html>', {headers: {'Content-Type': 'text/html'}}),
    () => new Response('x', {headers: {'Content-Type': 'application/octet-stream', 'Content-Length': '1'}}),
    () => { throw new Error('Asset unavailable'); },
  ]) {
    const missing = await request('GET', bad);
    assert.equal(missing.status, 503);
    assert.equal(missing.body, null);
    assert.equal(missing.headers.get('Cache-Control'), 'no-store');
  }
});
