import {sendAgentMail, sendAgentMailDigest} from './agentmail.js';
import {matchesCampus, validCampus, matchesRegion, REGION_FILTERS, campusLabel} from '../site/campus.js';
import {FOCUS_LABELS, matchesFocus, eventFocusLabels, extraKeywords, matchesOpportunity, ACTIONS, EVENT_FORMATS} from '../site/event-focus.js';

const BRAND = 'Local GTA & Ontario Event Hunter';
const ROOT = '/api/subscriptions';
const HOUR = 3600000;
const DAY = 24 * HOUR;
const BREVO_RETRY_WINDOW = 29 * 60000;
export const MAX_SUBSCRIBERS = 65;
const MAX_CONFIRMATIONS = 25;
const MAX_TEST_EMAILS = 10;
const MAX_EVENT_LINES = 8;
// The delivery holds up to 65 entries in one D1 row (2,000,000-byte limit).
const MAX_DIGEST_ENTRY_BYTES = 24_000;
// Preserve the narrower scope of existing subscriptions until the owner
// confirms a change. New forms offer a single healthcare selection.
const ALERT_FOCUS = new Map([...FOCUS_LABELS, ['doctors', 'Doctors'], ['nurses', 'Nurses']]);
const REGION_OPTIONS = new Set(REGION_FILTERS);
const PRICES = new Set(['all', 'free', 'paid', 'unknown']);
const DATE_RANGES = new Map([
  ['all', {label: 'Any date'}],
  ['today', {label: 'Today', daysAhead: 0}],
  ['weekend', {label: 'This weekend'}],
  ['week', {label: 'Next 7 days', daysAhead: 6}],
  ['two-weeks', {label: 'Next 2 weeks', daysAhead: 13}],
  ['four-weeks', {label: 'Next 4 weeks', daysAhead: 27}],
  ['month', {label: 'Next 30 days', daysAhead: 29}],
]);
const CADENCES = new Map([
  ['daily', {label: 'Daily', lookbackDays: 4}],
  ['weekly', {label: 'Weekly (Mondays)', lookbackDays: 10}],
  ['monthly', {label: 'Monthly (1st of the month)', lookbackDays: 35}],
]);
// Keep receipts slightly longer than the longest discovery snapshot.
const DIGEST_RECEIPT_RETENTION = (CADENCES.get('monthly').lookbackDays + 2) * DAY;
const MODES = new Set(['calendar', 'opportunities']);
const OPPORTUNITY_TYPES = new Map([...EVENT_FORMATS, ...ACTIONS]);
const OPPORTUNITY_STATUSES = new Set(['organizer-invites', 'review', 'drive-through-visit']);
const OPPORTUNITY_STATUS_LABELS = {
  'organizer-invites': 'Organizer invites participation',
  review: 'Organizer review',
  'drive-through-visit': 'Drive-through visit',
};
const ADMISSION_LABELS = {free: 'Free', paid: 'Paid', unknown: 'Price unlisted'};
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

function httpsUrl(value) {
  try {
    const url = new URL(value);
    if (url.protocol === 'https:' && !url.username && !url.password) return url;
  } catch {
    // An invalid URL cannot authorize a cross-origin signup or be included in email.
  }
  return null;
}

function getSiteOrigin(env) {
  return httpsUrl(env.SITE_URL)?.origin || '';
}

function publicSiteUrl(env) {
  const url = httpsUrl(env.PUBLIC_SITE_URL);
  if (!url) {
    const origin = getSiteOrigin(env);
    return origin ? new URL('/', origin) : null;
  }
  if (!url.pathname.endsWith('/')) url.pathname += '/';
  url.search = '';
  url.hash = '';
  return url;
}

function mailProvider(env) {
  return env.MAIL_PROVIDER || 'resend';
}

function verifiedSenderAddress(env) {
  const sender = String(env.MAIL_FROM || '').trim();
  const address = sender.match(/^[^<>\r\n]+<([^<>]+)>$/)?.[1].trim() || sender;
  return EMAIL.test(address) ? address : '';
}

export function emailAlertsEnabled(env) {
  const provider = mailProvider(env);
  const outbound = provider === 'brevo' ? env.BREVO_API_KEY && verifiedSenderAddress(env)
    : provider === 'agentmail' ? env.AGENTMAIL_API_KEY && EMAIL.test(env.MAIL_FROM)
    : provider === 'resend' && env.RESEND_API_KEY && env.MAIL_FROM;
  return Boolean(env.SUBSCRIPTIONS && outbound && env.SUBSCRIPTION_SECRET?.length >= 32 && getSiteOrigin(env));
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
  const {query = '', price = 'all', dateRange = 'all', accessibility = false, seasonal = false, social = false,
    mode = 'opportunities', opportunityType = '', opportunityTypes = opportunityType ? [opportunityType] : [],
    minLeadDays = 0, cadence = 'daily', campus = ''} = filters;
  if (typeof query !== 'string' || query.length > 150 || !PRICES.has(price) || !DATE_RANGES.has(dateRange)
      || typeof accessibility !== 'boolean' || typeof seasonal !== 'boolean' || typeof social !== 'boolean' || !MODES.has(mode)
      || (opportunityType !== '' && !OPPORTUNITY_TYPES.has(opportunityType))
      || !CADENCES.has(cadence) || !validCampus(campus)
      || !Number.isInteger(minLeadDays) || minLeadDays < 0 || minLeadDays > 365) {
    throw new TypeError('Choose valid filters and try again.');
  }
  const types = normalizedList(opportunityTypes, (value) => OPPORTUNITY_TYPES.has(value), OPPORTUNITY_TYPES.size);
  return {
    query: query.replace(/[\u0000-\u001f\u007f]+/g, ' ').trim(),
    regions: normalizedList(filters.regions, (value) => REGION_OPTIONS.has(value), REGION_OPTIONS.size),
    focus: normalizedList(filters.focus, (value) => ALERT_FOCUS.has(value), ALERT_FOCUS.size),
    categories: normalizedList(filters.categories, (value) => typeof value === 'string'
      && value.length <= 50 && !/[\u0000-\u001f\u007f]/.test(value), 20),
    price, dateRange, accessibility, seasonal, social, mode, minLeadDays, cadence, campus,
    opportunityTypes: mode === 'opportunities' ? types : [],
  };
}

function savedOpportunityTypes(filters) {
  return filters.opportunityTypes ?? (filters.opportunityType ? [filters.opportunityType] : []);
}

function filtersText(filters) {
  const categories = filters.categories.map((category) => category.replaceAll('-', ' '));
  const opportunityLabels = savedOpportunityTypes(filters).map((type) => OPPORTUNITY_TYPES.get(type));
  const view = filters.mode === 'opportunities'
    ? opportunityLabels.join(', ') || 'All community opportunities' : 'Full event calendar';
  return [
    view,
    filters.regions.map(v => v === 'GTA' ? 'GTA only' : v === 'Waterloo' ? 'Waterloo Region' : v).join(', ') || 'All areas',
    campusLabel(filters.campus),
    filters.focus?.map((key) => ALERT_FOCUS.get(key)).join(', '),
    filters.mode === 'calendar' && (categories.join(', ') || 'All event types'),
    filters.query && `Search: ${filters.query}`,
    filters.price !== 'all' && `Admission: ${filters.price}`,
    filters.dateRange !== 'all' && DATE_RANGES.get(filters.dateRange)?.label,
    filters.minLeadDays > 0 && `At least ${filters.minLeadDays} ${filters.minLeadDays === 1 ? 'day' : 'days'} before the event`,
    filters.accessibility && 'Venue or program access details',
    filters.seasonal && 'Seasonal events only',
    filters.social && 'Social listings',
    (CADENCES.get(filters.cadence) || CADENCES.get('daily')).label,
  ].filter(Boolean).join(' · ');
}

function escapeHtml(value) {
  return value.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;').replaceAll("'", '&#39;');
}

function page(env, title, message, {path, token, action, status = 200} = {}) {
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
    ${form}<p><a href="${escapeHtml(explorerUrl(env)?.href || '/explore.html')}">Browse Ontario events</a></p></main></body></html>`, {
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
  if (mailProvider(env) === 'agentmail') {
    return (await sendAgentMail(env, payload, key.replaceAll('/', '-'))).status;
  }
  const response = await fetch(`https://api.resend.com/emails${route}`, {
    method: 'POST',
    headers: {
      Authorization: `Bearer ${env.RESEND_API_KEY}`,
      'Content-Type': 'application/json',
      'Idempotency-Key': key,
    },
    body: JSON.stringify(payload),
    signal: AbortSignal.timeout(8000),
    redirect: 'manual',
  });
  await response.body?.cancel();
  return response.status;
}

async function sendBrevo(env, messages, key, batch) {
  const sender = {name: BRAND, email: verifiedSenderAddress(env)};
  const versions = messages.map((message) => ({
    to: message.to.map((email) => ({email})), subject: message.subject, textContent: message.text,
  }));
  const payload = batch
    ? {subject: versions[0].subject, textContent: versions[0].textContent, messageVersions: versions}
    : versions[0];
  const response = await fetch('https://api.brevo.com/v3/smtp/email', {
    method: 'POST',
    headers: {'api-key': env.BREVO_API_KEY, 'Content-Type': 'application/json', Accept: 'application/json'},
    body: JSON.stringify({...payload, sender, headers: {idempotencyKey: key}}),
    signal: AbortSignal.timeout(8000),
    redirect: 'manual',
  });
  if (response.status === 400 || response.status === 409) {
    const body = await response.json().catch(() => null);
    return body?.code === 'duplicate_parameter' ? 208 : response.status;
  }
  await response.body?.cancel();
  return response.status;
}

async function sendBrevoDigest(env, messages, id) {
  // A quick retry stays safely inside Brevo’s idempotency window.
  const first = await sendBrevo(env, messages, id, true).catch(() => 503);
  if (first !== 429 && first < 500) return first;
  await new Promise((resolve) => setTimeout(resolve, 300));
  return sendBrevo(env, messages, id, true);
}

function senderFooter(env) {
  return `${BRAND}\n${publicSiteUrl(env)?.href || ''}${env.MAIL_CONTACT ? `\n${env.MAIL_CONTACT}` : ''}`;
}

// Existing subscribers can change preferences even when the list is full.
// UNION counts a priority address once, before and after it confirms.
const EXISTING_OR_RESERVED_SQL = `
  SELECT email FROM subscriptions
  UNION SELECT email FROM delivery_policy WHERE mode = 'priority'`;

export const USED_SLOTS_SQL = `SELECT count(*) AS active FROM (
  ${EXISTING_OR_RESERVED_SQL}
  EXCEPT SELECT email FROM delivery_policy WHERE mode = 'paused'
)`;

const RECIPIENTS_SQL = `
  SELECT s.id, s.email, s.filters_json, s.confirmed_at
  FROM subscriptions s LEFT JOIN delivery_policy p ON p.email = s.email
  WHERE p.mode IS NOT 'paused'
  ORDER BY (p.mode IS 'priority') DESC, s.id`;

async function alertCapacity(db) {
  const {active} = await db.prepare(USED_SLOTS_SQL).first();
  const remaining = Math.max(0, MAX_SUBSCRIBERS - active);
  return {limit: MAX_SUBSCRIBERS, remaining, full: remaining === 0};
}

async function requestSubscription(request, env, isTest, ctx) {
  if (!emailAlertsEnabled(env)) return json({error: 'Email alerts are currently unavailable.'}, 503);
  const origin = getSiteOrigin(env);
  if (request.headers.get('Content-Type')?.split(';')[0] !== 'application/json') {
    return json({error: 'Send a JSON subscription request.'}, 415);
  }

  let email;
  let filters;
  let eventIds;
  try {
    const body = JSON.parse(await readBody(request));
    email = typeof body.email === 'string' ? body.email.trim().toLowerCase() : '';
    if (email.length > 254 || !EMAIL.test(email) || email.split('@')[0].length > 64
      || email.startsWith('.') || email.includes('..') || email.includes('.@')) {
      return json({error: 'Enter a valid email address.'}, 400);
    }
    filters = normalizeFilters(body.filters);
    if (isTest) {
      eventIds = body.eventIds;
      if (!Array.isArray(eventIds) || eventIds.length > 4 || new Set(eventIds).size !== eventIds.length
          || !eventIds.every((id) => typeof id === 'string' && /^[a-f0-9]{24}$/.test(id))) {
        return json({error: 'Open a fresh event preview and try again.'}, 400);
      }
    }
  } catch {
    return json({error: 'Enter a valid email address and check your filters.'}, 400);
  }
  if (isTest) return requestTestEmail(request, env, email, filters, eventIds);
  const accepted = () => json({
    ok: true,
    message: 'If this address can receive an update, a confirmation email will arrive shortly.',
  }, 202);
  const db = env.SUBSCRIPTIONS;
  const now = Date.now();
  const hour = Math.floor(now / HOUR);
  // The keyed, hourly bucket avoids storing IP addresses and expires after each window.
  const ip = request.headers.get('CF-Connecting-IP') || 'missing';
  const ipBucket = await sign(await signingKey(env), `rate/${hour}/${ip}`);
  if (!await consumeQuota(db, ipBucket, 4, (hour + 1) * HOUR)) return accepted();
  const addressBucket = await sign(await signingKey(env), `address/${hour}/${email}`);
  if (!await consumeQuota(db, addressBucket, 1, (hour + 1) * HOUR)) return accepted();
  // Pending links reserve no spot. The atomic check at confirmation remains authoritative.
  if ((await alertCapacity(db)).full) {
    // Neither subscription status nor private reservations belong in the response.
    const update = async () => {
      if (await db.prepare(`SELECT 1 WHERE ? IN (${EXISTING_OR_RESERVED_SQL})`).bind(email).first()) {
        await sendConfirmation(env, origin, email, filters, now, accepted);
      }
    };
    if (ctx?.waitUntil) ctx.waitUntil(update().catch(() => console.warn('Preference update unavailable')));
    else await update();
    return accepted();
  }
  return sendConfirmation(env, origin, email, filters, now, accepted);
}

async function sendConfirmation(env, origin, email, filters, now, accepted) {
  const db = env.SUBSCRIPTIONS;
  const utcDay = Math.floor(now / DAY);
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
  const message = {
    from: env.MAIL_FROM,
    to: [email],
    subject: `Confirm your event alerts | ${BRAND}`,
    text: `Confirm to receive newly listed events that match your filters on your chosen schedule.\n\n`
      + `${filtersText(filters)}\n\nConfirm your filters:\n${confirmUrl}\n\n`
      + `This link expires in 24 hours. If you didn’t request these alerts, you can ignore this message.\n\n`
      + senderFooter(env),
  };
  const status = await (mailProvider(env) === 'brevo'
    ? sendBrevo(env, [message], id, false) : sendResend(env, '', message, `confirm/${id}`));
  if (status < 200 || status >= 300) {
    // Drop unissued tokens when the provider definitively declines the request.
    if (status >= 400 && status < 500 && status !== 409) {
      await db.prepare('DELETE FROM pending_subscriptions WHERE id = ?').bind(id).run();
    }
    return json({error: 'Could not send the confirmation email. Try again later.'}, 503);
  }
  return accepted();
}

async function sampleEvents(env, eventIds, filters, now) {
  // The browser selects IDs, never the content or links in an outgoing message.
  const prefixes = new Set(eventIds.map((id) => id.slice(0, 2)));
  const records = new Map();
  await Promise.all([...prefixes].map(async (prefix) => {
    const url = new URL(`data/by-id/${prefix}.json`, publicSiteUrl(env));
    const response = await fetch(url, {redirect: 'manual', signal: AbortSignal.timeout(8000)});
    if (!response.ok) {
      console.warn('Sample index returned', response.status);
      throw new Error('Event listings are unavailable.');
    }
    const shard = await response.json();
    const updated = Date.parse(shard?.updatedAt);
    if (!Array.isArray(shard?.events) || !Number.isFinite(updated) || updated < now - 36 * HOUR) {
      throw new Error('Event listings need refreshing.');
    }
    for (const event of shard.events) {
      if (eventIds.includes(event?.id) && event.id.startsWith(prefix)) records.set(event.id, event);
    }
  }));

  // Samples include existing listings, independent of consent time and digest receipts.
  const today = torontoDay.format(now);
  const sample = {filters, confirmed_at: 0, discoveryFloor: 0};
  const events = eventIds.map((id) => records.get(id)).filter(Boolean)
    .map((event) => ({...event, discoveredAt: event.discoveredAt || new Date(now).toISOString()}));
  const candidates = prepareCandidates(events, now, today, [sample]);
  return matchingNewEvents(candidates, sample, null, today);
}

async function requestTestEmail(request, env, email, filters, eventIds) {
  const accepted = () => json({
    ok: true,
    message: 'If this address is confirmed and within the test limit, a sample email will arrive shortly.',
  }, 202);
  const db = env.SUBSCRIPTIONS;
  const now = Date.now();
  const hour = Math.floor(now / HOUR);
  const day = Math.floor(now / DAY);
  const key = await signingKey(env);
  const ip = request.headers.get('CF-Connecting-IP') || 'missing';
  const ipBucket = await sign(key, `test-ip/${hour}/${ip}`);
  if (!await consumeQuota(db, ipBucket, 4, (hour + 1) * HOUR)) return accepted();

  // Validate before looking up the address so stale previews don't reveal membership.
  const matches = await sampleEvents(env, eventIds, filters, now);
  if (matches.length !== eventIds.length) {
    return json({error: 'These events have changed. Open a fresh preview and try again.'}, 409);
  }
  const subscriber = await db.prepare(`
    SELECT id, email FROM subscriptions WHERE email = ?
      AND email NOT IN (SELECT email FROM delivery_policy WHERE mode = 'paused')
  `).bind(email).first();
  if (!subscriber) return accepted();
  const addressBucket = await sign(key, `test-address/${hour}/${email}`);
  if (!await consumeQuota(db, addressBucket, 1, (hour + 1) * HOUR)
      || !await consumeQuota(db, `test/${day}`, MAX_TEST_EMAILS, (day + 1) * DAY)) return accepted();

  const unsubscribeUrl = urlFor(getSiteOrigin(env), 'unsubscribe',
    `${subscriber.id}.${await sign(key, `unsubscribe/${subscriber.id}`)}`);
  const sample = matches.length ? matches.map(eventBrief).join('\n\n')
    : 'No matching events were available for this sample. Try a wider date range or fewer filters.';
  const message = {
    from: env.MAIL_FROM,
    to: [subscriber.email],
    subject: `Test email | ${BRAND}`,
    text: 'This is a test of your event alerts. Your saved filters and schedule are unchanged.\n\n'
      + `${sample}\n\nBrowse Ontario events:\n${explorerUrl(env).href}\n\n`
      + `Unsubscribe:\n${unsubscribeUrl}\n\n${senderFooter(env)}`,
    headers: {
      'List-Unsubscribe': `<${unsubscribeUrl}>`,
      'List-Unsubscribe-Post': 'List-Unsubscribe=One-Click',
    },
  };
  const id = crypto.randomUUID();
  const status = await (mailProvider(env) === 'brevo'
    ? sendBrevo(env, [message], id, false) : sendResend(env, '', message, `test/${id}`));
  if (status < 200 || status >= 300) return json({error: 'Could not send the test email. Try again later.'}, 503);
  return accepted();
}

function invalidLink(env) {
  return page(env, 'This link is unavailable', 'Enter your email on the event site to request a new link.', {status: 400});
}

async function confirmSubscription(request, env, token) {
  if (!TOKEN.test(token)) return invalidLink(env);
  if (request.method === 'GET') {
    return page(env, 'Confirm your event alerts', 'Confirm to activate email updates for the filters you selected.', {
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
        (${USED_SLOTS_SQL}) < ?3 OR email IN (${EXISTING_OR_RESERVED_SQL})
      )
      ON CONFLICT (email) DO UPDATE SET filters_json = excluded.filters_json,
        confirmed_at = excluded.confirmed_at
      RETURNING id, email IN (SELECT email FROM delivery_policy WHERE mode = 'paused') AS paused
    `).bind(tokenHash, now, MAX_SUBSCRIBERS),
    db.prepare(`
      DELETE FROM pending_subscriptions WHERE token_hash = ?1
        AND EXISTS (SELECT 1 FROM subscriptions WHERE email = pending_subscriptions.email AND confirmed_at = ?2)
    `).bind(tokenHash, now),
  ]);
  if (activated.results?.length && removed.meta.changes) {
    const {id, paused} = activated.results[0];
    if (paused) {
      const signature = await sign(await signingKey(env), `unsubscribe/${id}`);
      return page(env, 'Your filters are saved', 'Email delivery is still paused. You can unsubscribe to remove your settings.', {
        action: 'Unsubscribe', path: `${ROOT}/unsubscribe`, token: `${id}.${signature}`,
      });
    }
    return page(env, 'Your alerts are active', 'You’ll receive newly listed events that match your filters on your chosen schedule.');
  }
  const pending = await db.prepare('SELECT 1 FROM pending_subscriptions WHERE token_hash = ? AND expires_at > ?')
    .bind(tokenHash, now).first();
  if (pending) {
    const guide = new URL('how-to#ai-agent', publicSiteUrl(env));
    return page(env, 'The email list is full',
      `All ${MAX_SUBSCRIBERS} free spots are taken. You can retry this link within 24 hours of requesting it. `
      + `In the meantime, <a href="${escapeHtml(guide.href)}">use the AI agent guide</a> to find matching events without subscribing.`,
      {status: 429});
  }
  return invalidLink(env);
}

async function unsubscribe(request, env, token, oneClick) {
  const id = await unsubscribeId(env, token);
  if (!id) return invalidLink(env);
  if (request.method === 'GET') {
    return page(env, 'Unsubscribe from event alerts', 'Turn off email updates from Local GTA & Ontario Event Hunter.', {
      action: 'Unsubscribe', path: `${ROOT}/unsubscribe`, token,
    });
  }
  await env.SUBSCRIPTIONS.batch([
    env.SUBSCRIPTIONS.prepare('DELETE FROM pending_subscriptions WHERE email = (SELECT email FROM subscriptions WHERE id = ?)')
      .bind(id),
    env.SUBSCRIPTIONS.prepare('DELETE FROM delivery_policy WHERE email = (SELECT email FROM subscriptions WHERE id = ?)')
      .bind(id),
    env.SUBSCRIPTIONS.prepare('DELETE FROM subscriptions WHERE id = ?').bind(id),
  ]);
  if (oneClick) return new Response(null, {status: 204, headers: {'Cache-Control': 'no-store'}});
  return page(env, 'You’re unsubscribed', 'Your event alerts have stopped. You can subscribe again on the event site.');
}

async function handleSignup(request, url, env, ctx) {
  const isTest = url.pathname === `${ROOT}/test`;
  const workerOrigin = getSiteOrigin(env);
  const caller = request.headers.get('Origin');
  const canonical = Boolean(workerOrigin) && url.origin === workerOrigin;
  const allowedOrigin = canonical && (caller === workerOrigin || caller === publicSiteUrl(env)?.origin);
  if (request.method === 'OPTIONS') {
    const method = request.headers.get('Access-Control-Request-Method');
    const headers = request.headers.get('Access-Control-Request-Headers') || '';
    const knownHeaders = headers.toLowerCase().split(',').every((header) => ['', 'content-type'].includes(header.trim()));
    const methods = isTest ? ['POST'] : ['GET', 'POST'];
    if (!allowedOrigin || !methods.includes(method) || !knownHeaders) {
      return json({error: 'Open the event site to subscribe.'}, 403);
    }
    return new Response(null, {status: 204, headers: {
      'Access-Control-Allow-Origin': caller,
      'Access-Control-Allow-Methods': methods.join(', '),
      'Access-Control-Allow-Headers': 'Content-Type',
      'Access-Control-Max-Age': '600',
      'Vary': 'Origin, Access-Control-Request-Method, Access-Control-Request-Headers',
    }});
  }

  let response;
  if (request.method === 'GET' && !isTest) {
    const enabled = canonical && (!caller || allowedOrigin) && emailAlertsEnabled(env);
    try {
      response = json(enabled ? {enabled, capacity: await alertCapacity(env.SUBSCRIPTIONS)} : {enabled});
    } catch {
      response = json({enabled: false, capacity: null}, 503);
    }
  } else if (request.method === 'POST') {
    if (!allowedOrigin) return json({error: 'Open the event site to subscribe.'}, 403);
    try {
      response = await requestSubscription(request, env, isTest, ctx);
    } catch (error) {
      // Classify the error without logging any user input, credentials or URLs.
      const issue = ['Event listings are unavailable.', 'Event listings need refreshing.'].includes(error.message)
        ? error.message : ['TypeError', 'SyntaxError', 'RangeError', 'TimeoutError'].includes(error.name) ? error.name : 'request';
      console.warn(isTest ? 'Sample failed' : 'Signup failed', issue);
      response = json({error: 'Email alerts are currently unavailable. Try again later.'}, 503);
    }
  } else {
    return json({error: 'Method not allowed.'}, 405);
  }
  if (allowedOrigin) response.headers.set('Access-Control-Allow-Origin', caller);
  response.headers.append('Vary', 'Origin');
  return response;
}

export async function handleSubscriptionRequest(request, env, ctx) {
  const url = new URL(request.url);
  if (url.pathname !== ROOT && !url.pathname.startsWith(`${ROOT}/`)) return null;
  if (url.pathname === ROOT || url.pathname === `${ROOT}/test`) return handleSignup(request, url, env, ctx);
  if (url.pathname === `${ROOT}/privacy` && request.method === 'GET') {
    const provider = mailProvider(env) === 'agentmail' ? 'AgentMail' : mailProvider(env) === 'brevo' ? 'Brevo' : 'Resend';
    return page(env, 'Email alert privacy', `We use your email address and event filters to deliver the alerts you confirm. The site owner can view confirmed addresses and delivery schedules, reserve spots, set delivery priority, or pause alerts. Reserving a spot does not sign you up. ${provider} delivers the messages. Unsubscribe in any update to remove your subscription.`);
  }
  try {
    const isConfirm = url.pathname === `${ROOT}/confirm`;
    const isUnsubscribe = url.pathname === `${ROOT}/unsubscribe`;
    if (!isConfirm && !isUnsubscribe) return json({error: 'Page not found.'}, 404);
    if (request.method !== 'GET' && request.method !== 'POST') return json({error: 'Method not allowed.'}, 405);
    if (!env.SUBSCRIPTIONS || (isUnsubscribe && !(env.SUBSCRIPTION_SECRET?.length >= 32))) {
      return page(env, 'Email alerts are unavailable', 'Try again later.', {status: 503});
    }

    let token = url.searchParams.get('token') || '';
    let oneClick = false;
    if (request.method === 'POST') {
      const contentType = request.headers.get('Content-Type') || '';
      const mime = contentType.split(';')[0];
      const encoded = mime === 'application/x-www-form-urlencoded';
      if ((!encoded && !(isUnsubscribe && mime === 'multipart/form-data'))
          || url.origin !== getSiteOrigin(env)) {
        return invalidLink(env);
      }
      const body = await readBody(request, 512);
      const form = encoded ? new URLSearchParams(body) : await new Response(body, {
        headers: {'Content-Type': contentType},
      }).formData();
      oneClick = isUnsubscribe && form.get('List-Unsubscribe') === 'One-Click';
      if (!oneClick) {
        const origin = request.headers.get('Origin');
        if (!encoded || (origin && origin !== 'null' && origin !== url.origin)) return invalidLink(env);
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
  const duration = DATE_RANGES.get(range)?.daysAhead;
  return [today, duration === undefined ? '9999-12-31' : addDays(today, duration)];
}

function subscribersDue(rows, today, now) {
  // The date string is already in Toronto time. Treat it as a calendar day.
  const monday = new Date(today).getUTCDay() === 1;
  const firstOfMonth = today.endsWith('-01');
  const due = [];
  for (const row of rows) {
    const filters = JSON.parse(row.filters_json);
    const cadence = CADENCES.has(filters.cadence) ? filters.cadence : 'daily';
    if ((cadence === 'weekly' && !monday) || (cadence === 'monthly' && !firstOfMonth)) continue;
    due.push({
      ...row, filters, discoveryFloor: now - CADENCES.get(cadence).lookbackDays * DAY,
    });
  }
  return due;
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
  return text.normalize('NFKD').replace(/\p{M}/gu, '').toLocaleLowerCase('en-CA');
}

function featureNames(value) {
  if (Array.isArray(value)) return value.filter((label) => typeof label === 'string' && label.trim());
  return typeof value === 'string' && value.trim() ? [value] : [];
}

function prepareCandidates(events, now, today, activeSubscribers) {
  const oldestDiscovery = Math.min(...activeSubscribers.map(({confirmed_at, discoveryFloor}) =>
    Math.max(confirmed_at, discoveryFloor)));
  const opportunitiesOnly = activeSubscribers.every(({filters}) => filters.mode === 'opportunities');
  const needsSearch = activeSubscribers.some(({filters}) => Boolean(filters.query));
  const candidates = [];
  for (const event of events) {
    const opportunity = EVENT_FORMATS.has(event.opportunity?.type) && OPPORTUNITY_STATUSES.has(event.opportunity.status)
      ? event.opportunity : null;
    if (opportunitiesOnly && !opportunity) continue;
    const found = Date.parse(event.discoveredAt);
    if (!event.id || !event.title || !Number.isFinite(found) || found > now
        || found < oldestDiscovery) continue;
    const firstDay = event.localStartDay || dayFor(event.start);
    if (!firstDay) continue;
    let lastDay = event.localEndDay || dayFor(event.end) || firstDay;
    if (!event.localEndDay && DAYS.test(event.end)) lastDay = addDays(lastDay, -1);
    if (lastDay < firstDay) lastDay = firstDay;
    if (lastDay < today || (!event.allDay && Date.parse(event.end || event.start) < now)) continue;
    const url = safeEventUrl(event.url);
    if (!url) continue;
    const accessibility = featureNames(event.accessibility);
    const seasons = featureNames(event.seasonal);
    candidates.push({
      event, opportunity, found, firstDay, lastDay, url,
      search: needsSearch ? normalizeSearch([event.title, event.description, event.venue, event.municipality,
        event.region, event.category, event.sourceName || event.source, OPPORTUNITY_TYPES.get(opportunity?.type),
        ...accessibility, ...seasons, extraKeywords(event), ...featureNames(event.audienceKeywords)].filter(Boolean).join(' ')) : '',
      accessible: event.accessibility === true || accessibility.length > 0,
      seasonal: event.seasonal === true || seasons.length > 0 || event.category === 'seasonal',
    });
  }
  return candidates;
}

function matchingNewEvents(candidates, subscription, seen, today) {
  const {filters} = subscription;
  const [from, through] = dateWindow(filters.dateRange, today);
  const terms = normalizeSearch(filters.query).split(/\s+/).filter(Boolean);
  const opportunitiesOnly = filters.mode === 'opportunities';
  const types = savedOpportunityTypes(filters);
  const focus = filters.focus ?? [];
  const leadDay = filters.minLeadDays > 0 ? addDays(today, filters.minLeadDays) : '';
  return candidates.filter((candidate) => {
    const {event, opportunity} = candidate;
    return candidate.found > subscription.confirmed_at && candidate.found >= subscription.discoveryFloor
      && !seen?.has(event.id)
      && candidate.firstDay <= through && candidate.lastDay >= from
      && (!leadDay || candidate.firstDay >= leadDay)
      && (!opportunitiesOnly || matchesOpportunity(opportunity, types))
      && (!filters.regions.length || filters.regions.some(region => matchesRegion(event, region)))
      && matchesCampus(event, filters.campus ?? '')
      && (!filters.categories.length || filters.categories.includes(event.category))
      && matchesFocus(event, focus)
      && (filters.price === 'all' || filters.price === (event.price || 'unknown'))
      && terms.every((term) => candidate.search.includes(term))
      && (!filters.accessibility || candidate.accessible)
      && (!filters.seasonal || candidate.seasonal)
      && (!filters.social || event.discoveryPlatform);
  });
}

function detailText(value, limit = 320) {
  return typeof value === 'string' ? value.replace(/[\s\u0000-\u001f\u007f]+/gu, ' ').trim().slice(0, limit) : '';
}

function eventSchedule(event, firstDay, lastDay) {
  if (event.allDay) {
    const dayLabel = (day) => displayDate.format(Date.parse(`${day}T12:00:00Z`));
    const dates = firstDay === lastDay ? dayLabel(firstDay) : `${dayLabel(firstDay)} to ${dayLabel(lastDay)}`;
    return `${dates} · All day`;
  }
  const startsAt = Date.parse(event.start);
  const endsAt = Date.parse(event.end);
  const start = displayDateTime.format(startsAt);
  return Number.isFinite(endsAt) && endsAt > startsAt
    ? `${start} to ${displayDateTime.format(endsAt)} ET`
    : `${start} ET`;
}

function publishedContacts(value) {
  if (!Array.isArray(value)) return [];
  const lines = [];
  for (const contact of value.slice(0, 8)) {
    if (!contact || typeof contact !== 'object') continue;
    const name = detailText(contact.name, 120);
    const role = detailText(contact.role, 120);
    const email = detailText(contact.email, 254);
    const phone = detailText(contact.phone, 80);
    const url = safeEventUrl(contact.url);
    if (!EMAIL.test(email) && !phone && !url) continue;
    const label = name && role ? `${name} (${role})` : name || role;
    lines.push([label, EMAIL.test(email) ? email : '', phone, url].filter(Boolean).join(' · '));
  }
  return [...new Set(lines)].map((line, index) =>
    `${index === 0 ? 'Primary contact' : 'Backup contact'} · ${line}`);
}

function eventBrief(candidate) {
  const {event, opportunity, url, firstDay, lastDay, accessible} = candidate;
  const place = [...new Set([event.venue, event.address, event.municipality, event.region]
    .map((value) => detailText(value, 120)).filter(Boolean))].join(' · ');
  const admission = Object.hasOwn(ADMISSION_LABELS, event.price) ? ADMISSION_LABELS[event.price] : ADMISSION_LABELS.unknown;
  const access = featureNames(event.accessibility).map((value) => detailText(value, 115)).filter(Boolean);
  const accessText = access.join(', ') || (accessible ? 'Organizer mentions accessibility' : 'Details unlisted');
  const organizer = detailText(event.sourceName || event.source, 145);
  const organizerUrl = safeEventUrl(event.sourceUrl);
  const announcementUrl = safeEventUrl(event.discoveryUrl);
  const opportunityUrl = safeEventUrl(opportunity?.actionUrl);
  const action = detailText(opportunity?.label, 115);
  const contacts = publishedContacts(event.contacts);
  return [
    detailText(event.title, 240),
    eventSchedule(event, firstDay, lastDay),
    place || 'Venue unlisted',
    event.attendance?.label && `Attendance · ${detailText(event.attendance.label, 150)}`,
    event.campus && `School · ${detailText(event.campus, 145)}`,
    eventFocusLabels(event).join(' · '),
    `Admission · ${admission}`,
    `Accessibility · ${accessText}`,
    opportunity && `${OPPORTUNITY_TYPES.get(opportunity.type)} · ${OPPORTUNITY_STATUS_LABELS[opportunity.status]}`,
    detailText(event.description, 360),
    detailText(opportunity?.detail),
    action && `${action}${opportunityUrl && opportunityUrl !== url ? ` · ${opportunityUrl}` : ''}`,
    `Event details · ${url}`,
    announcementUrl && announcementUrl !== url && `Public announcement · ${announcementUrl}`,
    (organizer || (organizerUrl && organizerUrl !== url))
      && [organizer || 'Organizer calendar', organizerUrl !== url && organizerUrl].filter(Boolean).join(' · '),
    contacts.length && `Published contacts\n${contacts.map((contact) => `• ${contact}`).join('\n')}`,
  ].filter(Boolean).join('\n');
}

function digestLine(candidate) {
  if (candidate.digestLine) return candidate.digestLine;
  const {event, firstDay, lastDay} = candidate;
  let text = eventBrief(candidate);
  let bytes = encoder.encode(JSON.stringify([event.id, text])).length;
  if (bytes > MAX_DIGEST_ENTRY_BYTES - 1024) {
    text = [detailText(event.title, 240), eventSchedule(event, firstDay, lastDay),
      'See the full event listing in the browse link below.'].join('\n');
    bytes = encoder.encode(JSON.stringify([event.id, text])).length;
  }
  // The pair's two brackets and comma also cover both arrays' separators.
  return candidate.digestLine = {text, bytes};
}

function stageDigest(subscriber, matches) {
  const entry = {id: subscriber.id, confirmedAt: subscriber.confirmed_at, count: matches.length, events: [], lines: []};
  let bytes = encoder.encode(JSON.stringify(entry)).length;
  for (const candidate of matches.slice(0, MAX_EVENT_LINES)) {
    const line = digestLine(candidate);
    if (bytes + line.bytes > MAX_DIGEST_ENTRY_BYTES) break;
    bytes += line.bytes;
    entry.events.push(candidate.event.id);
    entry.lines.push(line.text);
  }
  return entry.lines.length ? entry : null;
}

function explorerUrl(env) {
  const site = publicSiteUrl(env);
  return site ? new URL('explore.html', site) : null;
}

function searchUrl(env, filters) {
  const url = explorerUrl(env);
  if (filters.mode !== 'opportunities') url.searchParams.set('mode', 'calendar');
  if (filters.mode === 'opportunities') {
    for (const type of savedOpportunityTypes(filters)) url.searchParams.append('type', type);
  }
  if (filters.query) url.searchParams.set('q', filters.query);
  for (const region of filters.regions) url.searchParams.append('region', region);
  if (filters.campus) url.searchParams.set('campus', filters.campus);
  for (const key of filters.focus ?? []) url.searchParams.append('focus', key);
  for (const category of filters.categories) url.searchParams.append('category', category);
  if (filters.price !== 'all') url.searchParams.set('price', filters.price);
  if (filters.dateRange !== 'all') url.searchParams.set('date', filters.dateRange);
  if (filters.accessibility) url.searchParams.set('accessibility', '1');
  if (filters.seasonal) url.searchParams.set('seasonal', '1');
  if (filters.social) url.searchParams.set('social', '1');
  if (filters.minLeadDays > 0) {
    url.searchParams.set('lead', filters.minLeadDays);
    url.searchParams.set('unit', 'days');
  }
  return url.href;
}

async function digestPayload(env, staged, subscribers) {
  const origin = getSiteOrigin(env);
  const key = await signingKey(env);
  // Current delivery order applies to the unsent portion of an earlier batch.
  const byId = new Map(staged.map((entry) => [entry.id, entry]));
  const messages = await Promise.all(subscribers.map(async (subscriber) => {
    const entry = byId.get(subscriber.id);
    if (!entry || subscriber.confirmed_at !== entry.confirmedAt) return null;
    const unsubscribeUrl = urlFor(origin, 'unsubscribe',
      `${subscriber.id}.${await sign(key, `unsubscribe/${subscriber.id}`)}`);
    const count = entry.count ?? entry.events.length;
    const more = count - entry.lines.length;
    const countLine = `${count} new ${count === 1 ? 'event matches' : 'events match'} your filters.`;
    const filters = JSON.parse(subscriber.filters_json);
    const browse = more > 0 ? `Browse all matches, including ${more} more newly listed:` : 'Browse these filters:';
    return {
      from: env.MAIL_FROM,
      to: [subscriber.email],
      subject: `${count} new ${count === 1 ? 'event' : 'events'} | ${BRAND}`,
      text: `${countLine}\n${filtersText(filters)}\n\n${entry.lines.join('\n\n')}\n\n`
        + `${browse}\n${searchUrl(env, filters)}\n\n`
        + `Unsubscribe:\n${unsubscribeUrl}\n\n${senderFooter(env)}`,
      headers: {
        'List-Unsubscribe': `<${unsubscribeUrl}>`,
        'List-Unsubscribe-Post': 'List-Unsubscribe=One-Click',
      },
    };
  }));
  return messages.filter(Boolean);
}

export async function sendDailyDigests(env, source) {
  if (!emailAlertsEnabled(env)) return {status: 'disabled', sent: 0};
  const provider = mailProvider(env);
  const db = env.SUBSCRIPTIONS;
  const now = Date.now();
  const today = torontoDay.format(now);
  const day = today;
  const [previous, active] = await db.batch([
    db.prepare('SELECT * FROM digest_batches WHERE day = ?').bind(day),
    db.prepare(RECIPIENTS_SQL),
    db.prepare('DELETE FROM pending_subscriptions WHERE expires_at <= ?').bind(now),
    db.prepare('DELETE FROM subscription_rate_limits WHERE expires_at <= ?').bind(now),
    db.prepare('DELETE FROM digest_event_receipts WHERE queued_at < ?').bind(now - DIGEST_RECEIPT_RETENTION),
    db.prepare('DELETE FROM digest_batches WHERE created_at < ?').bind(now - 2 * DAY),
  ]);
  let batch = previous.results[0];
  if (batch?.completed_at) return {status: 'already_sent', sent: 0};
  if (!active.results.length) return {status: 'empty', sent: 0};
  if (!batch) {
    const activeSubscribers = subscribersDue(active.results, today, now);
    if (!activeSubscribers.length) return {status: 'empty', sent: 0};
    // Avoid fetching and parsing a multi-megabyte feed for empty days, completed batches
    // or retries of a delivery that has already been staged.
    const snapshot = typeof source === 'function' ? await source({
      opportunitiesOnly: activeSubscribers.every(({filters}) => filters.mode === 'opportunities'),
      longestCadence: activeSubscribers.some(({filters}) => filters.cadence === 'monthly') ? 'monthly'
        : activeSubscribers.some(({filters}) => filters.cadence === 'weekly') ? 'weekly' : 'daily',
    }) : source;
    if (!Array.isArray(snapshot?.events) || !Number.isFinite(Date.parse(snapshot.updatedAt))
        || Date.parse(snapshot.updatedAt) < now - 36 * HOUR) {
      return {status: 'stale', sent: 0};
    }
    const candidates = prepareCandidates(snapshot.events, now, today, activeSubscribers);
    if (!candidates.length) return {status: 'empty', sent: 0};
    const receipts = await db.prepare('SELECT subscription_id, event_ids_json FROM digest_event_receipts').all();
    const seenById = new Map();
    for (const receipt of receipts.results) {
      if (!seenById.has(receipt.subscription_id)) seenById.set(receipt.subscription_id, new Set());
      const seen = seenById.get(receipt.subscription_id);
      for (const eventId of JSON.parse(receipt.event_ids_json)) seen.add(eventId);
    }

    const staged = [];
    for (const subscriber of activeSubscribers) {
      const matches = matchingNewEvents(candidates, subscriber, seenById.get(subscriber.id), today);
      if (!matches.length) continue;
      const entry = stageDigest(subscriber, matches);
      if (entry) staged.push(entry);
    }
    if (!staged.length) return {status: 'empty', sent: 0};

    // Stage an immutable daily batch and reserve only the event IDs it shows.
    // A repeated call uses the same provider idempotency key and the stored message content.
    const [, , saved] = await db.batch([
      db.prepare(`
        INSERT INTO digest_batches (day, payload_json, created_at)
        VALUES (?, ?, ?) ON CONFLICT (day) DO NOTHING
      `).bind(day, JSON.stringify({id: crypto.randomUUID(), provider, entries: staged}), now),
      db.prepare(`
        INSERT OR IGNORE INTO digest_event_receipts (subscription_id, day, event_ids_json, queued_at)
        SELECT subscriptions.id, batch.day, json_extract(entry.value, '$.events'), batch.created_at
        FROM digest_batches AS batch,
          json_each(batch.payload_json, '$.entries') AS entry,
          subscriptions
        WHERE batch.day = ? AND subscriptions.id = json_extract(entry.value, '$.id')
      `).bind(day),
      db.prepare('SELECT * FROM digest_batches WHERE day = ?').bind(day),
    ]);
    batch = saved.results[0];
    if (batch.completed_at) return {status: 'already_sent', sent: 0};
  }

  const payload = JSON.parse(batch.payload_json);
  const batchProvider = Array.isArray(payload) ? 'resend' : payload.provider;
  if (batchProvider !== provider) throw new Error('Digest delivery provider changed while a batch was pending.');
  if ((provider === 'brevo' && now - batch.created_at >= BREVO_RETRY_WINDOW)
      || (provider === 'agentmail' && now - batch.created_at >= 23 * HOUR)) {
    return {status: 'retry_window_expired', sent: 0};
  }

  // Recheck consent, pauses and priority immediately before each send or retry.
  const current = await db.prepare(RECIPIENTS_SQL).all();
  const messages = await digestPayload(env, Array.isArray(payload) ? payload : payload.entries, current.results);
  if (provider === 'agentmail') return sendAgentMailDigest(env, day, payload, messages, current.results);
  if (messages.length) {
    const status = await (provider === 'brevo' ? sendBrevoDigest(env, messages, payload.id)
      : sendResend(env, '/batch', messages, `digest/${day}`));
    if (status < 200 || status >= 300) throw new Error(`Digest delivery failed with HTTP ${status}`);
  }
  await db.prepare('UPDATE digest_batches SET completed_at = ?, payload_json = ? WHERE day = ?')
    .bind(now, '[]', day).run();
  return {status: messages.length ? 'sent' : 'empty', sent: messages.length};
}
