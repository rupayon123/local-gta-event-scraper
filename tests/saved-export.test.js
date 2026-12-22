import test from 'node:test';
import assert from 'node:assert/strict';
import { calendarFile, csvFile, jsonFile, printPdf } from '../site/saved-export.js';

const school = {
  id: 'first', title: 'Co-op, "Meet & Greet"', region: 'Toronto', venue: 'Hall 1, West', campus: 'York University',
  start: '2027-01-14T15:30-05:00', end: '2027-01-14T17:00-05:00', category: 'community', price: 'free',
  audiences: ['post-secondary students'], url: 'https://example.org/fair?kind=co-op&date=14',
  contacts: [
    { name: 'Student Centre', email: 'events@example.org', phone: '+1 416 555 0112' },
    { role: 'Backup', email: 'alternate@example.org', url: 'https://example.org/help' },
  ],
  opportunity: {
    type: 'community-events', status: 'organizer-invites', actions: ['exhibit'],
    detail: 'Choose a booth.', actionUrl: 'https://example.org/apply',
  },
};
const fair = {
  id: 'second', title: 'March fair', start: '2027-03-30', localEndDay: '2027-04-02',
  description: 'First line\nSecond line',
};

test('CSV is UTF-8 with BOM and CRLF, one consistent set of columns and all contact routes', async () => {
  const file = csvFile([fair, school]);
  assert.equal(file.type, 'text/csv;charset=utf-8');
  assert.deepEqual([...new Uint8Array(await file.slice(0, 3).arrayBuffer())], [239, 187, 191]);
  const csv = await file.text();
  assert.ok(csv.endsWith('\r\n'));
  assert.doesNotMatch(csv.replaceAll('\r\n', ''), /[\r\n]/);
  assert.ok(csv.indexOf('March fair') < csv.indexOf('Co-op'));
  assert.ok(csv.includes('"Co-op, ""Meet & Greet"""'));
  assert.ok(csv.includes('"First line\r\nSecond line"'));
  assert.ok(csv.includes('"2027-03-30","2027-04-02"'));
  assert.ok(csv.includes('"York University"'));
  assert.ok(csv.includes('"Exhibit or book a booth"'));
  assert.ok(csv.includes('"Contact 2 email"'));
  assert.ok(csv.includes('"alternate@example.org"'));
  assert.ok(csv.includes('"https://example.org/apply"'));
  assert.ok(csv.includes('"\'+1 416 555 0112"'));
  const lines = csv.replace('First line\r\nSecond line', 'description').trim().split('\r\n');
  assert.equal(lines.length, 3);
  assert.equal(new Set(lines.map(line => line.split('","').length)).size, 1);
});

test('CSV quotes spreadsheet formulas even behind whitespace and excludes unsafe URLs', async () => {
  for (const title of ['=2+2', ' -1+1', ' +3', '\t@SUM(A3)', '\r=1', '＝10', '＠test']) {
    const csv = await csvFile([{ ...school, title, url: 'javascript:alert(1)' }]).text();
    assert.ok(csv.includes('"\'' + title.replace('\r', '\r\n') + '"'));
    assert.doesNotMatch(csv, /javascript:/);
  }
});

test('JSON reopens as the selected ordered objects without losing metadata', async () => {
  assert.deepEqual(JSON.parse(await jsonFile([fair, school]).text()), [fair, school]);
});

test('calendar serializes Toronto instants in winter and summer, contacts, URLs and original order', async () => {
  const summer = { id: 'summer', title: 'Summer', start: '2027-06-11T12:00-04:00' };
  const ics = (await calendarFile([school, summer]).text()).replaceAll('\r\n ', '');
  assert.ok(ics.startsWith('BEGIN:VCALENDAR\r\nVERSION:2.0\r\n'));
  assert.ok(ics.endsWith('END:VCALENDAR\r\n'));
  assert.ok(ics.includes('DTSTART:20270114T203000Z\r\nDTEND:20270114T220000Z'));
  assert.ok(ics.includes('DTSTART:20270611T160000Z'));
  assert.equal(ics.match(/DTEND:/g).length, 1);
  assert.ok(ics.includes('LOCATION:York University · Hall 1\\, West · Toronto'));
  assert.ok(ics.includes('URL:' + school.url));
  assert.ok(ics.includes('alternate@example.org'));
  assert.ok(ics.includes('https://example.org/apply'));
  assert.ok(ics.indexOf('UID:first@') < ics.indexOf('UID:summer@'));
});

test('day events advance the inclusive final date exactly once, including year boundaries', async () => {
  const one = { id: 'single', title: 'Single day', start: '2026-12-31' };
  const exclusive = { ...one, id: 'multi', end: '2027-01-04' };
  const ics = await calendarFile([one, exclusive, fair, { ...fair, end: '2027-04-03' }]).text();
  assert.match(ics, /DTEND;VALUE=DATE:20270101\r\n/);
  assert.match(ics, /DTEND;VALUE=DATE:20270104\r\n/);
  assert.equal(ics.match(/DTEND;VALUE=DATE:20270403/g).length, 2);
});

test('calendar cannot inject new properties and folds UTF-8 text within 75 octets', async () => {
  const title = 'Festival; ' + 'Été 🎡'.repeat(40) + '\r\nATTENDEE:test';
  const body = await calendarFile([{ ...school, title, url: 'data:text/html,hidden' }]).text();
  assert.doesNotMatch(body, /\uFFFD|\r\nATTENDEE:|\r\nURL:/);
  assert.ok(body.split('\r\n').every(line => Buffer.byteLength(line) <= 75));
  assert.ok(body.replaceAll('\r\n ', '').includes(title.replace(';', '\\;').replace('\r\n', '\\n')));
  assert.doesNotMatch(body.replaceAll('\r\n', ''), /[\r\n]/);
});

test('empty PDF selection never opens the browser dialog', () => {
  assert.throws(() => printPdf([]), /Select at least one/);
});
