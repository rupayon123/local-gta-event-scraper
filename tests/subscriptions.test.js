import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {DatabaseSync} from 'node:sqlite';
import test from 'node:test';
import {handleSubscriptionRequest, sendDailyDigests} from '../worker/subscriptions.js';

const origin = 'https://gta-events.example.net';
const endpoint = `${origin}/api/subscriptions`;
const north = 'Toronto';
const inbox = 'manager@example.net';
const now = Date.parse('2026-12-22T15:00:00Z');

function environment(t) {
  const sqlite = new DatabaseSync(':memory:');
  t.after(() => sqlite.close());
  sqlite.exec(readFileSync(new URL('../migrations/0001_subscriptions.sql', import.meta.url), 'utf8'));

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

function signup(env, filters = {}) {
  return handleSubscriptionRequest(new Request(endpoint, {
    method: 'POST',
    headers: {'Content-Type': 'application/json', Origin: origin, 'CF-Connecting-IP': '192.0.2.1'},
    body: JSON.stringify({email: inbox, filters}),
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
  assert.deepEqual(await available.json(), {enabled: true});
  const unavailable = await handleSubscriptionRequest(new Request(endpoint), {...env, MAIL_FROM: ''});
  assert.deepEqual(await unavailable.json(), {enabled: false});
  const alias = await handleSubscriptionRequest(new Request('https://alias.example.net/api/subscriptions'), env);
  assert.deepEqual(await alias.json(), {enabled: false});

  const filters = {
    regions: ['York', north], categories: ['arts-culture', 'markets'], accessibility: true,
    seasonal: true, price: 'free', dateRange: 'week',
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
  const removed = await handleSubscriptionRequest(new Request(unsubscribe, {
    method: 'POST',
    headers: {'Content-Type': 'application/x-www-form-urlencoded'},
    body: 'List-Unsubscribe=One-Click',
  }), env);
  assert.equal(removed.status, 204);
  assert.equal(sqlite.prepare('SELECT count(*) AS count FROM subscriptions').get().count, 0);
});

test('digest uses filters and consent time, survives retries, and suppresses old or repeated events', async (t) => {
  const {env, sqlite} = environment(t);
  // First send is declined transiently. The repeated call must reuse the exact idempotency key and payload.
  const mail = mockResend(t, [503, 200]);
  const clock = t.mock.method(Date, 'now', () => now);
  sqlite.prepare('INSERT INTO subscriptions VALUES (?, ?, ?, ?)').run(crypto.randomUUID(), inbox,
    JSON.stringify({
      query: 'winter', regions: ['Toronto'], categories: ['arts-culture'], price: 'free', dateRange: 'week',
      accessibility: true, seasonal: true,
    }), now - 86400000);
  const base = {
    id: 'only-match', title: 'Winter market', region: north, category: 'arts-culture', price: 'free',
    accessibility: true, seasonal: true, url: 'https://artist.example.net/market',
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
    {...base, id: 'outside-window', title: 'February winter market', start: '2027-02-01', end: null},
  ];
  const snapshot = {updatedAt: '2026-12-22T14:00:00Z', events};
  await assert.rejects(sendDailyDigests(env, snapshot), /HTTP 503/);
  assert.deepEqual(await sendDailyDigests(env, snapshot), {status: 'sent', sent: 1});
  assert.deepEqual(mail[0], mail[1]);
  assert.equal(mail[1].data.length, 1);
  assert.match(mail[1].data[0].text, /1 new event matches/);
  assert.match(mail[1].data[0].text, /Winter market/);
  assert.doesNotMatch(mail[1].data[0].text, /Winter in Durham|No seasonal tag/);
  assert.deepEqual(await sendDailyDigests(env, snapshot), {status: 'already_sent', sent: 0});
  clock.mock.mockImplementation(() => now + 86400000);
  assert.deepEqual(await sendDailyDigests(env, snapshot), {status: 'empty', sent: 0});
  assert.equal(mail.length, 2);
});

test('invalid or cross-origin signup requests do not send email', async (t) => {
  const {env} = environment(t);
  const mail = mockResend(t);
  assert.equal((await signup(env, {regions: ['Mississauga']})).status, 400);
  const crossSite = await handleSubscriptionRequest(new Request(endpoint, {
    method: 'POST',
    headers: {'Content-Type': 'application/json', Origin: 'https://other.example.net'},
    body: JSON.stringify({email: inbox, filters: {}}),
  }), env);
  assert.equal(crossSite.status, 403);
  assert.equal(mail.length, 0);
});
