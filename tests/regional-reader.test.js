import assert from 'node:assert/strict';
import test from 'node:test';
import pages from '../hosting/pages/proxy.js';
import {calendar} from '../hosting/regional/index.js';

const origin = 'https://local-gta-event-scraper.pages.dev';
const at = new Date('2027-01-01T04:59:00Z'); // December 31 in Toronto
const request = (id, init) => new Request(origin + '/api/calendars/' + id, init);
const halton = {
  title: 'Open session', startDate: '2027-01-02', pageURL: '/The-Region/Events/session',
  contactEmail: 'clerks@halton.ca', isOnline: false,
};
const park = {id: 1, title: 'Winter walk', start_date: '2027-01-04', url: 'https://cvc.ca/event/walk/'};

test('Pages routes calendar reads, email requests and static assets to separate bindings', async () => {
  const env = {};
  for (const key of ['REGIONAL', 'ALERTS', 'ASSETS']) {
    env[key] = {fetch: req => ({key, req})};
  }
  for (const [path, key] of [
    ['/api/calendars/halton-region', 'REGIONAL'], ['/api/calendars/conservation-halton/1', 'REGIONAL'],
    ['/api/subscriptions', 'ALERTS'], ['/api/subscriptions/confirm?token=example', 'ALERTS'],
    ['/api/subscriptions-other', 'ASSETS'], ['/api/calendars-old', 'ASSETS'], ['/calendar', 'ASSETS'],
  ]) {
    const req = new Request(origin + path);
    const routed = await pages.fetch(req, env);
    assert.equal(routed.key, key);
    assert.equal(routed.req, req);
  }
});

test('only fixed publishers, methods, page numbers and date windows can trigger upstream requests', async () => {
  let attempts = 0;
  for (const req of [
    request(''), request('unlisted'), request('halton-region?start=2015-01-01'),
    request('halton-region?url=https://example.org/'), request('halton-region/1'),
    request('conservation-halton'), request('conservation-halton/0'),
    request('credit-valley-terra-cotta/13'), request('credit-valley-terra-cotta/2/3'),
    request('uog-csa', {method: 'POST'}), request('conestoga-public-events', {method: 'HEAD'}),
  ]) {
    assert.equal((await calendar(req, () => { attempts++; }, null, at)).status, 404);
  }
  assert.equal(attempts, 0);
});

test('Halton uses Toronto dates and a new cache entry after midnight, without forwarding caller credentials', async () => {
  const calls = [];
  const responses = new Map();
  const cache = {
    async match(key) { return responses.get(key.url)?.clone(); },
    async put(key, response) { responses.set(key.url, response); },
  };
  const load = async (url, init) => {
    calls.push({url: new URL(url), headers: new Headers(init.headers), redirect: init.redirect});
    return Response.json([{...halton, ignored: 'unpublished field', address: {unrelated: true}}]);
  };
  const req = request('halton-region', {headers: {Cookie: 'example', Authorization: 'private'}});
  const response = await calendar(req, load, cache, at);
  assert.equal(response.status, 200);
  assert.match(response.headers.get('Cache-Control'), /max-age=900/);
  const first = await response.json();
  assert.deepEqual(first, {id: 'halton-region', page: 1, start: '2026-12-31', end: '2027-03-31',
    checkedAt: at.toISOString(), data: [halton]});
  const hit = await calendar(req, load, cache, new Date('2027-01-01T04:59:30Z'));
  assert.deepEqual(await hit.json(), first);
  assert.equal(calls.length, 1);
  const {url, headers, redirect} = calls[0];
  assert.equal(url.origin + url.pathname, 'https://www.halton.ca/api/events/GetEventsForCalendar');
  assert.deepEqual(Object.fromEntries(url.searchParams), {
    path: '/The-Region/Events', startDate: first.start, endDate: first.end,
  });
  assert.equal(headers.has('cookie'), false);
  assert.equal(headers.has('authorization'), false);
  assert.equal(redirect, 'manual');
  const nextDay = await (await calendar(req, load, cache, new Date('2027-01-01T05:00:00Z'))).json();
  assert.equal(nextDay.start, '2027-01-01');
  assert.equal(calls.length, 2);
});

test('Guelph uses a 365-day window in Toronto daylight time and publishes only event fields', async () => {
  const clubs = {day: '2027-07-12', title: 'Club fair', url: '/events/fair', host: 'CSA Clubs', time: '10 AM'};
  let published;
  const response = await calendar(request('uog-csa'), async url => {
    published = url;
    return Response.json([{...clubs, attendees: ['private']}]);
  }, null, new Date('2027-07-01T04:00:00Z'));
  assert.equal(published, 'https://csaonline.ca/wp-json/csa/v1/events?from=2027-07-01&to=2028-06-30');
  assert.deepEqual((await response.json()).data, [clubs]);
});

test('regional reader rejects redirects, errors, oversized replies and incomplete lists without caching them', async () => {
  let writes = 0;
  const cache = {async match() {}, async put() { writes++; }};
  for (const result of [
    Response.redirect('https://example.org/'), new Response(null, {status: 403}),
    new Response(null, {status: 503}), new Response('<html>Unavailable</html>'),
    Response.json([halton], {headers: {'Content-Length': '4000001'}}),
    Response.json([]), Response.json([halton, {...halton, pageURL: null}]),
  ]) {
    const response = await calendar(request('halton-region'), async () => result, cache, at);
    assert.equal(response.status, 503);
    assert.equal(response.headers.get('Cache-Control'), 'no-store');
    assert.deepEqual(await response.json(), {error: 'Calendar unavailable'});
  }
  assert.equal(writes, 0);
});

test('Terra Cotta retains its venue filter and public contacts without following publisher pagination URLs', async () => {
  const calls = [];
  const resident = {organizer: 'Park', phone: '905-555-0101', email: 'park@example.org'};
  const response = await calendar(request('credit-valley-terra-cotta/2'), async url => {
    calls.push(new URL(url));
    return Response.json({total: 101, total_pages: 3, next_rest_url: 'https://example.org/other',
      events: [{...park, organizer: {...resident, ignored: true}, venue: {city: 'Halton Hills', extra: true}}]});
  }, null, at);
  const body = await response.json();
  assert.equal(calls.length, 1);
  assert.equal(calls[0].origin, 'https://cvc.ca');
  assert.equal(calls[0].searchParams.get('venue'), '37445');
  assert.equal(calls[0].searchParams.get('page'), '2');
  assert.equal(body.page, 2);
  assert.equal(body.data.next_rest_url, true);
  assert.deepEqual(body.data.events, [{...park, organizer: [resident], venue: {city: 'Halton Hills'}, categories: []}]);
});

test('Conservation Halton rejects incomplete pages and missing continuation metadata', async () => {
  for (const data of [
    {total_pages: 2, events: [park]}, {total_pages: 13, events: [park], next_rest_url: '/next'},
    {total_pages: 1, events: []}, {total_pages: 1, events: [park, {...park, start_date: null}]},
    {total_pages: 1, events: Array(51).fill(park)},
  ]) {
    const response = await calendar(request('conservation-halton/1'), async () => Response.json(data), null, at);
    assert.equal(response.status, 503);
  }
});

test('Kitchener regional calendar is bound to the official source and limits published fields', async () => {
  const read = request('kitchener-themuseum');
  const body = ['BEGIN:VCALENDAR','VERSION:2.0','BEGIN:VEVENT','SUMMARY:Robotics workshop',
    'ATTENDEE:mailto:guest@example.org','URL:https://themuseum.ca/events/robotics/', 'END:VEVENT','END:VCALENDAR'].join('\r\n');
  const result = await calendar(read, async url => {
    assert.equal(url,'https://themuseum.ca/events/ical/');
    return new Response(body);
  },null,at);
  const value=await result.json();
  assert.match(value.data.ics,/Robotics workshop/);
  assert.doesNotMatch(value.data.ics,/guest|ATTENDEE/);
  assert.equal((await calendar(read,async()=>new Response('<html>unavailable</html>'),null,at)).status,503);
});
