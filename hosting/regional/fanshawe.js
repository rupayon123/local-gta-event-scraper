// The FSU calendar serves all campuses. Only listings explicitly tagged London
// on its events page can be included in this public regional response.
const INDEX = 'https://www.fsu.ca/events';
const FEED = 'https://www.fsu.ca/fsucalendar.ics';

function londonLinks(page) {
  if (!page.includes('conbix__filter-active')) throw new Error('Missing Fanshawe event list');
  const links = new Set();
  for (const card of page.split('col-xl-4 col-lg-6 mb-30 ').slice(1)) {
    if (!card.split('"', 1)[0].split(/\s+/).includes('LondonCampus')) continue;
    const path = /href="(eventInfo\/[A-Za-z0-9_-]+)"/.exec(card)?.[1];
    if (path) links.add(new URL(path, INDEX).href);
  }
  return links;
}

function validDate(day) {
  return /^\d{4}-\d{2}-\d{2}$/.test(day) && Number.isFinite(Date.parse(day))
    && new Date(day).toISOString().startsWith(day);
}

function localDay(value) {
  const match = /^(\d{4})(\d{2})(\d{2})T(?:[01]\d|2[0-3])[0-5]\d[0-5]\d$/.exec(value);
  const day = match && match.slice(1).join('-');
  if (!day || !validDate(day)) throw new Error('Unexpected Fanshawe date');
  return day;
}

export async function fanshaweRows(start, end, getText) {
  if (!validDate(start) || !validDate(end) || start >= end || Date.parse(end) - Date.parse(start) > 366 * 86400000) {
    throw new Error('Invalid Fanshawe calendar window');
  }
  const [page, input] = await Promise.all([getText(INDEX), getText(FEED)]);
  const london = londonLinks(page);
  const calendar = input.trim().replace(/\r?\n[ \t]/g, '').replace(/\r\n/g, '\n');
  if (!calendar.startsWith('BEGIN:VCALENDAR\n') || !calendar.endsWith('\nEND:VCALENDAR')) {
    throw new Error('Missing Fanshawe calendar');
  }
  const output = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'X-WR-TIMEZONE:America/Toronto'];
  const links = [];
  const events = calendar.split('\nBEGIN:VEVENT\n').slice(1);
  if (events.length > 500) throw new Error('Too many Fanshawe events');
  for (const event of events) {
    const stop = event.search(/\nEND:VEVENT(?:\n|$)/);
    if (stop < 0) throw new Error('Incomplete Fanshawe calendar entry');
    const block = event.slice(0, stop);
    // Never forward attendees, raw markup, alarms, free-form IDs or private items.
    if (/^(?:BEGIN:|CLASS:(?!PUBLIC$)|STATUS:(?:CANCELLED|CANCELED))/mi.test(block)) continue;
    const fields = new Map();
    for (const line of block.split('\n')) {
      const field = /^(UID|DTSTART|DTEND|SUMMARY|LOCATION|DESCRIPTION|URL):([^\x00-\x1f<>]+)$/.exec(line);
      if (field) fields.set(field[1], field[2].trim());
    }
    const url = fields.get('URL');
    if (!london.has(url)) continue;
    const first = fields.get('DTSTART');
    const last = fields.get('DTEND');
    if (localDay(first) >= end || (last ? localDay(last) : localDay(first)) < start) continue;
    const uid = fields.get('UID');
    const summary = fields.get('SUMMARY');
    if (!/^fsuweb@fsu\.ca:Event: \d{1,14}$/.test(uid) || !summary || summary.length > 300) {
      throw new Error('Unverified Fanshawe event');
    }
    output.push('BEGIN:VEVENT', 'UID: ' + uid, 'DTSTART:' + first);
    if (last) output.push('DTEND:' + last);
    output.push('SUMMARY:' + summary);
    for (const key of ['LOCATION', 'DESCRIPTION']) {
      const value = fields.get(key);
      if (value) output.push(key + ':' + value.slice(0, key === 'LOCATION' ? 160 : 1200));
    }
    output.push('URL:' + url, 'END:VEVENT');
    links.push(url);
  }
  if (!links.length) throw new Error('No verified London campus events');
  output.push('END:VCALENDAR');
  return {ics: output.join('\r\n') + '\r\n', links};
}
