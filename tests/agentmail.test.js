import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {DatabaseSync} from 'node:sqlite';
import test from 'node:test';
import {sendAgentMail} from '../worker/agentmail.js';
import {emailAlertsEnabled, handleSubscriptionRequest, normalizeFilters, sendDailyDigests} from '../worker/subscriptions.js';

const origin = 'https://events.example.test';
const now = Date.parse('2026-12-22T15:00:00Z');
const snapshot = {
  updatedAt: new Date(now).toISOString(),
  events: [
    {id: 'a', url: origin + '/a', title: 'Teachers conference', audiences: ['teachers'],
      attendance: {kind:'expected',count:1200,wholeEvent:true,label:'1,200 expected · full event'}},
    {id: 'b', url: origin + '/b', title: 'School open day'},
  ].map((event) => ({...event, start: '2027-01-01', discoveredAt: new Date(now - 1000).toISOString()})),
};

function setup(t, subscribers = 0) {
  t.mock.method(Date, 'now', () => now);
  const sqlite = new DatabaseSync(':memory:');
  t.after(() => sqlite.close());
  sqlite.exec(readFileSync(new URL('../migrations/0001_subscriptions.sql', import.meta.url), 'utf8'));
  sqlite.exec(readFileSync(new URL('../migrations/0002_delivery_policy.sql', import.meta.url), 'utf8'));
  const filters = normalizeFilters({mode: 'calendar', focus: ['teachers']});
  for (let i = 0; i < subscribers; i++) {
    sqlite.prepare('INSERT INTO subscriptions VALUES (?,?,?,?)')
      .run('id-' + i, `recipient-${i}@example.test`, JSON.stringify(filters), now - 2000);
  }
  const db = {
    prepare(sql) {
      const stmt = sqlite.prepare(sql);
      let args = [];
      return {
        bind(...values) {
          args = /\?\d/.test(sql) ? [Object.fromEntries(values.map((v, i) => ['?' + (i + 1), v]))] : values;
          return this;
        },
        first: () => stmt.get(...args),
        all: () => ({results: stmt.all(...args)}),
        run: () => ({meta: stmt.run(...args)}),
      };
    },
    batch: (statements) => statements.map((query) => query.all()),
  };
  const env = {
    MAIL_PROVIDER: 'agentmail', MAIL_FROM: 'events@agentmail.to', AGENTMAIL_API_KEY: 'local-test-only',
    SITE_URL: origin, SUBSCRIPTIONS: db, SUBSCRIPTION_SECRET: 'local-secret-only-for-automated-tests',
  };
  const outgoing = [];
  const replies = [];
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    outgoing.push({url, ...options, body: JSON.parse(options.body)});
    return replies.shift() ?? Response.json({message_id: 'id', thread_id: 'thread'});
  });
  return {sqlite, env, outgoing, replies};
}

function signup(env) {
  return handleSubscriptionRequest(new Request(origin + '/api/subscriptions', {
    method: 'POST', headers: {Origin: origin, 'Content-Type': 'application/json'},
    body: JSON.stringify({email: 'subscriber@example.test', filters: {focus: ['students']}}),
  }), env);
}

test('AgentMail sends private, single-recipient confirmations from the configured inbox only', async (t) => {
  const {env, outgoing} = setup(t);
  assert.ok(emailAlertsEnabled(env));
  assert.ok(!emailAlertsEnabled({...env, MAIL_FROM: 'not a sender'}));
  assert.ok(!emailAlertsEnabled({...env, AGENTMAIL_API_KEY: ''}));
  assert.equal((await signup(env)).status, 202);
  assert.equal((await signup(env)).status, 202);
  assert.equal(outgoing.length, 1);
  const [request] = outgoing;
  assert.equal(request.method, 'POST');
  assert.equal(request.url, 'https://api.agentmail.to/v0/inboxes/events%40agentmail.to/messages/send');
  assert.equal(request.headers.Authorization, 'Bearer local-test-only');
  assert.match(request.headers['Idempotency-Key'], /^confirm-[a-z0-9-]+$/);
  assert.deepEqual(request.body.to, ['subscriber@example.test']);
  assert.match(request.body.text, /Post-secondary students/);
  assert.match(request.body.text, /\/api\/subscriptions\/confirm\?token=[a-f0-9]{64}/);
  assert.equal(request.body.from, undefined);
});

test('AgentMail rejects unavailable senders and does not claim a 429 sent a confirmation', async (t) => {
  const {env, outgoing, replies, sqlite} = setup(t);
  replies.push(new Response('{}', {status: 429, headers: {'Retry-After': '3600'}}));
  assert.equal((await signup(env)).status, 503);
  assert.equal(outgoing.length, 1);
  assert.equal(sqlite.prepare('SELECT * FROM pending_subscriptions').get(), undefined);
});

test('AgentMail observes retry delay, reusing the original key on a short 429', async (t) => {
  const {env, outgoing, replies} = setup(t);
  replies.push(new Response('{}', {status: 429, headers: {'Retry-After': '0'}}));
  const result = await sendAgentMail(env, {to: ['a@example.test'], text: 'Test', subject: 'Test'}, 'confirm-1');
  assert.equal(result.status, 200);
  assert.equal(outgoing.length, 2);
  assert.deepEqual(outgoing[0].body, outgoing[1].body);
  assert.deepEqual(outgoing[0].headers, outgoing[1].headers);
});

test('A partial AgentMail failure does not duplicate accepted digests or send to a later opt-out', async (t) => {
  const {env, sqlite, outgoing, replies} = setup(t, 3);
  replies.push(undefined, new Response('{}', {status: 429, headers: {'Retry-After': '60'}}));
  await assert.rejects(sendDailyDigests(env, snapshot), /HTTP 429/);
  const payload = JSON.parse(sqlite.prepare('SELECT payload_json FROM digest_batches').get().payload_json);
  assert.deepEqual(payload.accepted, {'id-0': true});
  assert.doesNotMatch(JSON.stringify(payload), /recipient-\d@/);
  assert.deepEqual(await sendDailyDigests(env, snapshot), {status: 'rate_limited', sent: 0});
  assert.equal(outgoing.length, 2);
  sqlite.prepare('DELETE FROM subscriptions WHERE id=?').run('id-2');
  Date.now.mock.mockImplementation(() => now + 61000);
  assert.deepEqual(await sendDailyDigests(env, snapshot), {status: 'sent', sent: 1});
  assert.deepEqual(outgoing.map((r) => r.body.to[0]), [
    'recipient-0@example.test', 'recipient-1@example.test', 'recipient-1@example.test',
  ]);
  assert.notEqual(outgoing[0].headers['Idempotency-Key'], outgoing[1].headers['Idempotency-Key']);
  assert.equal(outgoing[1].headers['Idempotency-Key'], outgoing[2].headers['Idempotency-Key']);
  assert.match(outgoing[0].body.text, /Teachers conference/);
  assert.match(outgoing[0].body.text, /Attendance · 1,200 expected · full event/);
  assert.doesNotMatch(outgoing[0].body.text, /School open day/);
  assert.match(outgoing[0].body.text, /\/api\/subscriptions\/unsubscribe\?token=/);
  assert.deepEqual(await sendDailyDigests(env, snapshot), {status: 'already_sent', sent: 0});
  assert.equal(outgoing.length, 3);
});

test('AgentMail limits each cron invocation and resumes a pre-existing larger batch', async (t) => {
  const {env, outgoing} = setup(t, 25);
  assert.deepEqual(await sendDailyDigests(env, snapshot), {status: 'partial', sent: 24});
  assert.equal(outgoing.length, 24);
  assert.deepEqual(await sendDailyDigests(env, snapshot), {status: 'sent', sent: 1});
  assert.equal(new Set(outgoing.map((r) => r.body.to[0])).size, 25);
  assert.equal(outgoing.length, 25);
});

test('priority applies to the next delivery and to remaining recipients after a partial batch', async (t) => {
  const {env, outgoing, sqlite} = setup(t, 28);
  const addPolicy = sqlite.prepare('INSERT INTO delivery_policy VALUES (?, ?, ?)');
  const address = n => `recipient-${n}@example.test`;
  addPolicy.run(address(9), 'priority', now);
  addPolicy.run(address(8), 'paused', now);
  addPolicy.run('unconfirmed@example.test', 'priority', now);
  assert.deepEqual(await sendDailyDigests(env, snapshot), {status: 'partial', sent: 24});
  assert.equal(outgoing[0].body.to[0], address(9));
  const sent = () => outgoing.map(r => r.body.to[0]);
  const remaining = Array.from({length: 28}, (_, i) => address(i))
    .filter(email => !sent().includes(email) && email !== address(8)).sort();
  assert.equal(remaining.length, 3);
  assert.equal(sqlite.prepare("SELECT 1 FROM digest_event_receipts WHERE subscription_id = 'id-8'").get(), undefined);
  addPolicy.run(remaining[1], 'paused', now + 1);
  addPolicy.run(remaining[2], 'priority', now + 1);
  assert.deepEqual(await sendDailyDigests(env, snapshot), {status: 'sent', sent: 2});
  assert.deepEqual(sent().slice(24), [remaining[2], remaining[0]]);
  assert.equal(new Set(sent()).size, 26);
  for (const skipped of [address(8), remaining[1], 'unconfirmed@example.test']) {
    assert.equal(sent().includes(skipped), false);
  }
});

test('a pause while loading a feed is checked again before dispatch', async (t) => {
  const {env, outgoing, sqlite} = setup(t, 2);
  const result = await sendDailyDigests(env, async () => {
    sqlite.prepare("INSERT INTO delivery_policy VALUES (?, 'paused', ?)").run('recipient-0@example.test', now);
    return snapshot;
  });
  assert.deepEqual(result, {status: 'sent', sent: 1});
  assert.deepEqual(outgoing.map(r => r.body.to[0]), ['recipient-1@example.test']);
});
