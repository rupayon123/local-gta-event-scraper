// Conestoga's index links to monthly tables. The index itself omits some dates.
const INDEX = 'https://blogs1.conestogac.on.ca/events/';
const MONTHS = 'January February March April May June July August September October November December'.split(' ');
const ENTITIES = {amp: '&', lt: '<', gt: '>', quot: '"', apos: "'", nbsp: ' ', ndash: '–', mdash: '—', rsquo: '’'};

function text(cell) {
  return cell.replace(/<[^>]*>/g, ' ').replace(/&(\w+|#\d+|#x[\da-f]+);/gi, (match, key) => {
    if (key[0] !== '#') return Object.hasOwn(ENTITIES, key) ? ENTITIES[key] : match;
    const code = Number(key.slice(1).replace(/^x/i, '0x'));
    return code > 0 && code <= 0x10ffff ? String.fromCodePoint(code) : match;
  }).replace(/\s+/g, ' ').trim().slice(0, 200);
}

function validDay(day) {
  return /^\d{4}-\d{2}-\d{2}$/.test(day) && Number.isFinite(Date.parse(day))
    && new Date(day).toISOString().startsWith(day);
}

function monthRows(html, url, month, start, end, events) {
  const table = /<table\b[^>]*title=["']Event listings["'][^>]*>([\s\S]*?)<\/table>/i.exec(html);
  const body = table && /<tbody\b[^>]*>([\s\S]*?)<\/tbody>/i.exec(table[1])?.[1];
  if (!body) throw new Error('Missing Conestoga event table');
  let day;
  let count = 0;
  for (const [, row] of body.matchAll(/<tr\b[^>]*>([\s\S]*?)<\/tr>/gi)) {
    const header = /<th\b[^>]*>([\s\S]*?)<\/th>/i.exec(row);
    if (header) {
      const date = /^(\w+) (\d{1,2}), (\d{4})$/.exec(text(header[1]));
      if (!date || date[1] !== MONTHS[Number(month.slice(5)) - 1] || date[3] !== month.slice(0, 4)) {
        throw new Error('Unexpected Conestoga month');
      }
      day = month + '-' + date[2].padStart(2, '0');
      if (!validDay(day)) throw new Error('Invalid Conestoga date');
      continue;
    }
    const fields = Array.from(row.matchAll(/<td\b[^>]*>([\s\S]*?)<\/td>/gi), item => item[1]);
    if (!day || fields.length !== 3) throw new Error('Incomplete Conestoga listing');
    const href = /\bhref=["']([^"']+\.php)["']/i.exec(fields[1])?.[1];
    const link = href && new URL(href, url).href;
    const [time, title, venue] = fields.map(text);
    if (!time || !title || !venue || !link?.startsWith(url) || !/^[\w-]+\.php$/.test(link.slice(url.length))) {
      throw new Error('Invalid Conestoga event details');
    }
    if (++count > 500) throw new Error('Excessive Conestoga listing count');
    if (day >= start && day < end) {
      events.push({day, time, title, venue, url: link});
    }
  }
  if (!count || (body.match(/<td\b/gi) || []).length !== count * 3) {
    throw new Error('Incomplete Conestoga month');
  }
}

export async function collegeRows(start, end, getText) {
  if (!validDay(start) || !validDay(end) || start >= end || Date.parse(end) - Date.parse(start) > 186 * 86400000) {
    throw new Error('Invalid Conestoga date range');
  }
  const index = await getText(INDEX);
  const archives = new Set(Array.from(index.matchAll(/\bhref=["']https:\/\/blogs1\.conestogac\.on\.ca\/events\/(\d{4})\/(\d{2})\/["']/g),
    match => match[1] + '-' + match[2]));
  const events = [];
  const cursor = new Date(start);
  cursor.setUTCDate(1);
  let checked = 0;
  for (; cursor.toISOString().slice(0, 10) < end; cursor.setUTCMonth(cursor.getUTCMonth() + 1)) {
    const month = cursor.toISOString().slice(0, 7);
    if (!archives.has(month)) continue;
    const url = INDEX + month.replace('-', '/') + '/';
    monthRows(await getText(url), url, month, start, end, events);
    checked++;
  }
  if (!checked) throw new Error('No Conestoga archives for this period');
  return events;
}
