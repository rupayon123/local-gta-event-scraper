import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {DatabaseSync} from 'node:sqlite';
import test from 'node:test';
import delivery from '../hosting/delivery/index.js';
import {handleSubscriptionRequest, MAX_SUBSCRIBERS} from '../worker/subscriptions.js';

const endpoint = 'https://delivery.example.test/v1/event-list';
const origin = 'https://events.example.test';
const email = 'attendee@example.test';
const secret = 'private-list-test-only-'.repeat(2);
const bytes = new TextEncoder();

async function sign(key, text) {
  const material = await crypto.subtle.importKey('raw', bytes.encode(key),
    {name: 'HMAC', hash: 'SHA-256'}, false, ['sign']);
  return Buffer.from(await crypto.subtle.sign('HMAC', material, bytes.encode(text))).toString('hex');
}

async function signed(input, {url = endpoint, time = Date.now(), key = secret, headers, overrideBody} = {}) {
  const body = JSON.stringify(input);
  const signature = await sign(key, 'list-v1\n' + time + '\n' + body);
  return new Request(url, {method: 'POST', body: overrideBody ?? body, headers: {
    'Content-Type': 'application/json', 'Content-Length': String(Buffer.byteLength(overrideBody ?? body)),
    'X-List-Time': String(time), 'X-List-Signature': signature, ...headers,
  }});
}

function fixture(t) {
  const sql = new DatabaseSync(':memory:');
  t.after(() => sql.close());
  for (const file of ['0001_subscriptions', '0002_delivery_policy']) {
    sql.exec(readFileSync(new URL('../migrations/' + file + '.sql', import.meta.url), 'utf8'));
  }

  // A D1 batch commits the change and its returned list as one transaction.
  const db = {
    prepare(query) {
      const statement = sql.prepare(query);
      let params = [];
      return {
        bind(...values) {
          params = /\?\d/.test(query)
            ? [Object.fromEntries(values.map((v, i) => ['?' + (i + 1), v]))] : values;
          return this;
        },
        first() { return statement.get(...params) ?? null; },
        execute() {
          const results = statement.all(...params);
          return {results, meta: {changes: sql.prepare('SELECT changes() AS n').get().n}};
        },
      };
    },
    batch(statements) {
      sql.exec('BEGIN');
      try {
        const result = statements.map(stmt => stmt.execute());
        sql.exec('COMMIT');
        return result;
      } catch (error) {
        sql.exec('ROLLBACK');
        throw error;
      }
    },
  };
  const env = {LIST_BRIDGE_SECRET: secret, SUBSCRIPTIONS: db, SITE_URL: origin,
    SUBSCRIPTION_SECRET: 'unsubscribe-test-only-'.repeat(2), RESEND_API_KEY: 'mock', MAIL_FROM: 'test@example.test'};
  async function call(input = {action: 'list'}, expected = 200) {
    const response = await delivery.fetch(await signed(input), env);
    const result = await response.json();
    assert.equal(response.status, expected, result.error);
    assert.match(response.headers.get('cache-control'), /no-store/);
    assert.equal(response.headers.has('access-control-allow-origin'), false);
    if (expected >= 400) assert.deepEqual(Object.keys(result), ['error']);
    return result;
  }
  function add(address = email) {
    const filters = JSON.stringify({cadence: 'weekly', query: 'private query', regions: ['York']});
    sql.prepare('INSERT INTO subscriptions VALUES (?, ?, ?, ?)').run(crypto.randomUUID(), address, filters, Date.now());
  }
  const publicPost = (action, token) => handleSubscriptionRequest(
    new Request(origin + '/api/subscriptions/' + action, {method: 'POST', body: new URLSearchParams({token})}), env);
  return {env, sql, call, add, publicPost};
}

test('only fresh signed server requests can open the list', async (t) => {
  const {env} = fixture(t);
  const input = {action: 'list'};
  const beforeRead = t.mock.method(env.SUBSCRIPTIONS, 'prepare');
  for (const request of [
    new Request(endpoint),
    new Request(endpoint, {method: 'POST', body: '{}'}),
    await signed(input, {headers: {Origin: origin}}),
    await signed(input, {url: endpoint + '?email=example'}),
    await signed(input, {url: endpoint + '/other'}),
    await signed(input, {key: secret + 'wrong'}),
    await signed(input, {time: Date.now() - 90000}),
    await signed(input, {time: Date.now() + 90000}),
    await signed(input, {overrideBody: JSON.stringify({action: 'reserve', email})}),
    await signed(input, {headers: {'Content-Type': 'text/plain'}}),
    await signed({action: 'list', extra: 'x'.repeat(2048)}),
  ]) {
    const response = await delivery.fetch(request, env);
    assert.equal(response.status, 404);
    assert.equal(response.headers.has('access-control-allow-origin'), false);
    assert.match(response.headers.get('cache-control'), /no-store/);
    assert.deepEqual(Object.keys(await response.json()), ['error']);
  }
  const unconfigured = await delivery.fetch(await signed(input), {...env, LIST_BRIDGE_SECRET: ''});
  assert.equal(unconfigured.status, 404);
  assert.equal(beforeRead.mock.callCount(), 0);
});

test('owner changes priority and pauses delivery without editing consent or exposing filters', async (t) => {
  const {sql, call, add} = fixture(t);
  add();
  add('aaa@example.test');
  const original = sql.prepare('SELECT * FROM subscriptions ORDER BY email').all();
  const list = await call();
  assert.deepEqual(Object.keys(list).sort(), ['limit', 'recipients', 'remaining']);
  const standard = list.recipients[1];
  assert.deepEqual(Object.keys(standard).sort(), ['cadence','confirmedAt','email','status','version']);
  assert.equal(standard.email, email);
  assert.equal(standard.cadence, 'weekly');
  assert.equal(standard.status, 'standard');
  assert.ok(!JSON.stringify(list).includes(original[1].id));
  assert.ok(!JSON.stringify(list).includes('private query'));
  await call({action: 'reserve', email}, 409);
  const change = (action, row, status) => call({action, email, version: row.version}, status);
  const priority = (await change('prioritize', standard)).recipients[0];
  assert.equal(priority.email, email);
  assert.equal(priority.status, 'priority');
  await change('pause', standard, 409);
  const reset = await change('standard', priority);
  assert.equal(reset.recipients[1].status, 'standard');
  const again = (await change('prioritize', reset.recipients[1])).recipients[0];
  const paused = await change('pause', again);
  assert.equal(paused.recipients[1].status, 'paused');
  assert.equal(paused.remaining, list.remaining + 1);
  const resumed = await change('resume', paused.recipients[1]);
  assert.equal(resumed.recipients[1].status, 'standard');
  assert.equal(resumed.remaining, list.remaining);
  assert.deepEqual(sql.prepare('SELECT * FROM subscriptions ORDER BY email').all(), original);
});

test('a private reservation cannot enroll an address, and only a confirmed public signup claims it', async (t) => {
  const {call, sql, add, publicPost, env} = fixture(t);
  const held = await call({action: 'reserve', email: '  ' + email.toUpperCase() + '  '});
  assert.equal(held.remaining, MAX_SUBSCRIBERS - 1);
  const [reserved] = held.recipients;
  assert.equal(reserved.status, 'reserved');
  assert.equal(reserved.email, email);
  assert.equal(reserved.cadence, null);
  assert.equal(reserved.confirmedAt, null);
  assert.equal(sql.prepare('SELECT count(*) AS n FROM subscriptions').get().n, 0);
  assert.equal(sql.prepare('SELECT count(*) AS n FROM pending_subscriptions').get().n, 0);
  await call({action: 'reserve', email}, 409);
  const id = crypto.randomUUID();
  const token = 'b'.repeat(64);
  const hash = Buffer.from(await crypto.subtle.digest('SHA-256', bytes.encode(token))).toString('hex');
  const pending = sql.prepare('INSERT INTO pending_subscriptions VALUES (?, ?, ?, ?, ?, ?)');
  pending.run(email, id, hash, '{"cadence":"monthly"}', Date.now(), Date.now() + 90000);
  pending.run('pending@example.test', crypto.randomUUID(), 'not-an-actual-token', '{}', Date.now(), Date.now() + 90000);
  assert.deepEqual(await call(), held);
  for (let i = 1; i < MAX_SUBSCRIBERS; i++) add('confirmed' + i + '@example.test');
  const publicStatus = await handleSubscriptionRequest(new Request(origin + '/api/subscriptions'), env);
  assert.deepEqual(await publicStatus.json(), {enabled:true, capacity:{limit: MAX_SUBSCRIBERS, remaining:0, full:true}});
  assert.equal((await publicPost('confirm', token)).status, 200);
  const claimed = await call();
  assert.equal(claimed.remaining, 0);
  assert.equal(claimed.recipients.length, MAX_SUBSCRIBERS);
  const first = claimed.recipients[0];
  assert.equal(first.status, 'priority');
  assert.equal(first.email, email);
  assert.equal(first.cadence, 'monthly');
  await call({action:'release', email, version:reserved.version}, 409);
  const unsubscribe = id + '.' + await sign(env.SUBSCRIPTION_SECRET, 'unsubscribe/' + id);
  assert.equal((await publicPost('unsubscribe', unsubscribe)).status, 200);
  await call({action:'pause', email, version:first.version}, 409);
  assert.equal((await call()).remaining, 1);
  assert.equal(sql.prepare('SELECT count(*) AS n FROM delivery_policy').get().n, 0);
});

test('two reservations cannot claim the last spot and resuming requires room', async (t) => {
  const {call, add, env} = fixture(t);
  add();
  for (let i = 1; i < MAX_SUBSCRIBERS; i++) add('existing' + i + '@example.test');
  const standard = (await call()).recipients.find(row => row.email === email);
  const paused = (await call({action:'pause', email, version:standard.version})).recipients.at(-1);
  const results = await Promise.all(['one@example.test', 'two@example.test'].map(async address => {
    return delivery.fetch(await signed({action:'reserve', email:address}), env);
  }));
  assert.deepEqual(results.map(response => response.status).sort(), [200,409]);
  const full = await call();
  assert.equal(full.remaining, 0);
  await call({action:'resume', email, version:paused.version}, 409);
  const held = full.recipients.find(row => row.status === 'reserved');
  const release = {action:'release', email:held.email, version:held.version};
  assert.equal((await call(release)).remaining, 1);
  await call(release, 409);
  const resumed = await call({action:'resume', email, version:paused.version});
  assert.equal(resumed.remaining, 0);
  assert.equal(resumed.recipients.length, MAX_SUBSCRIBERS);
});

test('invalid actions, malformed addresses and missing versions leave the list untouched', async (t) => {
  const {call} = fixture(t);
  for (const input of [null, [], {}, {action:'send', email}, {action:'pause', email},
    {action:'reserve', email:'a@b'}, {action:'reserve', email:'a..b@example.test'},
    {action:'prioritize', email, version:'reserved:0:1'}, {action:'reserve', email, version:'x'}]) {
    await call(input, 400);
  }
  assert.deepEqual(await call(), {limit:MAX_SUBSCRIBERS, remaining:MAX_SUBSCRIBERS, recipients:[]});
});
