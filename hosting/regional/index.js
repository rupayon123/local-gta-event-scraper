// A read-only Canadian regional calendar collector. Clients cannot supply
// publisher URLs, headers or date ranges. This Worker has no access to mail or D1.
import {simcoeRows} from './simcoe.js';
import {fanshaweRows} from './fanshawe.js';
import {collegeRows} from './college.js';

const toronto = new Intl.DateTimeFormat('en-CA', {
  timeZone: 'America/Toronto', year: 'numeric', month: '2-digit', day: '2-digit',
});
const feeds = new Map([
  ['conservation-halton', 90],
  ['kitchener-themuseum', 90],
  ['credit-valley-terra-cotta', 90],
  ['halton-region', 90],
  ['conestoga-public-events', 180],
  ['uog-csa', 365],
  ['fanshawe-student-union', 365],
  ['ottawa-cohere-centre', 365],
  ['barrie-community', 365],
  ['innisfil-community', 365],
  ['explore-huntsville-events', 365],
]);
const tribe = {
  'ottawa-cohere-centre': 'https://coherecentre.ca/wp-json/tribe/events/v1/events',
  'explore-huntsville-events': 'https://explorehuntsville.ca/wp-json/tribe/events/v1/events',
  'credit-valley-terra-cotta': 'https://cvc.ca/wp-json/tribe/events/v1/events?venue=37445',
  'conservation-halton': 'https://www.conservationhalton.ca/wp-json/tribe/events/v1/events',
};
const scalar = (record, keys) => Object.fromEntries(keys.filter(k =>
  ['string', 'boolean', 'number'].includes(typeof record?.[k])).map(k => [k, record[k]]));
const person = ['organizer', 'email', 'phone', 'url', 'website'];

function publicEvent(item) {
  if (!item?.title || !item.url || !item.start_date) throw new Error('Missing event');
  const event = scalar(item, ['id', 'title', 'start_date', 'end_date', 'utc_start_date', 'utc_end_date',
    'timezone', 'all_day', 'url', 'cost', 'event_status', 'virtual', 'virtual_event']);
  event.venue = scalar(item.venue, [...person, 'venue', 'city', 'province', 'stateprovince', 'country']);
  event.organizer = (Array.isArray(item.organizer) ? item.organizer : [item.organizer]).slice(0, 6)
    .map(o => scalar(o, person));
  event.categories = (item.categories || []).map(c => scalar(c, ['id', 'name']));
  if (Array.isArray(item.cost_details?.values)) event.cost_details = {values: item.cost_details.values};
  return event;
}

async function published(id, page, start, end, getText) {
  if (id === 'kitchener-themuseum') {
    const text = (await getText('https://themuseum.ca/events/ical/')).trim();
    if (!text.startsWith('BEGIN:VCALENDAR') || !text.endsWith('END:VCALENDAR')
        || !text.includes('BEGIN:VEVENT') || !text.includes('END:VEVENT')) {
      throw new Error('Incomplete Kitchener calendar');
    }
    const fields = text.replace(/\r?\n[ \t]/g, '').split(/\r?\n/)
      .filter(line => /^(?:BEGIN|END|VERSION|PRODID|TZID|X-WR-TIMEZONE|UID|DTSTART|DTEND|DTSTAMP|URL|SUMMARY|CATEGORIES|LOCATION|STATUS|RRULE|RECURRENCE-ID|EXDATE|RDATE|TZOFFSETFROM|TZOFFSETTO|TZNAME)[:;]/i.test(line));
    if (!fields.some(line=>line.startsWith('URL:https://themuseum.ca/'))) throw new Error('Missing event links');
    return {ics:fields.join('\r\n') + '\r\n'};
  }
  if (id === 'fanshawe-student-union') return fanshaweRows(start, end, getText);
  if (id === 'barrie-community' || id === 'innisfil-community') return simcoeRows(id, start, end, getText);
  if (id === 'conestoga-public-events') return collegeRows(start, end, getText);
  if (id === 'halton-region' || id === 'uog-csa') {
    const halton = id === 'halton-region';
    const endpoint = halton
      ? 'https://www.halton.ca/api/events/GetEventsForCalendar'
      : 'https://csaonline.ca/wp-json/csa/v1/events';
    const query = new URLSearchParams(halton
      ? {path: '/The-Region/Events', startDate: start, endDate: end}
      : {from: start, to: end});
    const items = JSON.parse(await getText(endpoint + '?' + query));
    if (!Array.isArray(items) || !items.length || items.length > 1200) throw new Error('Unverified calendar');
    return items.map(item => {
      if (!item?.title || !(halton ? item.startDate && item.pageURL : item.day && item.url)) {
        throw new Error('Incomplete calendar');
      }
      return scalar(item, halton
        ? ['nodeID', 'title', 'startDate', 'endDate', 'eventAllDay', 'address', 'city', 'pageURL',
          'isOnline', 'price', 'status', 'contactEmail']
        : ['day', 'title', 'url', 'where', 'time', 'host']);
    });
  }
  const url = new URL(tribe[id]);
  for (const [key, value] of Object.entries({start_date:start, end_date:end, per_page:50, page})) {
    url.searchParams.set(key, value);
  }
  const data = JSON.parse(await getText(url.href));
  if (!Number.isInteger(data.total_pages) || data.total_pages > 12 || data.total_pages < page
      || !Array.isArray(data.events) || !data.events.length || data.events.length > 50
      || (data.total_pages > page && !data.next_rest_url)) throw new Error('Unverified page');
  return {events: data.events.map(publicEvent), total_pages: data.total_pages,
    total: data.total, next_rest_url: page < data.total_pages};
}

export async function calendar(request, load = fetch, cache = globalThis.caches?.default, now = new Date()) {
  const url = new URL(request.url);
  const match = /^\/api\/calendars\/([a-z-]+)(?:\/([1-9]|1[0-2]))?$/.exec(url.pathname);
  const id = match?.[1];
  if (request.method !== 'GET' || url.search || !feeds.has(id) || !!match[2] !== !!tribe[id]) {
    return new Response(null, {status: 404});
  }
  const page = Number(match[2] || 1);
  const start = toronto.format(now);
  const end = new Date(Date.parse(start) + feeds.get(id) * 86400000).toISOString().slice(0, 10);
  const key = new Request('https://local-gta-event-scraper.pages.dev' + url.pathname + '?day=' + start);
  const hit = await cache?.match(key).catch(() => null);
  if (hit) return hit;
  const getText = async target => {
    const response = await load(target, {redirect:'manual', signal:AbortSignal.timeout(12000),
      headers:{'User-Agent':'Local GTA Event Scraper/1.0 (public events index)'}});
    if (response.status !== 200 || Number(response.headers.get('content-length')) > 4000000) {
      throw new Error('Unavailable calendar');
    }
    const text = await response.text();
    if (text.length > 4000000) throw new Error('Oversized calendar');
    return text;
  };
  try {
    const data = await published(id, page, start, end, getText);
    const response = Response.json({id, page, start, end, checkedAt:now.toISOString(), data},
      {headers:{'Cache-Control':'public, max-age=900', 'X-Robots-Tag':'noindex'}});
    if (cache) await cache.put(key, response.clone()).catch(() => {});
    return response;
  } catch {
    return Response.json({error:'Calendar unavailable'}, {status:503, headers:{'Cache-Control':'no-store'}});
  }
}

export default {fetch: request => calendar(request)};
