export default {
  fetch(request, env) {
    const { pathname } = new URL(request.url);
    if (pathname.startsWith('/api/calendars/')) {
      return env.REGIONAL.fetch(request);
    }
    if (pathname === '/api/subscriptions' || pathname.startsWith('/api/subscriptions/')) {
      return env.ALERTS.fetch(request);
    }
    return env.ASSETS.fetch(request);
  },
};
