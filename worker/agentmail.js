// AgentMail has one send per recipient. Reserve one retry per send plus the
// snapshot fetch under the Workers Free limit of 50 outbound subrequests.
export const AGENTMAIL_BATCH_LIMIT = 24;

async function postMessage(env, message, key) {
  const inbox = encodeURIComponent(env.MAIL_FROM);
  const {to, subject, text} = message;
  if (!Array.isArray(to) || to.length !== 1) throw new TypeError('Expected one recipient.');
  // AgentMail supplies List-Unsubscribe on the shared domain. Always retain
  // the site's per-subscriber unsubscribe link in the plain text too.
  const headers = /@agentmail\.to$/i.test(env.MAIL_FROM) ? undefined : message.headers;
  const response = await fetch(`https://api.agentmail.to/v0/inboxes/${inbox}/messages/send`, {
    method: 'POST',
    headers: {
      Authorization: `Bearer ${env.AGENTMAIL_API_KEY}`,
      'Idempotency-Key': key,
      'Content-Type': 'application/json',
      'User-Agent': 'LocalGTAEventScraper/1.0',
    },
    body: JSON.stringify({to, subject, text, headers, reply_to: [env.MAIL_FROM], track_opens: false}),
    signal: AbortSignal.timeout(8000),
    redirect: 'manual',
  });
  if (response.ok) {
    const result = await response.json().catch(() => null);
    return {status: result?.message_id ? response.status : 502};
  }
  // Keep recipient addresses, confirmation links and credentials out of logs.
  const code = await response.json().then((value) => value?.code).catch(() => null);
  console.warn('AgentMail request declined', response.status,
    typeof code === 'string' && /^[a-z0-9_]{1,60}$/.test(code) ? code : 'unclassified');
  const seconds = Number(response.headers.get('Retry-After') ?? '1');
  return {status: response.status, wait: Number.isFinite(seconds) && seconds >= 0 ? seconds * 1000 : 1000};
}

export async function sendAgentMail(env, message, key) {
  // Reuse the original key on timeouts as well as explicit rate limits.
  // https://docs.agentmail.to/idempotency
  const send = () => postMessage(env, message, key).catch((error) => {
    console.warn('AgentMail delivery interrupted', error?.name === 'TimeoutError' ? 'timeout' : 'request');
    return {status: 503, wait: 1000};
  });
  const first = await send();
  if (first.status !== 429 && first.status !== 409 && first.status < 500) return first;
  const delay = first.wait ?? 1000;
  if (delay > 3000) return first;
  await new Promise((resolve) => setTimeout(resolve, delay));
  return send();
}

export async function sendAgentMailDigest(env, day, batch, messages, subscribers) {
  if (batch.retryAt > Date.now()) return {status: 'rate_limited', sent: 0};
  const ids = new Map(subscribers.map((subscriber) => [subscriber.email, subscriber.id]));
  const remaining = messages.filter((message) => !batch.accepted?.[ids.get(message.to[0])]);
  const accepted = {};
  let failure = 0;
  let retryAt = 0;
  for (const message of remaining.slice(0, AGENTMAIL_BATCH_LIMIT)) {
    const id = ids.get(message.to[0]);
    const {status, wait} = await sendAgentMail(env, message, `digest-${batch.id}-${id}`);
    if (status >= 200 && status < 300) {
      accepted[id] = true;
      continue;
    }
    failure = status;
    if (status === 429) {
      retryAt = Date.now() + (wait ?? 1000);
      break;
    }
    if (status === 401 || status >= 500) break;
    // A rejection for one recipient shouldn't block other subscribers.
  }

  const sent = Object.keys(accepted).length;
  if (sent !== remaining.length) {
    // Persist only opaque IDs. Merge instead of overwriting a concurrent
    // runner's progress. A crash before this statement is covered by the
    // same per-recipient provider key for up to 24 hours.
    await env.SUBSCRIPTIONS.prepare(`
      UPDATE digest_batches SET payload_json = json_patch(payload_json, ?)
      WHERE day = ? AND completed_at IS NULL
    `).bind(JSON.stringify({accepted, ...(retryAt && {retryAt})}), day).run();
    if (failure) throw new Error(`Digest delivery failed with HTTP ${failure}`);
    return {status: 'partial', sent};
  }
  await env.SUBSCRIPTIONS.prepare(`
    UPDATE digest_batches SET completed_at = ?, payload_json = '[]'
    WHERE day = ? AND completed_at IS NULL
  `).bind(Date.now(), day).run();
  return {status: sent ? 'sent' : 'empty', sent};
}
