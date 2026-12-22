// A second collector for two public calendars, using only the publishers' documented
// event fields. Clients cannot choose the upstream URL, date window or headers.
const regionalFeeds = new Set(['/api/calendars/halton-region', '/api/calendars/credit-valley-terra-cotta']);
const toronto = new Intl.DateTimeFormat('en-CA', {year:'numeric',month:'2-digit',day:'2-digit',timeZone:'America/Toronto'});

export async function regionalCalendar(request, load = fetch, cache = globalThis.caches?.default) {
  const url = new URL(request.url);
  if (!regionalFeeds.has(url.pathname) || url.search || request.method !== 'GET') {
    return new Response(null, { status: 404 });
  }
  const start = toronto.format(new Date());
  const end = new Date(Date.parse(start) + 90 * 86400000).toISOString().slice(0,10);
  const cacheKey = new Request(url.origin + url.pathname + '?day=' + start);
  const hit = await cache?.match(cacheKey);
  if (hit) return hit;
  const halton = url.pathname.endsWith('halton-region');
  const upstream = new URL(halton
    ? 'https://www.halton.ca/api/events/GetEventsForCalendar'
    : 'https://cvc.ca/wp-json/tribe/events/v1/events');
  upstream.search = new URLSearchParams(halton
    ? {path:'/The-Region/Events',startDate:start,endDate:end}
    : {venue:'37445',per_page:'50',start_date:start,end_date:end});
  let response;
  try {
    const res = await load(upstream, {redirect:'error', headers:{Accept:'application/json','User-Agent':'Local GTA Event Scraper public calendar/1.0'}});
    if (!res.ok) throw Error('Publisher unavailable');
    const data = await res.json();
    const events = halton ? data : data.events;
    if (!Array.isArray(events) || (!halton && (data.total_pages > 1 || data.next_rest_url))) throw Error('Partial calendar');
    const fields = halton ? ['nodeID','title','startDate','endDate','eventAllDay','address','city','pageURL','isOnline','price','status']
      : ['id','title','start_date','end_date','utc_start_date','utc_end_date','timezone','all_day','url','cost','event_status','virtual'];
    const rows = events.map(row => {
      if (!row.title || !(halton ? row.startDate : row.start_date)) throw Error('Incomplete event');
      const item = Object.fromEntries(fields.filter(k=>typeof row[k] !== 'object').map(k=>[k,row[k]]));
      if (!halton) item.venue = {venue:row.venue?.venue,city:row.venue?.city};
      return item;
    });
    response = Response.json({start,end,checkedAt:new Date().toISOString(),events:rows},
      {headers:{'Cache-Control':'public, max-age=1800'}});
  } catch {
    response = Response.json({error:'Calendar unavailable'}, {status:503,headers:{'Cache-Control':'public, max-age=120'}});
  }
  if (cache) await cache.put(cacheKey, response.clone()).catch(() => {});
  return response;
}

export default {
  fetch(request, env) {
    const { pathname } = new URL(request.url);
    if (pathname.startsWith('/api/calendars/')) return regionalCalendar(request);
    if (pathname === '/api/subscriptions' || pathname.startsWith('/api/subscriptions/')) {
      return env.ALERTS.fetch(request);
    }
    return env.ASSETS.fetch(request);
  },
};
