// Public municipal calendars. Publish event fields only, never Drupal settings or HTML.
const city = 'https://www.barrie.ca/community-recreation-environment/community-events';
const town = 'https://www.innisfil.ca/community-recreation/events';
const stamp = /^\d{4}-\d\d-\d\d(?:T\d\d:\d\d(?::\d\d)?(?:Z|[+-]\d\d:\d\d)?)?$/;
const plain = s => typeof s === 'string' ? s.replace(/<[^>]*>/g, '').replace(/\s+/g, ' ').trim().slice(0, 200) : '';
const valid = s => typeof s === 'string' && stamp.test(s) && Number.isFinite(Date.parse(s));

function within(row, start, end) {
  if (!row.title || /^(?:cancell?ed|postponed)\b/i.test(row.title) || !valid(row.start)
      || row.start.slice(0, 10) >= end) return false;
  if (!valid(row.end)) delete row.end;
  const last = row.end || row.start;
  return row.end && last.length === 10 ? last > start : last.slice(0, 10) >= start;
}

function townList(html, start, end) {
  const rows = new Map();
  // Use Toronto timestamps, not the first date embedded in recurring event paths.
  for (const entry of html.split('data-calendar-list-result').slice(1)) {
    const block = entry.slice(0, 2400);
    const link = block.match(/<a\b[^>]*href="(\/community-recreation\/events\/[\w-]+\/?)"[^>]*>([^]*?)<\/a>/i);
    if (!link) continue;
    const times = Array.from(block.matchAll(/<time\b[^>]*datetime="([^"]+)"/gi), item => item[1]);
    const row = {title:plain(link[2]), externalId:link[1], url:'https://www.innisfil.ca'+link[1],
      start:times[0], end:times[1]};
    if (within(row, start, end)) rows.set(row.externalId + '#' + row.start, row);
  }
  return [...rows.values()];
}

function cityList(html, start, end) {
  const rows = [];
  for (const block of html.matchAll(/<script\b[^>]*data-drupal-selector="drupal-settings-json"[^>]*>([^]*?)<\/script>/gi)) {
    for (const view of JSON.parse(block[1]).fullCalendarView || []) {
      const raw = view.calendar_options;
      const options = typeof raw === 'string' ? JSON.parse(raw) : raw;
      if (options?.timeZone && options.timeZone !== 'America/Toronto') continue;
      for (const item of options?.events || []) {
        if (!/^\/community-recreation-environment\/community-events\/[\w-]+\/?$/.test(item?.url)) continue;
        const externalId = String(item.eid || item.id || '');
        if (!/^[\w-]{1,120}$/.test(externalId)) continue;
        // The normalizer interprets naive times as America/Toronto, just like the publisher.
        const row = {title:plain(item.title), externalId, url:'https://www.barrie.ca'+item.url,
          start:item.start, end:item.end};
        if (within(row, start, end)) rows.push(row);
      }
    }
  }
  return rows;
}

function details(text, url) {
  const fields = new Map();
  for (const m of text.matchAll(/<div class="field__label">([^<]+)<\/div>\s*<div class="field__item">([^<]+)<\/div>/g)) {
    fields.set(m[1], plain(m[2]));
  }
  const value = {};
  const name = fields.get('Contact') || '';
  const org = fields.get('Organization') || '';
  const email = fields.get('Email') || (name.includes('@') ? name : '');
  const phone = fields.get('Phone') || '';
  if (name || email || phone) value.contacts = [{
    name:name && !name.includes('@') ? name : org,
    role:name && !name.includes('@') && org ? org : 'Published event contact', email, phone, url,
  }];
  const site = fields.get('Location');
  if (site) value.venue = [site, fields.get('Address')].filter(Boolean).join(', ');
  if (/^friday harbour/i.test(site)) value.municipality = 'Innisfil';
  const price = fields.get('Cost');
  if (/^(?:free to attend|complimentary admission|free$)/i.test(price)) value.price = 'free';
  else if (/^\$[1-9]/.test(price)) value.price = 'paid';
  return value;
}

export async function simcoeRows(id, start, end, getText) {
  if (!['barrie-community', 'innisfil-community'].includes(id)) throw new Error('Unknown Simcoe calendar');
  const barrie = id === 'barrie-community';
  const rows = barrie ? cityList(await getText(city), start, end) : townList(await getText(town), start, end);
  if (!rows.length || rows.length > 900) throw new Error('Invalid Simcoe calendar');
  if (!barrie) return rows;
  const selected = new Set(rows.filter(row => /show|fest|expo|market|conference|convention|fair/i.test(row.title))
    .sort((a,b) => a.start < b.start ? -1 : a.start > b.start ? 1 : 0).map(row => row.url));
  // Only fixed-host, one-segment event paths produced by cityList are requested.
  for (const url of [...selected].slice(0,6)) {
    try {
      const extra = details(await getText(url), url);
      for (const row of rows) if (row.url === url) Object.assign(row, extra);
    } catch { break; } // Optional detail outages cannot discard a successful base calendar.
  }
  return rows;
}
