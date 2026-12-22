// Injected at build time only for files too large for a single Pages asset.
const largeFeeds = {};

async function serveFeed(request, assets, parts) {
  if (!['GET', 'HEAD'].includes(request.method)) {
    return new Response(null, {status: 405, headers: {Allow: 'GET, HEAD'}});
  }
  // Check every response before sending a byte. Pages can return its HTML fallback with status 200.
  const responses = await Promise.all(parts.map(async ([path, size]) => {
    try {
      const response = await assets.fetch(new Request(new URL(path, request.url), {
        redirect: 'manual', headers: {'Accept-Encoding': 'identity'},
      }));
      // The binding may omit Content-Length. FixedLengthStream still enforces the total.
      const length = response.headers.get('Content-Length');
      if (response.status === 200 && response.body &&
          response.headers.get('Content-Type')?.split(';')[0] === 'application/octet-stream' &&
          (length === null || Number(length) === size)) return response;
      await response.body?.cancel();
    } catch { /* A missing asset makes the whole snapshot unavailable. */ }
    return null;
  }));
  const missing = responses.includes(null);
  const length = parts.reduce((sum, [, size]) => sum + size, 0);
  const headers = {
    'Content-Type': 'application/json; charset=utf-8',
    'Cache-Control': 'public, max-age=300, must-revalidate',
    'X-Content-Type-Options': 'nosniff',
    'Content-Length': String(length),
  };
  if (missing || request.method === 'HEAD') {
    await Promise.allSettled(responses.map(response => response?.body.cancel()));
    if (missing) return new Response(null, {status: 503, headers: {'Cache-Control': 'no-store'}});
    return new Response(null, {headers});
  }
  // Native byte streams avoid decoding UTF-8 boundaries or buffering the feed in Worker memory.
  const {readable, writable} = new FixedLengthStream(length);
  (async () => {
    for (const response of responses) {
      await response.body.pipeTo(writable, {preventClose: true});
    }
    await writable.close();
  })().catch(() => writable.abort().catch(() => {}));
  return new Response(readable, {headers});
}

export default {
  fetch(request, env) {
    const { pathname } = new URL(request.url);
    if (Object.hasOwn(largeFeeds, pathname)) return serveFeed(request, env.ASSETS, largeFeeds[pathname]);
    if (pathname.startsWith('/api/calendars/')) {
      return env.REGIONAL.fetch(request);
    }
    if (pathname === '/api/subscriptions' || pathname.startsWith('/api/subscriptions/')) {
      return env.ALERTS.fetch(request);
    }
    return env.ASSETS.fetch(request);
  },
};
