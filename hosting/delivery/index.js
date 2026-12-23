// Dedicated server-to-server endpoint. No public assets, sender credentials or
// message-sending capability. Mission Control checks the signed-in owner first.
import { MAX_SUBSCRIBERS, USED_SLOTS_SQL } from '../../worker/subscriptions.js';

const encoder = new TextEncoder();
const reply = (body, status = 200) => Response.json(body, {status, headers: {
  'Cache-Control': 'private, no-store',
  'Cross-Origin-Resource-Policy': 'same-origin',
  'X-Content-Type-Options': 'nosniff',
}});
const bad = () => reply({error: 'Check the email address and action.'}, 400);

async function authorized(request, secret, body) {
  const time = request.headers.get('X-List-Time');
  const sig = request.headers.get('X-List-Signature');
  if (!secret || secret.length < 40 || !/^\d{13}$/.test(time) ||
      Math.abs(Date.now() - Number(time)) > 60000 || !/^[0-9a-f]{64}$/.test(sig)) return false;
  const key = await crypto.subtle.importKey('raw', encoder.encode(secret),
    {name: 'HMAC', hash: 'SHA-256'}, false, ['verify']);
  const bytes = Uint8Array.from(sig.match(/../g), pair => parseInt(pair, 16));
  return crypto.subtle.verify('HMAC', key, bytes, encoder.encode('list-v1\n' + time + '\n' + body));
}

// No pending signups, confirmation tokens, unsubscribe IDs or search history.
const records = `
  SELECT s.email, COALESCE(p.mode, 'standard') AS status, s.confirmed_at AS confirmedAt,
    COALESCE(json_extract(s.filters_json, '$.cadence'), 'daily') AS cadence,
    COALESCE(p.mode,'standard') || ':' || s.confirmed_at || ':' || COALESCE(p.updated_at,0) AS version
  FROM subscriptions s LEFT JOIN delivery_policy p ON s.email = p.email
  UNION ALL
  SELECT p.email, 'reserved', NULL, NULL, 'reserved:0:' || p.updated_at
  FROM delivery_policy p WHERE mode = 'priority' AND NOT EXISTS
    (SELECT 1 FROM subscriptions s WHERE s.email = p.email)`;
const listing = `SELECT * FROM (${records}) ORDER BY CASE status
  WHEN 'priority' THEN 0 WHEN 'reserved' THEN 1 WHEN 'standard' THEN 2 ELSE 3 END, email`;
const room = `(${USED_SLOTS_SQL}) < ${MAX_SUBSCRIBERS}`;
const eligible = {
  prioritize: ['standard'], pause: ['priority','standard'],
  standard: ['priority'], resume: ['paused'], release: ['reserved'],
};

function change(db, input) {
  const {action, version} = input;
  const email = typeof input.email === 'string' ? input.email.trim().toLowerCase() : '';
  if (email.length > 254 || !/^[a-z0-9.!#$%&'*+\/=?^_`{|}~-]{1,64}@[a-z0-9-]+(?:\.[a-z0-9-]+)+$/.test(email)
      || email.startsWith('.') || email.includes('..') || email.includes('.@')) return;
  if (action === 'reserve' && version === undefined) {
    // Atomic with the public confirmation operation, even for the final spot.
    return db.prepare(`INSERT INTO delivery_policy (email, mode, updated_at)
      SELECT ?1, 'priority', ?2 WHERE ${room}
        AND NOT EXISTS (SELECT 1 FROM subscriptions WHERE email = ?1)
      ON CONFLICT(email) DO NOTHING`).bind(email, Date.now());
  }
  if (typeof action !== 'string' || !Object.hasOwn(eligible, action) ||
      typeof version !== 'string' || version.length > 64 ||
      !eligible[action].includes(version.split(':')[0])) return;
  // Recheck the row in the mutation. Never change a newer subscription or a
  // reservation that was already claimed while a confirmation dialog was open.
  const current = `EXISTS (SELECT 1 FROM (${records}) WHERE email = ?1 AND version = ?2)`;
  if (action === 'pause' || action === 'prioritize') {
    return db.prepare(`INSERT INTO delivery_policy (email, mode, updated_at)
      SELECT ?1, ?3, ?4 WHERE ${current}
      ON CONFLICT(email) DO UPDATE SET mode = excluded.mode, updated_at = excluded.updated_at`)
      .bind(email, version, action === 'pause' ? 'paused' : 'priority', Date.now());
  }
  return db.prepare(`DELETE FROM delivery_policy WHERE email = ?1 AND ${current}
    ${action === 'resume' ? 'AND ' + room : ''}`).bind(email, version);
}

export default {
  async fetch(request, env) {
    const hidden = () => reply({error: 'Not found.'}, 404);
    const url = new URL(request.url);
    if (url.pathname !== '/v1/event-list' || url.search || request.method !== 'POST' ||
        request.headers.has('Origin') || request.headers.get('Content-Type') !== 'application/json' ||
        !request.headers.has('X-List-Signature') || !env.LIST_BRIDGE_SECRET ||
        Number(request.headers.get('Content-Length') || Infinity) > 2048) return hidden();
    try {
      const body = await request.text();
      if (body.length > 2048 || !await authorized(request, env.LIST_BRIDGE_SECRET, body)) return hidden();
      let input;
      try { input = JSON.parse(body); } catch { return bad(); }
      if (!input || typeof input !== 'object' || Array.isArray(input)) return bad();
      const db = env.SUBSCRIPTIONS;
      const update = input.action === 'list' ? null : change(db, input);
      if (update === undefined) return bad();
      const batch = [db.prepare(USED_SLOTS_SQL), db.prepare(listing)];
      if (update) batch.unshift(update);
      const result = await db.batch(batch);
      const remaining = Math.max(0, MAX_SUBSCRIBERS - result.at(-2).results[0].active);
      if (update && !result[0].meta.changes) {
        return reply({error: !remaining && ['reserve','resume'].includes(input.action)
          ? 'No spots left. Pause an address or release a reservation first.'
          : 'This address is already listed or has changed. Refresh the list and try again.'}, 409);
      }
      return reply({limit: MAX_SUBSCRIBERS, remaining, recipients: result.at(-1).results});
    } catch {
      return reply({error: 'The email list is temporarily unavailable.'}, 503);
    }
  },
};
