import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {DatabaseSync} from 'node:sqlite';
import test from 'node:test';
import {FOCUS_LABELS} from '../site/event-focus.js';
import worker from '../worker/index.js';
import {handleSubscriptionRequest, normalizeFilters, sendDailyDigests, USED_SLOTS_SQL} from '../worker/subscriptions.js';

const origin = 'https://gta-events.example.net';
const endpoint = `${origin}/api/subscriptions`;
const north = 'Toronto';
const inbox = 'manager@example.net';
const now = Date.parse('2026-12-22T15:00:00Z');

test('scheduled delivery waits for due subscribers, uses the smallest suitable feed and includes all eight contacts', async (t) => {
  const {env, sqlite} = environment(t);
  const mail = mockResend(t);
  t.mock.method(Date, 'now', () => now);
  const insert = sqlite.prepare('INSERT INTO subscriptions VALUES (?, ?, ?, ?)');
  const loads = [];
  const contacts = Array.from({length: 8}, (_, i) => ({
    name: `Team ${i + 1}`, role: 'Inquiries', email: `team${i + 1}@example.net`, phone: `416-555-012${i}`,
  }));
  const event = {id: 'market', title: 'Winter market', region: 'Toronto', start: '2026-12-25', allDay: true,
    discoveredAt: new Date(now - 5000).toISOString(), url: 'https://market.example.net',
    opportunity: {type: 'holiday-markets', status: 'review'}, contacts};
  env.ASSETS = {fetch: async url => {
    loads.push(new URL(url).pathname);
    return Response.json({updatedAt: new Date(now).toISOString(), events: [event]});
  }};
  const run = () => worker.scheduled({scheduledTime: now}, env);
  await run();
  insert.run(crypto.randomUUID(), 'weekly@example.net', JSON.stringify(normalizeFilters({cadence:'weekly', mode:'calendar'})), now - 10000);
  await run();
  assert.deepEqual(loads, []); // Tuesday, no subscriber due yet.
  insert.run(crypto.randomUUID(), inbox, JSON.stringify(normalizeFilters({})), now - 10000);
  await run();
  await run();
  assert.deepEqual(loads, ['/data/digest-opportunities.json']);
  assert.equal(mail.length, 1);
  const text = mail[0].data[0].text;
  assert.match(text, /Primary contact · Team 1/);
  assert.match(text, /Backup contact · Team 8 \(Inquiries\) · team8@example.net · 416-555-0127/);
  assert.equal((text.match(/Backup contact ·/g) || []).length, 7);
});

test('scheduled delivery falls back to the full digest on missing or stale opportunity feeds and rechecks filters', async (t) => {
  const {env, sqlite} = environment(t);
  const mail = mockResend(t);
  const monday = Date.parse('2027-02-01T15:00:00Z');
  t.mock.method(Date, 'now', () => monday);
  const insert = sqlite.prepare('INSERT INTO subscriptions VALUES (?, ?, ?, ?)');
  insert.run(crypto.randomUUID(), inbox, JSON.stringify(normalizeFilters({cadence: 'weekly'})), monday - 10000);
  const loads = [];
  let failure = 'missing';
  const event = {id: 'nonmatch', title: 'Regular event', start: '2027-02-05', allDay: true,
    discoveredAt: new Date(monday - 5000).toISOString(), url: 'https://example.net/event'};
  env.ASSETS = {fetch: async url => {
    loads.push(new URL(url).pathname);
    if (url.includes('digest-opportunities')) {
      if (failure === 'missing') return new Response('', {status:404});
      return Response.json({updatedAt: new Date(now).toISOString(), events: []});
    }
    return Response.json({updatedAt: new Date(monday).toISOString(), events: [event]});
  }};
  const run = () => worker.scheduled({scheduledTime: monday}, env);
  await run();
  failure = 'stale';
  await run();
  assert.equal(mail.length, 0);
  const expected = ['/data/digest-opportunities-weekly.json','/data/digest-events-weekly.json'];
  assert.deepEqual(loads, [...expected, ...expected]);
  insert.run(crypto.randomUUID(), 'monthly@example.net', JSON.stringify(normalizeFilters({cadence:'monthly', mode:'calendar'})), monday - 10000);
  await run();
  assert.equal(loads.at(-1), '/data/digest-events-monthly.json');
  assert.equal(mail.length, 1);
  assert.deepEqual(mail[0].data.map(message => message.to[0]), ['monthly@example.net']);
});

function environment(t) {
  const sqlite = new DatabaseSync(':memory:');
  t.after(() => sqlite.close());
  sqlite.exec(readFileSync(new URL('../migrations/0001_subscriptions.sql', import.meta.url), 'utf8'));
  sqlite.exec(readFileSync(new URL('../migrations/0002_delivery_policy.sql', import.meta.url), 'utf8'));

  const db = {
    prepare(sql) {
      const statement = sqlite.prepare(sql);
      let bindings = [];
      const numbered = /\?[0-9]/.test(sql);
      const execute = (method) => numbered ? statement[method](bindings) : statement[method](...bindings);
      return {
        bind(...values) {
          bindings = numbered ? Object.fromEntries(values.map((value, index) => [`?${index + 1}`, value])) : values;
          return this;
        },
        async first() {
          return execute('get') ?? null;
        },
        async all() {
          return {results: execute('all'), meta: {changes: sqlite.prepare('SELECT changes() AS count').get().count}};
        },
        async run() {
          const result = execute('run');
          return {results: [], meta: {changes: result.changes}};
        },
        async result() {
          return /(?:^\s*SELECT|\bRETURNING\b)/i.test(sql) ? this.all() : this.run();
        },
      };
    },
    async batch(statements) {
      sqlite.exec('BEGIN');
      try {
        const results = [];
        for (const statement of statements) results.push(await statement.result());
        sqlite.exec('COMMIT');
        return results;
      } catch (error) {
        sqlite.exec('ROLLBACK');
        throw error;
      }
    },
  };
  return {
    env: {
      SITE_URL: origin, SUBSCRIPTIONS: db, SUBSCRIPTION_SECRET: 'test-secret-for-local-runs-only-test-secret',
      MAIL_FROM: 'GTA Alerts <alerts@example.net>', RESEND_API_KEY: 'test-only',
    },
    sqlite,
  };
}

function mockResend(t, statuses = []) {
  const outbound = [];
  t.mock.method(globalThis, 'fetch', async (url, init) => {
    assert.match(url, /^https:\/\/api\.resend\.com\/emails(?:\/batch)?$/);
    outbound.push({url, data: JSON.parse(init.body), key: init.headers['Idempotency-Key']});
    return new Response('{}', {status: statuses.shift() ?? 200});
  });
  return outbound;
}

function signup(env, filters = {}, email = inbox) {
  return handleSubscriptionRequest(new Request(endpoint, {
    method: 'POST',
    headers: {'Content-Type': 'application/json', Origin: origin, 'CF-Connecting-IP': '192.0.2.1'},
    body: JSON.stringify({email, filters}),
  }), env);
}

function requestSample(env, input = {}, ip = '192.0.2.1', caller = origin) {
  return handleSubscriptionRequest(new Request(`${endpoint}/test`, {
    method: 'POST', headers: {'Content-Type': 'application/json', Origin: caller, 'CF-Connecting-IP': ip},
    body: JSON.stringify({email: inbox, filters: {}, eventIds: [], ...input}),
  }), env);
}

function buttonPost(url, token, env) {
  return handleSubscriptionRequest(new Request(url, {
    method: 'POST',
    headers: {'Content-Type': 'application/x-www-form-urlencoded', Origin: 'null'},
    body: new URLSearchParams({token}),
  }), env);
}

test('availability, confirmation, scanner-safe GET, sign-up cooldown and one-click opt-out', async (t) => {
  const {env, sqlite} = environment(t);
  const mail = mockResend(t);
  const available = await handleSubscriptionRequest(new Request(endpoint), env);
  assert.deepEqual(await available.json(), {enabled: true, capacity: {limit: 65, remaining: 65, full: false}});
  const unavailable = await handleSubscriptionRequest(new Request(endpoint), {...env, MAIL_FROM: ''});
  assert.deepEqual(await unavailable.json(), {enabled: false});
  const alias = await handleSubscriptionRequest(new Request('https://alias.example.net/api/subscriptions'), env);
  assert.deepEqual(await alias.json(), {enabled: false});

  const filters = {
    regions: ['York', north], categories: ['arts-culture', 'markets'], accessibility: true,
    seasonal: true, price: 'free', dateRange: 'week', mode: 'calendar',
  };
  assert.equal((await signup(env, filters)).status, 202);
  assert.equal((await signup(env, filters)).status, 202);
  assert.equal(mail.length, 1);
  const confirmUrl = mail[0].data.text.match(/https:\/\/[^\n]+\/confirm\?token=[a-f0-9]+/)[0];
  assert.ok(!confirmUrl.includes(inbox));
  const confirm = await handleSubscriptionRequest(new Request(confirmUrl), env);
  assert.match(await confirm.text(), /Confirm email alerts/);
  assert.equal(sqlite.prepare('SELECT count(*) AS count FROM subscriptions').get().count, 0);

  const token = new URL(confirmUrl).searchParams.get('token');
  const result = await buttonPost(`${endpoint}/confirm`, token, env);
  assert.match(await result.text(), /Your alerts are active/);
  assert.equal((await buttonPost(`${endpoint}/confirm`, token, env)).status, 400);
  const row = sqlite.prepare('SELECT * FROM subscriptions').get();
  assert.equal(row.email, inbox);
  assert.equal(JSON.parse(row.filters_json).seasonal, true);
  assert.equal(JSON.parse(row.filters_json).cadence, 'daily');
  assert.deepEqual(JSON.parse(row.filters_json).regions, [north, 'York']);

  const start = new Date(Date.now() + 2 * 86400000).toISOString();
  sqlite.prepare('UPDATE subscriptions SET confirmed_at = ?').run(Date.now() - 10000);
  const event = {
    id: 'match', title: 'Accessible winter market', price: 'free', category: 'markets',
    start, region: 'York', municipality: 'Markham', url: 'https://event.example.net', accessibility: true,
    seasonal: true, discoveredAt: new Date(Date.now() - 5000).toISOString(),
  };
  const snapshot = {updatedAt: new Date().toISOString(), events: [event]};
  assert.deepEqual(await sendDailyDigests(env, snapshot), {status: 'sent', sent: 1});
  const unsubscribe = mail[1].data[0].headers['List-Unsubscribe'].slice(1, -1);
  assert.ok(!unsubscribe.includes(inbox));
  const preview = await handleSubscriptionRequest(new Request(unsubscribe), env);
  assert.match(await preview.text(), /Unsubscribe from event alerts/);
  assert.equal(sqlite.prepare('SELECT count(*) AS count FROM subscriptions').get().count, 1);
  const mailForm = new FormData();
  mailForm.set('List-Unsubscribe', 'One-Click');
  const removed = await handleSubscriptionRequest(new Request(unsubscribe, {method: 'POST', body: mailForm}), env);
  assert.equal(removed.status, 204);
  assert.equal(sqlite.prepare('SELECT count(*) AS count FROM subscriptions').get().count, 0);
});

test('focus selections survive confirmation, match any selected group within other filters and reopen in Explore', async (t) => {
  const {env, sqlite} = environment(t);
  const mail = mockResend(t);
  t.mock.method(Date, 'now', () => now);
  const focus = ['first-responders', 'students', 'teachers', 'winter-holidays'];
  const response = await signup(env, {
    focus: [...focus, 'teachers'], regions: ['York'], opportunityTypes: ['public-expos'],
  });
  assert.equal(response.status, 202);
  for (const key of focus) assert.ok(mail[0].data.text.includes(FOCUS_LABELS.get(key)));
  const token = mail[0].data.text.match(/confirm\?token=([a-f0-9]+)/)[1];
  assert.equal((await buttonPost(`${endpoint}/confirm`, token, env)).status, 200);
  const row = sqlite.prepare('SELECT filters_json FROM subscriptions').get();
  assert.deepEqual(JSON.parse(row.filters_json).focus, focus);
  sqlite.prepare('UPDATE subscriptions SET confirmed_at = ?').run(now - 10000);

  const base = {
    region: 'York', start: '2026-12-24', allDay: true, url: 'https://event.example.net',
    opportunity: {type: 'public-expos', status: 'review'}, discoveredAt: new Date(now - 5000).toISOString(),
  };
  const events = [
    {title: 'Teaching expo', audiences: ['teachers']},
    {title: 'Campus fair', audiences: ['post-secondary students']},
    {title: 'Rescue expo', audiences: ['first responders']},
    {title: 'Light show', winterHoliday: true},
    {title: 'Winter semester', seasonal: true},
    {title: 'Healthcare expo', audiences: ['doctors', 'nurses']},
    {title: 'Toronto teaching expo', audiences: ['teachers'], region: 'Toronto'},
    {title: 'Holiday market', winterHoliday: true, opportunity: {type: 'holiday-markets', status: 'review'}},
  ].map((event) => ({...base, ...event, id: event.title}));
  await sendDailyDigests(env, {updatedAt: new Date(now).toISOString(), events});
  const text = mail[1].data[0].text;
  assert.match(text, /4 new events match/);
  for (const key of focus) assert.ok(text.includes(FOCUS_LABELS.get(key)));
  for (const [i, event] of events.entries()) assert.equal(text.includes(event.title), i < 4, event.title);
  const browse = new URL(text.match(/https:\/\/[^\n]+\/explore\.html\?[^\n]+/)[0]);
  assert.deepEqual(browse.searchParams.getAll('focus'), focus);
  assert.equal(browse.searchParams.get('type'), 'public-expos');
  assert.equal(browse.searchParams.get('region'), 'York');
});

test('legacy single-profession subscriptions retain their original scope before a confirmed update', async (t) => {
  const {env, sqlite} = environment(t);
  const mail = mockResend(t);
  t.mock.method(Date, 'now', () => now);
  const insert = sqlite.prepare('INSERT INTO subscriptions VALUES (?, ?, ?, ?)');
  const events = ['doctors', 'nurses'].map((key) => {
    const filters = normalizeFilters({mode: 'calendar', focus: [key]});
    insert.run(crypto.randomUUID(), `${key}@example.net`, JSON.stringify(filters), now - 10000);
    return {id: key, title: `Conference for ${key}`, audiences: [key], url: 'https://event.example.net',
      start: '2026-12-24', allDay: true, discoveredAt: new Date(now - 5000).toISOString()};
  });
  const snapshot = {updatedAt: new Date(now).toISOString(), events};
  assert.deepEqual(await sendDailyDigests(env, snapshot), {status: 'sent', sent: 2});
  for (const message of mail[0].data) {
    const key = message.to[0].split('@')[0];
    assert.match(message.text, /1 new event matches/);
    assert.ok(message.text.includes(`Conference for ${key}`));
    assert.ok(message.text.includes(`?mode=calendar&focus=${key}`));
  }
});

test('combined healthcare and finance digest filters keep independent topics and matching links', async (t) => {
  const {env, sqlite} = environment(t);
  const mail = mockResend(t);
  t.mock.method(Date, 'now', () => now);
  const insert = sqlite.prepare('INSERT INTO subscriptions VALUES (?, ?, ?, ?)');
  for (const focus of ['healthcare', 'finance']) {
    insert.run(crypto.randomUUID(), focus + '@example.net',
      JSON.stringify(normalizeFilters({mode: 'calendar', focus: [focus]})), now - 10000);
  }
  const events = [
    {title: 'Physicians session', audiences: ['doctors']},
    {title: 'Clinical practice', audiences: ['nurses']},
    {title: 'Joint symposium', interests: ['healthcare']},
    {title: 'Investing workshop', interests: ['finance']},
    {title: 'Unrelated'},
  ].map(event => ({...event, id: event.title, url: 'https://event.example.net', start: '2026-12-24',
    allDay: true, discoveredAt: new Date(now - 5000).toISOString()}));
  const snapshot = {updatedAt: new Date(now).toISOString(), events};
  assert.deepEqual(await sendDailyDigests(env, snapshot), {status: 'sent', sent: 2});
  for (const message of mail[0].data) {
    const key = message.to[0].split('@')[0];
    assert.ok(message.text.includes(FOCUS_LABELS.get(key)));
    assert.ok(message.text.includes('?mode=calendar&focus=' + key));
    for (const [index, event] of events.entries()) {
      assert.equal(message.text.includes(event.title), key === 'healthcare' ? index < 3 : index === 3);
    }
  }
});

test('school alerts keep the selected campus in confirmation, event briefs and Explore links across both modes', async (t) => {
  const {env, sqlite} = environment(t);
  const mail = mockResend(t);
  t.mock.method(Date, 'now', () => now);
  assert.equal(normalizeFilters({}).campus, '');
  assert.equal((await signup(env, {campus: 'Not a verified school'})).status, 400);
  assert.equal((await signup(env, {campus: ['York University']})).status, 400);
  const campus = 'York University';
  assert.equal((await signup(env, {campus})).status, 202);
  const confirmation = mail[0].data.text;
  assert.match(confirmation, /York University/);
  const token = confirmation.match(/confirm\?token=([a-f0-9]+)/)[1];
  assert.equal((await buttonPost(`${endpoint}/confirm`, token, env)).status, 200);
  sqlite.prepare('UPDATE subscriptions SET confirmed_at = ?').run(now - 10000);
  sqlite.prepare('INSERT INTO subscriptions VALUES (?, ?, ?, ?)').run(crypto.randomUUID(), 'all@example.net',
    JSON.stringify(normalizeFilters({mode: 'calendar', campus: 'all'})), now - 10000);

  const events = [
    {title: 'Recruiting fair', campus},
    {title: 'Visiting lecture', campus, opportunity: null},
    {title: 'Open house', campus: 'University of Toronto'},
    {title: 'City market'},
  ].map((event) => ({
    id: event.title, start: '2027-01-05', allDay: true, url: 'https://event.example.net',
    opportunity: {type: 'public-expos', status: 'review'}, discoveredAt: new Date(now - 1000).toISOString(),
    ...event,
  }));
  const snapshot = {updatedAt: new Date(now).toISOString(), events};
  assert.deepEqual(await sendDailyDigests(env, snapshot), {status: 'sent', sent: 2});
  for (const {to, text} of mail[1].data) {
    const single = to[0] === inbox;
    assert.match(text, /School · York University/);
    for (const [i, event] of events.entries()) assert.equal(text.includes(event.title), i < (single ? 1 : 3));
    const params = new URL(text.match(/https:\/\/[^\n]+\/explore\.html\?[^\n]+/)[0]).searchParams;
    assert.equal(params.get('campus'), single ? campus : 'all');
    if (!single) assert.match(text, /All campuses/);
  }
});

test('AgentMail tests only send revalidated published events and leave the actual subscription untouched', async (t) => {
  const {env, sqlite} = environment(t);
  t.mock.method(Date, 'now', () => now);
  Object.assign(env, {
    MAIL_PROVIDER: 'agentmail', MAIL_FROM: 'events@agentmail.to', AGENTMAIL_API_KEY: 'mock',
    PUBLIC_SITE_URL: 'https://public.example.net/gta/',
  });
  const insert = sqlite.prepare('INSERT INTO subscriptions VALUES (?, ?, ?, ?)');
  insert.run(crypto.randomUUID(), inbox, JSON.stringify(normalizeFilters({cadence: 'monthly'})), now - 100);
  const original = sqlite.prepare('SELECT * FROM subscriptions').get();
  const events = [
    {id: 'aa' + '1'.repeat(22), title: 'Campus gathering', audiences: ['post-secondary students'], campus: 'York University'},
    {id: 'aa' + '2'.repeat(22), title: 'Faculty gathering', audiences: ['teachers'], discoveredAt: '2026-10-01'},
    {id: 'bb' + '1'.repeat(22), title: 'Lights gathering', winterHoliday: true},
    {id: 'bb' + '2'.repeat(22), title: 'Unrequested gathering', winterHoliday: true},
  ].map((event) => ({
    ...event, start: '2026-12-28', allDay: true, region: 'York', url: 'https://events.example.net/fair',
    opportunity: {type: 'public-expos', status: 'review'}, contacts: [{email: 'contact@example.net'}],
  }));
  const fetched = [];
  const delivered = [];
  t.mock.method(globalThis, 'fetch', async (url, init) => {
    if (init.method === 'POST') {
      delivered.push({url, body: JSON.parse(init.body), key: init.headers['Idempotency-Key']});
      return Response.json({message_id: 'test-1'});
    }
    fetched.push(url.href);
    const prefix = url.pathname.split('/').at(-1).slice(0, 2);
    return Response.json({updatedAt: new Date(now), events: events.filter((event) => event.id.startsWith(prefix))});
  });
  const input = {
    email: inbox.toUpperCase(), eventIds: [events[2].id, events[1].id, events[0].id],
    filters: {regions: ['York'], minLeadDays: 2, focus: ['students', 'teachers', 'winter-holidays'], query: 'gath'},
    text: 'Untrusted input', subject: 'Untrusted input', events: [{title: 'Untrusted input'}],
  };
  const result = await requestSample(env, input, '192.0.2.1', 'https://public.example.net');
  assert.equal(result.status, 202);
  assert.equal(result.headers.get('Access-Control-Allow-Origin'), 'https://public.example.net');
  assert.deepEqual(fetched.sort(), ['aa', 'bb'].map((id) => `${env.PUBLIC_SITE_URL}data/by-id/${id}.json`));
  assert.equal(delivered.length, 1);
  const [{body, key, url}] = delivered;
  assert.equal(url, 'https://api.agentmail.to/v0/inboxes/events%40agentmail.to/messages/send');
  assert.match(key, /^test-[a-f0-9-]+$/);
  assert.deepEqual(body.to, [inbox]);
  assert.match(body.subject, /Test email/);
  assert.match(body.text, /Lights gathering[\s\S]+Faculty gathering[\s\S]+Campus gathering/);
  assert.match(body.text, /contact@example.net/);
  assert.match(body.text, /School · York University/);
  assert.doesNotMatch(JSON.stringify(body), /Untrusted input|Unrequested gathering/);
  const unsubscribe = body.text.match(/https:\/\/[^\n]+\/unsubscribe\?token=[^\n]+/)[0];
  const unsubscribePage = await handleSubscriptionRequest(new Request(unsubscribe), env);
  assert.match(await unsubscribePage.text(), /Unsubscribe from event alerts/);
  assert.deepEqual(sqlite.prepare('SELECT * FROM subscriptions').get(), original);
  for (const table of ['pending_subscriptions', 'digest_batches', 'digest_event_receipts']) {
    assert.equal(sqlite.prepare(`SELECT count(*) AS count FROM ${table}`).get().count, 0);
  }
});

test('test emails reject cross-site requests, malformed IDs, partial matches, stale shards and insufficient lead time', async (t) => {
  const {env, sqlite} = environment(t);
  t.mock.method(Date, 'now', () => now);
  sqlite.prepare('INSERT INTO subscriptions VALUES (?, ?, ?, ?)').run(crypto.randomUUID(), inbox, '{}', now - 100);
  const event = {
    id: 'a'.repeat(24), title: 'Campus gathering', start: '2026-12-23', allDay: true,
    url: 'https://events.example.net/fair', audiences: ['teachers'],
  };
  const calls = [];
  let updatedAt = new Date(now);
  t.mock.method(globalThis, 'fetch', async (url) => {
    calls.push(String(url));
    return Response.json({updatedAt, events: [event]});
  });
  const route = `${endpoint}/test`;
  assert.equal((await handleSubscriptionRequest(new Request(route), env)).status, 405);
  assert.equal((await requestSample(env, {}, '192.0.2.1', 'https://other.example.net')).status, 403);
  for (const eventIds of [null, event.id, ['../events'], [event.id, event.id], [123],
    ['1', '2', '3', '4', '5'].map((id) => id.repeat(24))]) {
    assert.equal((await requestSample(env, {eventIds})).status, 400);
  }
  assert.equal(calls.length, 0);
  const filters = {mode: 'calendar'};
  const eventIds = [event.id];
  assert.equal((await requestSample(env, {eventIds, filters: {...filters, focus: ['nurses']}})).status, 409);
  assert.equal((await requestSample(env, {eventIds, filters: {...filters, minLeadDays: 3}})).status, 409);
  assert.equal((await requestSample(env, {eventIds: [event.id, 'aa' + '1'.repeat(22)], filters})).status, 409);
  updatedAt = new Date(now - 48 * 3600000);
  assert.equal((await requestSample(env, {eventIds, filters})).status, 503);
  assert.deepEqual(calls, Array(4).fill(`${origin}/data/by-id/aa.json`));
});

test('empty Brevo samples only go to confirmed addresses, with identical responses at each test quota', async (t) => {
  const {env, sqlite} = environment(t);
  Object.assign(env, {MAIL_PROVIDER: 'brevo', BREVO_API_KEY: 'mock'});
  const clock = t.mock.method(Date, 'now', () => now);
  const sent = [];
  t.mock.method(globalThis, 'fetch', async (url, init) => {
    sent.push({url, body: JSON.parse(init.body)});
    return Response.json({messageId: 'test-2'}, {status: 201});
  });
  const addresses = Array.from({length: 12}, (_, i) => `confirmed-${i}@example.net`);
  const insert = sqlite.prepare('INSERT INTO subscriptions VALUES (?, ?, ?, ?)');
  for (const email of addresses) insert.run(crypto.randomUUID(), email, '{}', now - 100);
  const unknown = await requestSample(env, {email: 'unknown@example.net'}, '192.0.2.30');
  assert.equal(unknown.status, 202);
  const generic = await unknown.json();
  assert.equal(generic.ok, true);
  assert.equal(sent.length, 0);
  const check = async (index, ip) => {
    const result = await requestSample(env, {
      email: addresses[index], filters: {query: 'Untrusted input', categories: ['Untrusted input']},
    }, ip);
    assert.equal(result.status, 202);
    assert.deepEqual(await result.json(), generic);
  };
  for (let i = 0; i < 5; i++) await check(i, '192.0.2.1');
  assert.equal(sent.length, 4);
  assert.equal(sent[0].url, 'https://api.brevo.com/v3/smtp/email');
  assert.deepEqual(sent[0].body.to, [{email: addresses[0]}]);
  assert.match(sent[0].body.textContent, /No matching events/);
  assert.ok(sent[0].body.textContent.includes(origin + '/explore.html'));
  assert.match(sent[0].body.textContent, /\/unsubscribe\?token=/);
  assert.doesNotMatch(JSON.stringify(sent[0]), /Untrusted input/);
  await check(0, '192.0.2.2');
  assert.equal(sent.length, 4);
  clock.mock.mockImplementation(() => now + 3600000);
  await check(0, '192.0.2.2');
  assert.equal(sent.length, 5);
  for (let i = 4; i < addresses.length; i++) await check(i, `192.0.2.${i}`);
  assert.equal(sent.length, 10);
  clock.mock.mockImplementation(() => now + 86400000);
  await check(11, '192.0.2.11');
  assert.equal(sent.length, 11);
  const buckets = sqlite.prepare('SELECT bucket FROM subscription_rate_limits').all();
  assert.doesNotMatch(JSON.stringify(buckets), /@example.net|192\.0\.2\./);
});

test('unavailable test delivery never reports provider rejection as success', async (t) => {
  const {env, sqlite} = environment(t);
  const mail = mockResend(t, [503]);
  sqlite.prepare('INSERT INTO subscriptions VALUES (?, ?, ?, ?)').run(crypto.randomUUID(), inbox, '{}', now - 100);
  assert.equal((await requestSample({...env, MAIL_FROM: ''})).status, 503);
  assert.equal((await requestSample(env)).status, 503);
  assert.equal(mail.length, 1);
});

test('frequency and date windows follow Toronto calendar days and retain older matching discoveries', async (t) => {
  const {env, sqlite} = environment(t);
  const mail = mockResend(t);
  let runAt = Date.parse('2026-12-28T02:00:00Z'); // Sunday evening in Toronto.
  t.mock.method(Date, 'now', () => runAt);
  const insert = sqlite.prepare('INSERT INTO subscriptions VALUES (?, ?, ?, ?)');
  for (const [email, region, dateRange, cadence] of [
    ['daily@example.net', 'Durham', 'two-weeks', 'daily'],
    ['weekly@example.net', 'Toronto', 'two-weeks', 'weekly'],
    ['monthly@example.net', 'Peel', 'four-weeks', 'monthly'],
  ]) {
    const filters = normalizeFilters({mode: 'calendar', regions: [region], dateRange, cadence, minLeadDays: 4});
    if (cadence === 'daily') delete filters.cadence; // Subscribers saved before frequency existed.
    insert.run(crypto.randomUUID(), email, JSON.stringify(filters), Date.parse('2026-12-01T15:00:00Z'));
  }

  const events = [
    ['daily', 'Last day in the daily two-week window', 'Durham', '2027-01-09', '2026-12-26T15:00:00Z'],
    ['daily-too-soon', 'Too little advance notice', 'Durham', '2026-12-29', '2026-12-26T15:00:00Z'],
    ['weekly', 'Last day in the weekly two-week window', 'Toronto', '2027-01-10', '2026-12-20T15:00:00Z'],
    ['weekly-too-late', 'Outside the two-week window', 'Toronto', '2027-01-11', '2026-12-20T15:00:00Z'],
    ['monthly', 'Last day in the monthly four-week window', 'Peel', '2027-01-28', '2026-12-05T15:00:00Z'],
    ['monthly-too-late', 'Outside the four-week window', 'Peel', '2027-01-29', '2026-12-05T15:00:00Z'],
  ].map(([id, title, region, start, discoveredAt]) => ({
    id, title, region, start, discoveredAt, allDay: true, url: 'https://events.example.net/calendar',
  }));
  const run = () => sendDailyDigests(env, {updatedAt: new Date(runAt).toISOString(), events});

  assert.deepEqual(await run(), {status: 'sent', sent: 1});
  assert.deepEqual(mail[0].data[0].to, ['daily@example.net']);
  assert.match(mail[0].data[0].text, /Last day in the daily two-week window/);
  assert.doesNotMatch(mail[0].data[0].text, /Too little advance notice/);

  runAt = Date.parse('2026-12-28T15:00:00Z'); // Monday morning in Toronto.
  assert.deepEqual(await run(), {status: 'sent', sent: 1});
  assert.deepEqual(mail[1].data[0].to, ['weekly@example.net']);
  assert.match(mail[1].data[0].text, /Weekly \(Mondays\)/);
  assert.match(mail[1].data[0].text, /Last day in the weekly two-week window/);
  assert.match(mail[1].data[0].text, /date=two-weeks/);
  assert.doesNotMatch(mail[1].data[0].text, /Outside the two-week window/);
  assert.deepEqual(await run(), {status: 'already_sent', sent: 0});

  runAt = Date.parse('2027-01-01T02:00:00Z'); // Still December 31 in Toronto.
  assert.deepEqual(await run(), {status: 'empty', sent: 0});
  runAt = Date.parse('2027-01-01T15:00:00Z');
  assert.deepEqual(await run(), {status: 'sent', sent: 1});
  assert.deepEqual(mail[2].data[0].to, ['monthly@example.net']);
  assert.match(mail[2].data[0].text, /Monthly \(1st of the month\)/);
  assert.match(mail[2].data[0].text, /Last day in the monthly four-week window/);
  assert.match(mail[2].data[0].text, /date=four-weeks/);
  assert.doesNotMatch(mail[2].data[0].text, /Outside the four-week window/);
  assert.equal(mail.length, 3);
});

test('monthly receipts outlast the discovery window to exclude a previously delivered future event', async (t) => {
  const {env, sqlite} = environment(t);
  const mail = mockResend(t);
  let runAt = Date.parse('2027-01-01T15:00:00Z');
  t.mock.method(Date, 'now', () => runAt);
  const filters = normalizeFilters({mode: 'calendar', cadence: 'monthly'});
  sqlite.prepare('INSERT INTO subscriptions VALUES (?, ?, ?, ?)').run(crypto.randomUUID(), inbox,
    JSON.stringify(filters), Date.parse('2026-12-01T15:00:00Z'));
  const events = [{id: 'future-event', title: 'February market', start: '2027-02-18',
    discoveredAt: '2026-12-31T16:00:00Z', allDay: true, url: 'https://events.example.net/market'}];
  const run = () => sendDailyDigests(env, {updatedAt: new Date(runAt).toISOString(), events});
  assert.deepEqual(await run(), {status: 'sent', sent: 1});
  runAt = Date.parse('2027-02-01T15:00:00Z');
  assert.deepEqual(await run(), {status: 'empty', sent: 0});
  assert.equal(mail.length, 1);
});

test('digest uses filters and consent time, survives retries, and suppresses old or repeated events', async (t) => {
  const {env, sqlite} = environment(t);
  // First send is declined transiently. The repeated call must reuse the exact idempotency key and payload.
  const mail = mockResend(t, [503, 200]);
  const clock = t.mock.method(Date, 'now', () => now);
  sqlite.prepare('INSERT INTO subscriptions VALUES (?, ?, ?, ?)').run(crypto.randomUUID(), inbox,
    JSON.stringify({
      query: 'winter educator', regions: ['Toronto'], categories: ['arts-culture'], price: 'free', dateRange: 'week',
      accessibility: true, seasonal: true,
    }), now - 86400000);
  const base = {
    id: 'only-match', title: 'Winter market', region: north, category: 'arts-culture', price: 'free',
    accessibility: true, seasonal: true, url: 'https://artist.example.net/market',
    audiences: ['teachers'], audienceKeywords: 'teachers educator school staff',
    start: '2026-12-24', end: '2026-12-25', allDay: true, discoveredAt: '2026-12-22T07:00:00Z',
  };
  const events = [
    base,
    {...base, id: 'wrong-region', title: 'Winter in Durham', region: 'Durham'},
    {...base, id: 'wrong-category', title: 'Winter hockey', category: 'sports'},
    {...base, id: 'not-confirmed-yet', title: 'Old winter market', discoveredAt: '2026-12-21T07:00:00Z'},
    {...base, id: 'wrong-price', title: 'Pricey winter market', price: 'paid'},
    {...base, id: 'not-seasonal', title: 'No seasonal tag winter market', seasonal: false},
    {...base, id: 'no-accessibility', title: 'No accessibility winter market', accessibility: false},
    {...base, id: 'wrong-search', title: 'Spring market'},
    {...base, id: 'wrong-audience', title: 'Winter concert', audienceKeywords: undefined},
    {...base, id: 'outside-window', title: 'February winter market', start: '2027-02-01', end: null},
  ];
  const snapshot = {updatedAt: '2026-12-22T14:00:00Z', events};
  await assert.rejects(sendDailyDigests(env, snapshot), /HTTP 503/);
  assert.deepEqual(await sendDailyDigests(env, snapshot), {status: 'sent', sent: 1});
  assert.deepEqual(mail[0], mail[1]);
  assert.equal(mail[1].data.length, 1);
  assert.match(mail[1].data[0].text, /1 new event matches/);
  assert.match(mail[1].data[0].text, /Winter market/);
  assert.match(mail[1].data[0].text, /\?mode=calendar&/);
  assert.doesNotMatch(mail[1].data[0].text, /Winter in Durham|No seasonal tag|Winter concert/);
  assert.deepEqual(await sendDailyDigests(env, snapshot), {status: 'already_sent', sent: 0});
  clock.mock.mockImplementation(() => now + 86400000);
  assert.deepEqual(await sendDailyDigests(env, snapshot), {status: 'empty', sent: 0});
  assert.equal(mail.length, 2);
});

test('full-capacity digest bounds its D1 row and saves only shown events for duplicate protection', async (t) => {
  const {env, sqlite} = environment(t);
  const mail = mockResend(t, [503, 200, 200]);
  let runAt = now;
  t.mock.method(Date, 'now', () => runAt);
  const filters = JSON.stringify(normalizeFilters({mode: 'calendar'}));
  const insert = sqlite.prepare('INSERT INTO subscriptions VALUES (?, ?, ?, ?)');
  for (let i = 0; i < 65; i++) {
    insert.run(crypto.randomUUID(), `test-${i}@example.net`, filters, now - 86400000);
  }
  const longContactUrl = `https://events.example.net/contact?source=${'a'.repeat(980)}`;
  const contacts = Array.from({length: 6}, (_, i) => ({
    name: `Organizer ${i}`, role: 'Public contact', email: `organizer-${i}@example.net`, url: longContactUrl,
  }));
  const events = Array.from({length: 3500}, (_, i) => ({
    id: i.toString(16).padStart(64, '0'),
    title: `Broad event [${i}]`,
    region: north,
    start: '2027-01-27',
    allDay: true,
    discoveredAt: new Date(now - 5000).toISOString(),
    url: i === 0 ? `https://events.example.net/long?ref=${'x'.repeat(25000)}` : 'https://events.example.net/listing',
    contacts,
  }));
  const run = () => sendDailyDigests(env, {updatedAt: new Date(runAt).toISOString(), events});

  await assert.rejects(run(), /HTTP 503/);
  const {payload_json: payload} = sqlite.prepare('SELECT payload_json FROM digest_batches').get();
  assert.ok(Buffer.byteLength(payload) < 2_000_000);
  const {entries} = JSON.parse(payload);
  const shown = entries[0].events;
  assert.equal(entries.length, 65);
  assert.ok(shown.length > 1 && shown.length < 8);
  for (const entry of entries) {
    assert.ok(Buffer.byteLength(JSON.stringify(entry)) <= 24_000);
    assert.equal(entry.count, events.length);
    assert.equal(entry.lines.length, entry.events.length);
    assert.deepEqual(entry.events, shown);
  }
  assert.match(entries[0].lines[0], /See the full event listing/);
  assert.match(entries[0].lines[1], /Organizer 5/);
  const receipts = sqlite.prepare('SELECT event_ids_json FROM digest_event_receipts').all();
  assert.equal(receipts.length, 65);
  assert.ok(receipts.every((receipt) => receipt.event_ids_json === JSON.stringify(shown)));
  assert.match(mail[0].data[0].text, /3500 new events match/);
  assert.match(mail[0].data[0].text, new RegExp(`including ${events.length - shown.length} more`));
  assert.deepEqual(await run(), {status: 'sent', sent: 65});
  assert.deepEqual(mail[0], mail[1]);

  runAt += 86400000;
  assert.deepEqual(await run(), {status: 'sent', sent: 65});
  assert.doesNotMatch(mail[2].data[0].text, /Broad event \[0\]/);
  assert.ok(mail[2].data[0].text.includes(`Broad event [${shown.length}]`));
  assert.match(mail[2].data[0].text, new RegExp(`${events.length - shown.length} new events match`));
});

test('invalid or cross-origin signup requests do not send email', async (t) => {
  const {env} = environment(t);
  const mail = mockResend(t);
  assert.equal((await signup(env, {regions: ['Mississauga']})).status, 400);
  assert.equal((await signup(env, {focus: 'teachers'})).status, 400);
  assert.equal((await signup(env, {focus: ['students', 'other']})).status, 400);
  assert.equal((await signup(env, {opportunityType: 'unrecognized'})).status, 400);
  assert.equal((await signup(env, {opportunityTypes: ['holiday-markets', 'unrecognized']})).status, 400);
  assert.equal((await signup(env, {minLeadDays: -1})).status, 400);
  assert.equal((await signup(env, {minLeadDays: 366})).status, 400);
  assert.equal((await signup(env, {minLeadDays: '2'})).status, 400);
  assert.equal((await signup(env, {cadence: 'hourly'})).status, 400);
  const crossSite = await handleSubscriptionRequest(new Request(endpoint, {
    method: 'POST',
    headers: {'Content-Type': 'application/json', Origin: 'https://other.example.net'},
    body: JSON.stringify({email: inbox, filters: {}}),
  }), env);
  assert.equal(crossSite.status, 403);
  assert.equal(mail.length, 0);
});

test('allows exact public site origin, filters opportunities, and preserves Pages URL in links', async (t) => {
  const {env, sqlite} = environment(t);
  const publicOrigin = 'https://publisher.github.io';
  const publicSite = `${publicOrigin}/local-gta-event-scraper/`;
  env.PUBLIC_SITE_URL = publicSite;
  const mail = mockResend(t);
  t.mock.method(Date, 'now', () => now);

  const get = await handleSubscriptionRequest(new Request(endpoint, {headers: {Origin: publicOrigin}}), env);
  assert.deepEqual(await get.json(), {enabled: true, capacity: {limit: 65, remaining: 65, full: false}});
  assert.equal(get.headers.get('Access-Control-Allow-Origin'), publicOrigin);
  const preflight = (caller) => handleSubscriptionRequest(new Request(endpoint, {
    method: 'OPTIONS', headers: {
      Origin: caller, 'Access-Control-Request-Method': 'POST', 'Access-Control-Request-Headers': 'content-type',
    },
  }), env);
  const allowed = await preflight(publicOrigin);
  assert.equal(allowed.status, 204);
  assert.equal(allowed.headers.get('Access-Control-Allow-Origin'), publicOrigin);
  assert.equal(allowed.headers.get('Access-Control-Allow-Credentials'), null);
  const rejected = await preflight(publicOrigin + '.other.example');
  assert.equal(rejected.status, 403);
  assert.equal(rejected.headers.get('Access-Control-Allow-Origin'), null);

  const registered = await handleSubscriptionRequest(new Request(endpoint, {
    method: 'POST',
    headers: {Origin: publicOrigin, 'Content-Type': 'application/json'},
    body: JSON.stringify({email: inbox, filters: {regions: ['Toronto'], opportunityTypes: ['pet-shows', 'holiday-markets']}}),
  }), env);
  assert.equal(registered.status, 202);
  assert.equal(registered.headers.get('Access-Control-Allow-Origin'), publicOrigin);
  const confirmationUrl = mail[0].data.text.match(/https:\/\/[^\n]+\/confirm\?token=[a-f0-9]+/)[0];
  assert.equal(new URL(confirmationUrl).origin, origin);
  const confirmationPage = await handleSubscriptionRequest(new Request(confirmationUrl), env);
  assert.ok((await confirmationPage.text()).includes(publicSite));
  const confirmed = await buttonPost(`${endpoint}/confirm`, new URL(confirmationUrl).searchParams.get('token'), env);
  assert.equal(confirmed.status, 200);
  const subscriber = sqlite.prepare('SELECT * FROM subscriptions').get();
  assert.equal(JSON.parse(subscriber.filters_json).mode, 'opportunities');
  assert.deepEqual(JSON.parse(subscriber.filters_json).opportunityTypes, ['holiday-markets', 'pet-shows']);
  sqlite.prepare('UPDATE subscriptions SET confirmed_at = ?').run(now - 10000);

  const event = {id: 'market', title: 'Winter bazaar', region: 'Toronto', start: '2026-12-23', allDay: true,
    discoveredAt: new Date(now - 5000).toISOString(), url: 'https://market.example.net/bazaar',
    opportunity: {type: 'holiday-markets', status: 'organizer-invites', label: 'Vendor applications open',
      actionUrl: 'https://market.example.net/apply'}};
  const events = [event,
    {...event, id: 'calendar-item', title: 'Regular calendar listing', opportunity: null},
    {...event, id: 'pet-show', title: 'Pet show and convention',
      opportunity: {type: 'pet-shows', status: 'review'}},
    {...event, id: 'other-opportunity', title: 'Other opportunity',
      opportunity: {type: 'public-expos', status: 'review'}}];
  assert.deepEqual(await sendDailyDigests(env, {updatedAt: new Date(now).toISOString(), events}), {status: 'sent', sent: 1});
  const message = mail[1].data[0].text;
  assert.match(message, /Vendor applications open/);
  assert.match(message, /Pet show and convention/);
  assert.ok(message.includes(`${publicSite}explore.html?type=holiday-markets&type=pet-shows&region=Toronto`));
  assert.doesNotMatch(message, /Regular calendar listing|Other opportunity/);
});

test('Brevo uses the generic sender and delivers an event brief with Toronto lead time and published contacts', async (t) => {
  const {env, sqlite} = environment(t);
  env.MAIL_PROVIDER = 'brevo';
  env.MAIL_FROM = 'project-alerts@example.net';
  env.BREVO_API_KEY = 'mock-brevo-key';
  delete env.RESEND_API_KEY;
  const sent = [];
  t.mock.method(globalThis, 'fetch', async (url, init) => {
    assert.equal(url, 'https://api.brevo.com/v3/smtp/email');
    assert.equal(init.headers['api-key'], 'mock-brevo-key');
    assert.equal(init.headers.Authorization, undefined);
    sent.push(JSON.parse(init.body));
    const result = [{status: 201}, {status: 503}, {status: 400, code: 'duplicate_parameter'}][sent.length - 1];
    return Response.json({code: result.code}, {status: result.status});
  });
  // Toronto is still December 21 at this UTC hour.
  const runAt = Date.parse('2026-12-22T02:00:00Z');
  t.mock.method(Date, 'now', () => runAt);
  const availability = await handleSubscriptionRequest(new Request(endpoint), env);
  assert.deepEqual(await availability.json(), {enabled: true, capacity: {limit: 65, remaining: 65, full: false}});
  const registered = await signup(env, {dateRange: 'week', minLeadDays: 3, opportunityType: 'holiday-markets'});
  assert.equal(registered.status, 202);
  assert.deepEqual(sent[0].sender, {name: 'Local GTA & Ontario Event Hunter', email: 'project-alerts@example.net'});
  assert.deepEqual(sent[0].to, [{email: inbox}]);
  assert.match(sent[0].headers.idempotencyKey, /^[a-f0-9-]{36}$/);
  assert.match(sent[0].textContent, /At least 3 days before the event/);
  const confirm = sent[0].textContent.match(/https:\/\/[^\n]+\/confirm\?token=[a-f0-9]+/)[0];
  const confirmed = await buttonPost(`${endpoint}/confirm`, new URL(confirm).searchParams.get('token'), env);
  assert.equal(confirmed.status, 200);
  const {opportunityTypes, ...storedFilters} = JSON.parse(sqlite.prepare('SELECT filters_json FROM subscriptions').get().filters_json);
  assert.equal(storedFilters.minLeadDays, 3);
  assert.deepEqual(opportunityTypes, ['holiday-markets']);
  sqlite.prepare('UPDATE subscriptions SET confirmed_at = ?, filters_json = ?').run(runAt - 10000,
    JSON.stringify({...storedFilters, opportunityType: 'holiday-markets'}));

  const match = {
    id: 'lead-match', title: 'Winter market', region: 'York', municipality: 'Markham', venue: 'Market Hall',
    url: 'https://events.example.net/winter', source: 'Local Market Association',
    sourceUrl: 'https://events.example.net/calendar',
    opportunity: {
      type: 'holiday-markets', status: 'organizer-invites', label: 'Apply to exhibit',
      detail: 'Applications for community exhibitors are open.', actionUrl: 'https://events.example.net/apply',
    },
    contacts: [
      {name: 'Exhibitor team', role: 'Applications', email: 'vendors@example.net', url: 'https://events.example.net/team'},
      {name: 'Organizer office', role: 'Backup', phone: '+1 416 555 0100'},
    ],
    price: 'paid', accessibility: ['Wheelchair accessible entrance'], allDay: false,
    discoveredAt: new Date(runAt - 5000).toISOString(),
    start: '2026-12-24T19:00:00-05:00', end: '2026-12-24T22:00:00-05:00',
    localStartDay: '2026-12-24', localEndDay: '2026-12-24',
  };
  const tooSoon = {...match, id: 'too-soon', title: 'Event starting too soon',
    start: '2026-12-23T19:00:00-05:00', end: '2026-12-23T22:00:00-05:00',
    localStartDay: '2026-12-23', localEndDay: '2026-12-23'};
  const snapshot = {updatedAt: new Date(runAt).toISOString(), events: [tooSoon, match]};
  assert.deepEqual(await sendDailyDigests(env, snapshot), {status: 'sent', sent: 1});
  assert.deepEqual(sent[1], sent[2]);
  assert.equal(sent[1].to, undefined);
  assert.equal(sent[1].messageVersions.length, 1);
  const [digest] = sent[1].messageVersions;
  assert.deepEqual(digest.to, [{email: inbox}]);
  for (const text of [
    'Winter market', 'Dec 24, 2026', 'Market Hall · Markham · York', 'Admission · Paid',
    'Accessibility · Wheelchair accessible entrance', 'Organizer invites participation',
    'Applications for community exhibitors are open.', 'https://events.example.net/apply',
    'https://events.example.net/winter', 'https://events.example.net/calendar',
    'vendors@example.net', 'Organizer office (Backup) · +1 416 555 0100', 'lead=3&unit=days', '/unsubscribe?token=',
  ]) assert.ok(digest.textContent.includes(text), text);
  assert.doesNotMatch(digest.textContent, /Event starting too soon/);
  assert.deepEqual(await sendDailyDigests(env, snapshot), {status: 'already_sent', sent: 0});
  assert.equal(sent.length, 3);
});

test('participation choices narrow a topic and social filter across alerts independently of format', async (t) => {
  const {env, sqlite} = environment(t);
  t.mock.method(Date, 'now', () => now);
  const mail = mockResend(t);
  assert.throws(() => normalizeFilters({social: 'yes'}));
  const filters = {opportunityTypes: ['sponsor', 'exhibit'], social: true, focus: ['accessibility']};
  assert.equal((await signup(env, filters)).status, 202);
  const message = mail[0].data.text;
  assert.match(message, /Exhibit or book a booth, Sponsor an event/);
  assert.match(message, /Social listings/);
  const token = message.match(/confirm\?token=([a-f0-9]+)/)[1];
  assert.equal((await buttonPost(`${endpoint}/confirm`, token, env)).status, 200);
  sqlite.prepare('UPDATE subscriptions SET confirmed_at = ?').run(now - 10000);
  const base = {
    start: '2027-02-12', allDay: true, url: 'https://event.example.net',
    region: 'Toronto', discoveryPlatform: 'Luma', interests: ['accessibility'],
    opportunity: {status: 'review', type: 'public-expos', actions: ['sponsor', 'partner']},
    discoveredAt: new Date(now - 1000).toISOString(),
  };
  const events = [
    {title: 'Inclusive expo'},
    {title: 'Adaptive showcase', opportunity: {...base.opportunity, type: 'community-events', actions: ['exhibit']}},
    {title: 'Inquire only', opportunity: {...base.opportunity, actions: ['inquire']}},
    {title: 'Local newsletter', discoveryPlatform: null},
    {title: 'Venue details', interests: [], accessibility: true},
  ].map((item) => ({...base, ...item, id: item.title}));
  await sendDailyDigests(env, {updatedAt: new Date(now).toISOString(), events});
  const digest = mail[1].data[0].text;
  assert.match(digest, /2 new events match/);
  for (const [index, item] of events.entries()) assert.equal(digest.includes(item.title), index < 2);
  const params = new URL(digest.match(/https:\/\/[^\n]+\/explore\.html\?[^\n]+/)[0]).searchParams;
  assert.deepEqual(params.getAll('type'), ['exhibit', 'sponsor']);
  assert.equal(params.get('social'), '1');
  assert.equal(params.get('focus'), 'accessibility');
});

test('last spot is atomic, pending links can retry and existing settings still work at capacity', async (t) => {
  const {env, sqlite} = environment(t);
  const outbound = mockResend(t);
  const add = sqlite.prepare('INSERT INTO subscriptions VALUES (?, ?, ?, ?)');
  for (let i = 0; i < 64; i++) add.run(crypto.randomUUID(), `sub${i}@example.net`, '{}', Date.now());
  const query = async () => {
    const response = await handleSubscriptionRequest(new Request(endpoint), env);
    assert.equal(response.headers.get('Cache-Control'), 'no-store');
    return response.json();
  };
  const signupAs = async (email) => {
    const pending = [];
    const response = await worker.fetch(new Request(endpoint, {
      method: 'POST', headers: {'Content-Type': 'application/json', Origin: origin, 'CF-Connecting-IP': '192.0.2.1'},
      body: JSON.stringify({email, filters: {cadence: 'weekly'}}),
    }), env, {waitUntil: job => pending.push(job)});
    assert.equal(response.status, 202);
    await Promise.all(pending);
    return response.json();
  };
  const confirm = i => buttonPost(`${endpoint}/confirm`, outbound[i].data.text.match(/confirm\?token=([a-f0-9]+)/)[1], env);
  await signupAs('first@example.net');
  await signupAs('second@example.net');
  assert.deepEqual((await query()).capacity, {limit: 65, remaining: 1, full: false});
  assert.equal((await confirm(0)).status, 200);
  assert.deepEqual(await query(), {enabled: true, capacity: {limit: 65, remaining: 0, full: true}});
  const blocked = await confirm(1);
  assert.equal(blocked.status, 429);
  assert.match(await blocked.text(), /how-to#ai-agent/);
  const fullResponse = await signupAs('third@example.net');
  assert.equal(outbound.length, 2);
  assert.deepEqual(await signupAs('sub0@example.net'), fullResponse);
  assert.equal(outbound.length, 3);
  assert.equal((await confirm(2)).status, 200);
  const settings = sqlite.prepare('SELECT filters_json FROM subscriptions WHERE email=?').get('sub0@example.net');
  assert.equal(JSON.parse(settings.filters_json).cadence, 'weekly');
  sqlite.prepare('DELETE FROM subscriptions WHERE email=?').run('sub1@example.net');
  assert.equal((await query()).capacity.remaining, 1);
  assert.equal((await confirm(1)).status, 200);
  assert.equal((await confirm(1)).status, 400);
  assert.equal((await query()).capacity.remaining, 0);
});

test('a reservation protects the last slot through confirmation without disclosing it or granting consent', async (t) => {
  const {env, sqlite} = environment(t);
  const mail = mockResend(t);
  const add = sqlite.prepare('INSERT INTO subscriptions VALUES (?, ?, ?, ?)');
  for (let i = 0; i < 64; i++) add.run(crypto.randomUUID(), `sub${i}@example.net`, '{}', now);
  const confirm = i => buttonPost(`${endpoint}/confirm`, mail[i].data.text.match(/confirm\?token=([a-f0-9]+)/)[1], env);
  const slots = () => sqlite.prepare(USED_SLOTS_SQL).get().active;
  await signup(env, {}, 'earlier@example.net');
  assert.equal(slots(), 64);
  sqlite.prepare("INSERT INTO delivery_policy VALUES (?, 'priority', ?)").run(inbox, now);
  const publicStatus = await handleSubscriptionRequest(new Request(endpoint), env);
  assert.deepEqual(await publicStatus.json(), {enabled: true, capacity: {limit: 65, remaining: 0, full: true}});
  assert.equal((await confirm(0)).status, 429);
  const unknown = await signup(env, {}, 'other@example.net');
  const reserved = await signup(env, {}, inbox.toUpperCase());
  assert.equal(unknown.status, 202);
  assert.equal(reserved.status, 202);
  assert.deepEqual(await unknown.json(), await reserved.json());
  assert.equal(mail.length, 2);
  assert.deepEqual(mail[1].data.to, [inbox]);
  assert.equal(sqlite.prepare('SELECT 1 FROM subscriptions WHERE email = ?').get(inbox), undefined);
  assert.equal((await requestSample(env)).status, 202);
  assert.equal(mail.length, 2);

  assert.equal((await confirm(1)).status, 200);
  assert.equal(slots(), 65);
  assert.equal(sqlite.prepare('SELECT mode FROM delivery_policy WHERE email = ?').get(inbox).mode, 'priority');
  assert.equal((await requestSample(env)).status, 202);
  const optOut = new URL(mail[2].data.headers['List-Unsubscribe'].slice(1, -1));
  assert.equal((await buttonPost(optOut, optOut.searchParams.get('token'), env)).status, 200);
  assert.equal(sqlite.prepare('SELECT 1 FROM delivery_policy WHERE email = ?').get(inbox), undefined);
  assert.equal(slots(), 64);
  assert.equal((await confirm(0)).status, 200);
  assert.equal(slots(), 65);
});

test('a pause frees capacity and still applies after verified filter changes, including at capacity', async (t) => {
  const {env, sqlite} = environment(t);
  const mail = mockResend(t);
  const addPolicy = sqlite.prepare('INSERT INTO delivery_policy VALUES (?, ?, ?)');
  sqlite.prepare('INSERT INTO subscriptions VALUES (?, ?, ?, ?)')
    .run(crypto.randomUUID(), inbox, JSON.stringify(normalizeFilters({})), now);
  for (let i = 0; i < 64; i++) addPolicy.run(`sub${i}@example.net`, 'priority', now);
  const capacity = async () => (await (await handleSubscriptionRequest(new Request(endpoint), env)).json()).capacity;
  assert.equal((await capacity()).remaining, 0);
  addPolicy.run(inbox, 'paused', now);
  assert.equal((await capacity()).remaining, 1);
  addPolicy.run('reserved@example.net', 'priority', now);
  assert.equal((await capacity()).full, true);
  assert.equal((await signup(env, {cadence: 'weekly'})).status, 202);
  const token = mail[0].data.text.match(/confirm\?token=([a-f0-9]+)/)[1];
  const verified = await buttonPost(`${endpoint}/confirm`, token, env);
  assert.equal(verified.status, 200);
  const html = await verified.text();
  assert.match(html, /still paused/);
  assert.doesNotMatch(html, /Your alerts are active/);
  assert.equal(JSON.parse(sqlite.prepare('SELECT filters_json FROM subscriptions').get().filters_json).cadence, 'weekly');
  assert.equal(sqlite.prepare('SELECT mode FROM delivery_policy WHERE email = ?').get(inbox).mode, 'paused');
  assert.equal((await capacity()).full, true);
  const paused = await requestSample(env);
  const unknown = await requestSample(env, {email: 'unknown@example.net'});
  assert.equal(paused.status, 202);
  assert.deepEqual(await paused.json(), await unknown.json());
  assert.deepEqual(await sendDailyDigests(env, () => assert.fail('No active recipient')), {status: 'empty', sent: 0});
  assert.equal(mail.length, 1);
  const optOut = html.match(/name="token" value="([^"]+)"/)[1];
  assert.equal((await buttonPost(`${endpoint}/unsubscribe`, optOut, env)).status, 200);
  assert.equal(sqlite.prepare('SELECT 1 FROM subscriptions WHERE email = ?').get(inbox), undefined);
  assert.equal(sqlite.prepare('SELECT 1 FROM delivery_policy WHERE email = ?').get(inbox), undefined);
  assert.equal((await capacity()).full, true);
});

test('availability cannot advertise free spots when the database is down', async (t) => {
  const {env} = environment(t);
  env.SUBSCRIPTIONS.prepare = () => { throw new Error('database offline'); };
  const availability = await handleSubscriptionRequest(new Request(endpoint), env);
  assert.equal(availability.status, 503);
  assert.deepEqual(await availability.json(), {enabled: false, capacity: null});
});

test('Kitchener subscriptions include only events in the city and preserve the filter in Explore', async (t) => {
  const {env, sqlite} = environment(t);
  const mail = mockResend(t);
  t.mock.method(Date, 'now', () => now);
  const response = await signup(env, {mode: 'calendar', regions: ['Kitchener']});
  assert.equal(response.status, 202);
  assert.match(mail[0].data.text, /Kitchener/);
  const token = mail[0].data.text.match(/confirm\?token=([a-f0-9]+)/)[1];
  assert.equal((await buttonPost(`${endpoint}/confirm`, token, env)).status, 200);
  sqlite.prepare('UPDATE subscriptions SET confirmed_at = ?').run(now - 10000);
  const events = ['Kitchener', 'Waterloo', 'Cambridge'].map((municipality, index) => ({
    region: 'Waterloo', municipality, id: String(index), title: 'Festival ' + index,
    start: '2026-12-24', allDay: true, url: 'https://events.example.net/' + index,
    discoveredAt: new Date(now - 5000).toISOString(),
  }));
  assert.deepEqual(await sendDailyDigests(env, {updatedAt: new Date(now).toISOString(), events}),
    {status: 'sent', sent: 1});
  const text = mail[1].data[0].text;
  assert.match(text, /Festival 0/);
  assert.doesNotMatch(text, /Festival [12]/);
  assert.match(text, /[?&]region=Kitchener(?:&|\s|$)/);
});
