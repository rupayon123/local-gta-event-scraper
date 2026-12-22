const BRAND = 'Local GTA Event Scraper';
const ROOT = '/api/subscriptions';
const HOUR = 3600000;
const DAY = 24 * HOUR;
const MAX_SUBSCRIBERS = 65;
const MAX_CONFIRMATIONS = 25;
const MAX_EVENT_LINES = 8;
const REGIONS = new Set(['Toronto', 'Durham', 'York', 'Peel', 'Halton']);
const PRICES = new Set(['all', 'free', 'paid', 'unknown']);
const DATE_RANGES = new Set(['all', 'today', 'weekend', 'week', 'month']);
const TOKEN = /^[a-f0-9]{64}$/;
const UUID = /^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/;
const DAYS = /^\d{4}-\d{2}-\d{2}$/;
const EMAIL = /^[a-z0-9.!#$%&'*+\/=?^_`{|}~-]+@[a-z0-9-]+(?:\.[a-z0-9-]+)+$/i;
const TORONTO_FORMAT = {timeZone: 'America/Toronto'};
const torontoDay = new Intl.DateTimeFormat('en-CA', TORONTO_FORMAT);
const displayDate = new Intl.DateTimeFormat('en-CA', {...TORONTO_FORMAT, dateStyle: 'medium'});
const displayDateTime = new Intl.DateTimeFormat('en-CA', {
  ...TORONTO_FORMAT, dateStyle: 'medium', timeStyle: 'short',
});
const encoder = new TextEncoder();

function json(value, status = 200) {
  return Response.json(value, {status, headers: {'Cache-Control': 'no-store'}});
}

function getSiteOrigin(env) {
  try {
    const url = new URL(env.SITE_URL);
    if (url.protocol === 'https:' && !url.username && !url.password) return url.origin;
  } catch {
    // Static previews and deployments without a canonical URL cannot send email.
  }
  return '';
}

function enabled(env) {
  return Boolean(env.SUBSCRIPTIONS && env.RESEND_API_KEY && env.MAIL_FROM
    && env.SUBSCRIPTION_SECRET?.length >= 32 && getSiteOrigin(env));
}

function normalizedList(value, validator, max) {
  if (value === undefined) return [];
  if (!Array.isArray(value) || value.length > max || !value.every(validator)) {
    throw new TypeError('Invalid filter selections.');
  }
  return [...new Set(value.map((item) => item.trim()).filter(Boolean))].sort();
}

export function normalizeFilters(filters) {
  if (!filters || typeof filters !== 'object' || Array.isArray(filters)) {
    throw new TypeError('Choose valid filters and try again.');
  }
  const {query = '', price = 'all', dateRange = 'all', accessibility = false, seasonal = false} = filters;
  if (typeof query !== 'string' || query.length > 150 || !PRICES.has(price) || !DATE_RANGES.has(dateRange)
      || typeof accessibility !== 'boolean' || typeof seasonal !== 'boolean') {
    throw new TypeError('Choose valid filters and try again.');
  }
  return {
    query: query.replace(/[\u0000-\u001f\u007f]+/g, ' ').trim(),
    regions: normalizedList(filters.regions, (value) => REGIONS.has(value), REGIONS.size),
    categories: normalizedList(filters.categories, (value) => typeof value === 'string'
      && value.length <= 50 && !/[\u0000-\u001f\u007f]/.test(value), 20),
    price, dateRange, accessibility, seasonal,
  };
}

function filtersText(filters) {
  const dates = {today: 'Today', weekend: 'This weekend', week: 'Next 7 days', month: 'Next 30 days'};
  const categories = filters.categories.map((category) => category.replaceAll('-', ' '));
  return [
    filters.regions.join(', ') || 'All GTA regions',
    categories.join(', ') || 'All event types',
    filters.query && `Search: ${filters.query}`,
    filters.price !== 'all' && `Admission: ${filters.price}`,
    filters.dateRange !== 'all' && dates[filters.dateRange],
    filters.accessibility && 'Organizer mentions accessibility',
    filters.seasonal && 'Seasonal events only',
  ].filter(Boolean).join(' · ');
}

function escapeHtml(value) {
  return value.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;').replaceAll("'", '&#39;');
}

function page(title, message, {path, token, action, status = 200} = {}) {
  const form = action ? `<form method="post" action="${path}">
    <input type="hidden" name="token" value="${escapeHtml(token)}">
    <button type="submit">${action}</button></form>` : '';
  return new Response(`<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1"><title>${title} | ${BRAND}</title>
    <style>
      body{font:1.05rem/1.6 system-ui;background:#fff;color:#151515;margin:0}
      main{width:min(32rem,calc(100% - 3rem));margin:12vh auto}
      h1{line-height:1.2;font-size:clamp(1.75rem,6vw,2.5rem)}
      button{font:inherit;background:#151515;color:#fff;padding:.65rem 1rem;border:0;border-radius:.35rem;cursor:pointer}
      a{color:#151515}button:focus-visible,a:focus-visible{outline:3px solid #151515;outline-offset:4px}
    </style></head><body><main><p>${BRAND}</p><h1>${title}</h1><p>${message}</p>
    ${form}<p><a href="/">Browse GTA events</a></p></main></body></html>`, {
    status,
    headers: {
      'Content-Type': 'text/html; charset=utf-8',
      'Cache-Control': 'no-store',
      'Referrer-Policy': 'no-referrer',
      'X-Robots-Tag': 'noindex, nofollow',
      'Content-Security-Policy': "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'",
    },
  });
}

function hex(bytes) {
  return new Uint8Array(bytes).toHex?.() ?? Array.from(new Uint8Array(bytes),
    (value) => value.toString(16).padStart(2, '0')).join('');
}

async function digest(value) {
  return hex(await crypto.subtle.digest('SHA-256', encoder.encode(value)));
}

function signingKey(env) {
  return crypto.subtle.importKey('raw', encoder.encode(env.SUBSCRIPTION_SECRET),
    {name: 'HMAC', hash: 'SHA-256'}, false, ['sign', 'verify']);
}

async function sign(key, value) {
  return hex(await crypto.subtle.sign('HMAC', key, encoder.encode(value)));
}

async function unsubscribeId(env, token) {
  const [id, signature, ...rest] = token.split('.');
  if (rest.length || !UUID.test(id) || !TOKEN.test(signature)) return '';
  const bytes = Uint8Array.from(signature.match(/.{2}/g), (part) => Number.parseInt(part, 16));
  const verified = await crypto.subtle.verify('HMAC', await signingKey(env),
    bytes, encoder.encode(`unsubscribe/${id}`));
  return verified ? id : '';
}

function urlFor(origin, route, token) {
  const url = new URL(`${ROOT}/${route}`, origin);
  url.searchParams.set('token', token);
  return url.href;
}

async function readBody(request, limit = 4096) {
  if (!request.body || Number(request.headers.get('Content-Length')) > limit) {
    throw new TypeError('Invalid request body.');
  }
  const reader = request.body.getReader();
  const decoder = new TextDecoder('utf-8', {fatal: true});
  let size = 0;
  let body = '';
  for (;;) {
    const {done, value} = await reader.read();
    if (done) return body + decoder.decode();
    size += value.byteLength;
    if (size > limit) {
      await reader.cancel();
      throw new TypeError('Request is too large.');
    }
    body += decoder.decode(value, {stream: true});
  }
}

async function consumeQuota(db, bucket, limit, expiresAt) {
  return db.prepare(`
    INSERT INTO subscription_rate_limits (bucket, attempts, expires_at)
    VALUES (?1, 1, ?2)
    ON CONFLICT (bucket) DO UPDATE SET attempts = attempts + 1 WHERE attempts < ?3
    RETURNING attempts
  `).bind(bucket, expiresAt, limit).first();
}

async function sendResend(env, route, payload, key) {
  const response = await fetch(`https://api.resend.com/emails${route}`, {
    method: 'POST',
    headers: {
      Authorization: `Bearer ${env.RESEND_API_KEY}`,
      'Content-Type': 'application/json',
      'Idempotency-Key': key,
    },
    body: JSON.stringify(payload),
    signal: AbortSignal.timeout(8000),
    redirect: 'error',
  });
  await response.body?.cancel();
  return response.status;
}

function senderFooter(env) {
  return `${BRAND}\n${getSiteOrigin(env)}${env.MAIL_CONTACT ? `\n${env.MAIL_CONTACT}` : ''}`;
}

async function requestSubscription(request, env) {
  if (!enabled(env)) return json({error: 'Email alerts are currently unavailable.'}, 503);
  const origin = getSiteOrigin(env);
  if (request.headers.get('Origin') !== origin || new URL(request.url).origin !== origin) {
    return json({error: 'Open the event site to subscribe.'}, 403);
  }
  if (request.headers.get('Content-Type')?.split(';')[0] !== 'application/json') {
    return json({error: 'Send a JSON subscription request.'}, 415);
  }

  let email;
  let filters;
  try {
    const body = JSON.parse(await readBody(request));
    email = typeof body.email === 'string' ? body.email.trim().toLowerCase() : '';
    if (email.length > 254 || !EMAIL.test(email) || email.split('@')[0].length > 64
      || email.startsWith('.') || email.includes('..') || email.includes('.@')) {
      return json({error: 'Enter a valid email address.'}, 400);
    }
    filters = normalizeFilters(body.filters);
  } catch {
    return json({error: 'Enter a valid email address and check your filters.'}, 400);
  }
  const accepted = () => json({
    ok: true,
    message: 'If this address can receive an update, a confirmation email will arrive shortly.',
  }, 202);
  const db = env.SUBSCRIPTIONS;
  const now = Date.now();
  const hour = Math.floor(now / HOUR);
  const utcDay = Math.floor(now / DAY);
  // The keyed, hourly bucket avoids storing IP addresses and expires after each window.
  const ip = request.headers.get('CF-Connecting-IP') || 'missing';
  const ipBucket = await sign(await signingKey(env), `rate/${hour}/${ip}`);
  if (!await consumeQuota(db, ipBucket, 4, (hour + 1) * HOUR)) return accepted();
  const addressBucket = await sign(await signingKey(env), `address/${hour}/${email}`);
  if (!await consumeQuota(db, addressBucket, 1, (hour + 1) * HOUR)) return accepted();
  if (!await consumeQuota(db, `confirm/${utcDay}`, MAX_CONFIRMATIONS, (utcDay + 1) * DAY)) {
    return json({error: 'Today’s confirmation email limit has been reached. Try again tomorrow.'}, 429);
  }

  const id = crypto.randomUUID();
  const token = hex(crypto.getRandomValues(new Uint8Array(32)));
  const tokenHash = await digest(token);
  const pending = await db.prepare(`
    INSERT INTO pending_subscriptions (email, id, token_hash, filters_json, created_at, expires_at)
    VALUES (?1, ?2, ?3, ?4, ?5, ?6)
    ON CONFLICT (email) DO UPDATE SET id = excluded.id, token_hash = excluded.token_hash,
      filters_json = excluded.filters_json, created_at = excluded.created_at, expires_at = excluded.expires_at
    WHERE pending_subscriptions.created_at <= ?7
    RETURNING id
  `).bind(email, id, tokenHash, JSON.stringify(filters), now, now + DAY, now - HOUR).first();
  if (!pending) return accepted();

  const confirmUrl = urlFor(origin, 'confirm', token);
  const status = await sendResend(env, '', {
    from: env.MAIL_FROM,
    to: [email],
    subject: `Confirm your GTA event alerts | ${BRAND}`,
    text: `Confirm to receive an email on days when newly listed GTA events match your filters.\n\n`
      + `${filtersText(filters)}\n\nConfirm your filters:\n${confirmUrl}\n\n`
      + `This link expires in 24 hours. If you didn’t request these alerts, you can ignore this message.\n\n`
      + senderFooter(env),
  }, `confirm/${id}`);
  if (status < 200 || status >= 300) {
    // Drop unissued tokens when the provider definitively declines the request.
    if (status >= 400 && status < 500 && status !== 409) {
      await db.prepare('DELETE FROM pending_subscriptions WHERE id = ?').bind(id).run();
    }
    return json({error: 'Could not send the confirmation email. Try again later.'}, 503);
  }
  return accepted();
}

function invalidLink() {
  return page('This link is unavailable', 'Enter your email on the event site to request a new link.', {status: 400});
}

async function confirmSubscription(request, env, token) {
  if (!TOKEN.test(token)) return invalidLink();
  if (request.method === 'GET') {
    return page('Confirm your event alerts', 'Confirm to activate email updates for the filters you selected.', {
      action: 'Confirm email alerts', path: `${ROOT}/confirm`, token,
    });
  }
  const db = env.SUBSCRIPTIONS;
  const tokenHash = await digest(token);
  const now = Date.now();
  const [activated, removed] = await db.batch([
    db.prepare(`
      INSERT INTO subscriptions (id, email, filters_json, confirmed_at)
      SELECT id, email, filters_json, ?2 FROM pending_subscriptions
      WHERE token_hash = ?1 AND expires_at > ?2 AND (
        (SELECT count(*) FROM subscriptions) < ?3 OR email IN (SELECT email FROM subscriptions)
      )
      ON CONFLICT (email) DO UPDATE SET filters_json = excluded.filters_json,
        confirmed_at = excluded.confirmed_at
      RETURNING id
    `).bind(tokenHash, now, MAX_SUBSCRIBERS),
    db.prepare(`
      DELETE FROM pending_subscriptions WHERE token_hash = ?1
        AND EXISTS (SELECT 1 FROM subscriptions WHERE email = pending_subscriptions.email AND confirmed_at = ?2)
    `).bind(tokenHash, now),
  ]);
  if (activated.results?.length && removed.meta.changes) {
    return page('Your alerts are active', 'You’ll receive an email on days when newly listed events match your filters.');
  }
  const pending = await db.prepare('SELECT 1 FROM pending_subscriptions WHERE token_hash = ? AND expires_at > ?')
    .bind(tokenHash, now).first();
  if (pending) {
    return page('Email alerts are at capacity', 'You can still browse upcoming events and try confirming again later.', {
      status: 429,
    });
  }
  return invalidLink();
}

async function unsubscribe(request, env, token, oneClick) {
  const id = await unsubscribeId(env, token);
  if (!id) return invalidLink();
  if (request.method === 'GET') {
    return page('Unsubscribe from event alerts', 'Turn off email updates from Local GTA Event Scraper.', {
      action: 'Unsubscribe', path: `${ROOT}/unsubscribe`, token,
    });
  }
  await env.SUBSCRIPTIONS.batch([
    env.SUBSCRIPTIONS.prepare('DELETE FROM pending_subscriptions WHERE email = (SELECT email FROM subscriptions WHERE id = ?)')
      .bind(id),
    env.SUBSCRIPTIONS.prepare('DELETE FROM subscriptions WHERE id = ?').bind(id),
  ]);
  if (oneClick) return new Response(null, {status: 204, headers: {'Cache-Control': 'no-store'}});
  return page('You’re unsubscribed', 'Your event alerts have stopped. You can subscribe again on the event site.');
}

export async function handleSubscriptionRequest(request, env) {
  const url = new URL(request.url);
  if (url.pathname !== ROOT && !url.pathname.startsWith(`${ROOT}/`)) return null;
  if (url.pathname === ROOT && request.method === 'GET') {
    return json({enabled: enabled(env) && url.origin === getSiteOrigin(env)});
  }
  if (url.pathname === `${ROOT}/privacy` && request.method === 'GET') {
    return page('Email alert privacy', 'We use your email address and event filters to deliver the alerts you confirm. Resend delivers the messages. Unsubscribe in any update to remove your subscription.');
  }
  try {
    if (url.pathname === ROOT && request.method === 'POST') return await requestSubscription(request, env);
    const isConfirm = url.pathname === `${ROOT}/confirm`;
    const isUnsubscribe = url.pathname === `${ROOT}/unsubscribe`;
    if (!isConfirm && !isUnsubscribe) return json({error: 'Page not found.'}, 404);
    if (request.method !== 'GET' && request.method !== 'POST') return json({error: 'Method not allowed.'}, 405);
    if (!env.SUBSCRIPTIONS || (isUnsubscribe && !(env.SUBSCRIPTION_SECRET?.length >= 32))) {
      return page('Email alerts are unavailable', 'Try again later.', {status: 503});
    }

    let token = url.searchParams.get('token') || '';
    let oneClick = false;
    if (request.method === 'POST') {
      const contentType = request.headers.get('Content-Type')?.split(';')[0];
      if (contentType !== 'application/x-www-form-urlencoded' || url.origin !== getSiteOrigin(env)) {
        return invalidLink();
      }
      const form = new URLSearchParams(await readBody(request, 512));
      oneClick = isUnsubscribe && form.get('List-Unsubscribe') === 'One-Click';
      if (!oneClick) {
        const origin = request.headers.get('Origin');
        if (origin && origin !== 'null' && origin !== url.origin) return invalidLink();
        token = form.get('token') || '';
      }
    }
    if (isConfirm) return await confirmSubscription(request, env, token);
    return await unsubscribe(request, env, token, oneClick);
  } catch {
    return json({error: 'Email alerts are currently unavailable. Try again later.'}, 503);
  }
}

function dayFor(value) {
  if (DAYS.test(value)) return value;
  const time = Date.parse(value);
  return Number.isFinite(time) ? torontoDay.format(time) : '';
}

function addDays(day, days) {
  return new Date(Date.parse(day) + days * DAY).toISOString().slice(0, 10);
}

function dateWindow(range, today) {
  if (range === 'weekend') {
    const weekday = new Date(today).getUTCDay();
    if (weekday === 0) return [today, today];
    const saturday = addDays(today, 6 - weekday);
    return [saturday, addDays(saturday, 1)];
  }
  const duration = {today: 0, week: 6, month: 29}[range];
  return [today, duration === undefined ? '9999-12-31' : addDays(today, duration)];
}

function safeEventUrl(value) {
  try {
    const url = new URL(value);
    return (url.protocol === 'https:' || url.protocol === 'http:') && !url.username && !url.password
      ? url.href : '';
  } catch {
    return '';
  }
}

function normalizeSearch(text) {
  return text.normalize('NFKD').replace(/\p{Diacritic}/gu, '').toLowerCase();
}

function prepareCandidates(events, now, today) {
  const candidates = [];
  for (const event of events) {
    const found = Date.parse(event.discoveredAt);
    if (!event.id || !event.title || !Number.isFinite(found) || found > now || found < now - 4 * DAY) continue;
    const firstDay = event.localStartDay || dayFor(event.start);
    if (!firstDay) continue;
    let lastDay = event.localEndDay || dayFor(event.end) || firstDay;
    if (!event.localEndDay && DAYS.test(event.end)) lastDay = addDays(lastDay, -1);
    if (lastDay < firstDay) lastDay = firstDay;
    if (lastDay < today || (!event.allDay && Date.parse(event.end) < now)) continue;
    const url = safeEventUrl(event.url);
    if (!url) continue;
    candidates.push({
      event, found, firstDay, lastDay, url,
      search: normalizeSearch([event.title, event.description, event.venue, event.municipality, event.region,
        event.category, event.sourceName || event.source].filter(Boolean).join(' ')),
      accessible: event.accessibility === true || (Array.isArray(event.accessibility) && event.accessibility.length > 0),
      seasonal: event.seasonal === true || event.category === 'seasonal',
    });
  }
  return candidates;
}

export function matchingNewEvents(candidates, subscription, seen, today) {
  const filters = JSON.parse(subscription.filters_json);
  const [from, through] = dateWindow(filters.dateRange, today);
  const terms = normalizeSearch(filters.query).split(/\s+/).filter(Boolean);
  return candidates.filter((candidate) => {
    const {event} = candidate;
    return candidate.found > subscription.confirmed_at && !seen?.has(event.id)
      && candidate.firstDay <= through && candidate.lastDay >= from
      && (!filters.regions.length || filters.regions.includes(event.region))
      && (!filters.categories.length || filters.categories.includes(event.category))
      && (filters.price === 'all' || filters.price === (event.price || 'unknown'))
      && terms.every((term) => candidate.search.includes(term))
      && (!filters.accessibility || candidate.accessible)
      && (!filters.seasonal || candidate.seasonal);
  });
}

function eventLine(candidate) {
  const {event, url, firstDay} = candidate;
  const date = event.allDay
    ? displayDate.format(Date.parse(`${firstDay}T12:00:00Z`))
    : displayDateTime.format(Date.parse(event.start));
  const place = [event.venue, event.municipality || event.region].filter(Boolean).join(', ');
  const price = event.price === 'free' ? 'Free' : '';
  return `${event.title}\n${[date, place, price].filter(Boolean).join(' · ')}\n${url}`;
}

function searchUrl(origin, filters) {
  const url = new URL('/', origin);
  if (filters.query) url.searchParams.set('q', filters.query);
  for (const region of filters.regions) url.searchParams.append('region', region);
  for (const category of filters.categories) url.searchParams.append('category', category);
  if (filters.price !== 'all') url.searchParams.set('price', filters.price);
  if (filters.dateRange !== 'all') url.searchParams.set('date', filters.dateRange);
  if (filters.accessibility) url.searchParams.set('accessibility', '1');
  if (filters.seasonal) url.searchParams.set('seasonal', '1');
  return url.href;
}

async function digestPayload(env, staged, subscribers) {
  const origin = getSiteOrigin(env);
  const key = await signingKey(env);
  const byId = new Map(subscribers.map((subscriber) => [subscriber.id, subscriber]));
  const messages = await Promise.all(staged.map(async (entry) => {
    const subscriber = byId.get(entry.id);
    if (!subscriber || subscriber.confirmed_at !== entry.confirmedAt) return null;
    const unsubscribeUrl = urlFor(origin, 'unsubscribe',
      `${subscriber.id}.${await sign(key, `unsubscribe/${subscriber.id}`)}`);
    const count = entry.events.length;
    const more = count - entry.lines.length;
    const countLine = `${count} new ${count === 1 ? 'event matches' : 'events match'} your filters.`;
    const filters = JSON.parse(subscriber.filters_json);
    const browse = more > 0 ? `Browse all matches, including ${more} more newly listed:` : 'Browse these filters:';
    return {
      from: env.MAIL_FROM,
      to: [subscriber.email],
      subject: `${count} new GTA ${count === 1 ? 'event' : 'events'} | ${BRAND}`,
      text: `${countLine}\n${filtersText(filters)}\n\n${entry.lines.join('\n\n')}\n\n`
        + `${browse}\n${searchUrl(origin, filters)}\n\n`
        + `Unsubscribe:\n${unsubscribeUrl}\n\n${senderFooter(env)}`,
      headers: {
        'List-Unsubscribe': `<${unsubscribeUrl}>`,
        'List-Unsubscribe-Post': 'List-Unsubscribe=One-Click',
      },
    };
  }));
  return messages.filter(Boolean);
}

export async function sendDailyDigests(env, snapshot) {
  if (!enabled(env)) return {status: 'disabled', sent: 0};
  const db = env.SUBSCRIPTIONS;
  const now = Date.now();
  if (!Array.isArray(snapshot?.events) || !Number.isFinite(Date.parse(snapshot.updatedAt))
      || Date.parse(snapshot.updatedAt) < now - 36 * HOUR) {
    return {status: 'stale', sent: 0};
  }
  const day = new Date(now).toISOString().slice(0, 10);
  const today = torontoDay.format(now);
  const [previous, active] = await db.batch([
    db.prepare('SELECT * FROM digest_batches WHERE day = ?').bind(day),
    db.prepare('SELECT id, email, filters_json, confirmed_at FROM subscriptions ORDER BY id'),
    db.prepare('DELETE FROM pending_subscriptions WHERE expires_at <= ?').bind(now),
    db.prepare('DELETE FROM subscription_rate_limits WHERE expires_at <= ?').bind(now),
    db.prepare('DELETE FROM digest_event_receipts WHERE queued_at < ?').bind(now - 7 * DAY),
    db.prepare('DELETE FROM digest_batches WHERE created_at < ?').bind(now - 2 * DAY),
  ]);
  let batch = previous.results[0];
  if (batch?.completed_at) return {status: 'already_sent', sent: 0};
  if (!active.results.length) return {status: 'empty', sent: 0};
  if (!batch) {
    const candidates = prepareCandidates(snapshot.events, now, today);
    if (!candidates.length) return {status: 'empty', sent: 0};
    const receipts = await db.prepare('SELECT subscription_id, event_ids_json FROM digest_event_receipts').all();
    const seenById = new Map();
    for (const receipt of receipts.results) {
      if (!seenById.has(receipt.subscription_id)) seenById.set(receipt.subscription_id, new Set());
      const seen = seenById.get(receipt.subscription_id);
      for (const eventId of JSON.parse(receipt.event_ids_json)) seen.add(eventId);
    }

    const staged = [];
    for (const subscriber of active.results) {
      const matches = matchingNewEvents(candidates, subscriber, seenById.get(subscriber.id), today);
      if (matches.length) staged.push({
        id: subscriber.id,
        confirmedAt: subscriber.confirmed_at,
        events: matches.map(({event}) => event.id),
        lines: matches.slice(0, MAX_EVENT_LINES).map(eventLine),
      });
    }
    if (!staged.length) return {status: 'empty', sent: 0};

    // Stage an immutable daily batch and reserve its event IDs in the same transaction.
    // A repeated call uses the same provider idempotency key and the stored message content.
    const [, , saved] = await db.batch([
      db.prepare(`
        INSERT INTO digest_batches (day, payload_json, created_at)
        VALUES (?, ?, ?) ON CONFLICT (day) DO NOTHING
      `).bind(day, JSON.stringify(staged), now),
      db.prepare(`
        INSERT OR IGNORE INTO digest_event_receipts (subscription_id, day, event_ids_json, queued_at)
        SELECT subscriptions.id, batch.day, json_extract(entry.value, '$.events'), batch.created_at
        FROM digest_batches AS batch,
          json_each(batch.payload_json) AS entry,
          subscriptions
        WHERE batch.day = ? AND subscriptions.id = json_extract(entry.value, '$.id')
      `).bind(day),
      db.prepare('SELECT * FROM digest_batches WHERE day = ?').bind(day),
    ]);
    batch = saved.results[0];
    if (batch.completed_at) return {status: 'already_sent', sent: 0};
  }

  // Refresh membership immediately before sending. An opted-out subscriber is never added to a retry.
  const current = await db.prepare('SELECT id, email, filters_json, confirmed_at FROM subscriptions').all();
  const messages = await digestPayload(env, JSON.parse(batch.payload_json), current.results);
  if (messages.length) {
    const status = await sendResend(env, '/batch', messages, `digest/${day}`);
    if (status < 200 || status >= 300) throw new Error(`Digest delivery failed with HTTP ${status}`);
  }
  await db.prepare('UPDATE digest_batches SET completed_at = ?, payload_json = ? WHERE day = ?')
    .bind(now, '[]', day).run();
  return {status: messages.length ? 'sent' : 'empty', sent: messages.length};
}
