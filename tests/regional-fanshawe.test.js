import assert from 'node:assert/strict';
import test from 'node:test';
import {fanshaweRows} from '../hosting/regional/fanshawe.js';

const page = '<div class="conbix__filter-active">' +
  ['LondonCampus', 'RegionalCampuses'].map((campus, i) =>
    '<div class="col-xl-4 col-lg-6 mb-30 Music ' + campus + '"><a href="eventInfo/open-' + i + '">Link</a></div>').join('');
const london = 'https://www.fsu.ca/eventInfo/open-0';
const event = (url, extra = '', start = '20270107') => [
  'BEGIN:VEVENT', 'UID: fsuweb@fsu.ca:Event: 1004647', 'DTSTART:' + start + 'T140000',
  'DTEND:' + start + 'T160000', 'SUMMARY:Welcome', 'DESCRIPTION:Student orientation. Price: Free.',
  'LOCATION:Main Hall', extra, 'URL:' + url, 'END:VEVENT',
].join('\r\n');
const makeFeed = (...items) => ['BEGIN:VCALENDAR', 'VERSION:2.0', ...items, 'END:VCALENDAR'].join('\r\n');
const read = (ics, html = page) => fanshaweRows('2027-01-01', '2027-02-01',
  url => url === 'https://www.fsu.ca/events' ? html : ics);

test('Fanshawe uses the two public endpoints and returns only matching London listings in the requested dates', async () => {
  const calls = [];
  const calendar = makeFeed(event(london, 'ATTENDEE:private@example.org\r\nX-OTHER:ignored'),
    event('https://www.fsu.ca/eventInfo/open-1'), event('https://elsewhere.example.org/'),
    event(london, 'CLASS:PRIVATE'), event(london, 'STATUS:CANCELLED'),
    event(london, '', '20270201'), event(london, '', '20261231'));
  const result = await fanshaweRows('2027-01-01', '2027-02-01', async url => {
    calls.push(url);
    return url.endsWith('.ics') ? calendar : page;
  });
  assert.deepEqual(calls, ['https://www.fsu.ca/events', 'https://www.fsu.ca/fsucalendar.ics']);
  assert.deepEqual(result.links, [london]);
  assert.equal(result.ics.match(/BEGIN:VEVENT/g).length, 1);
  assert.match(result.ics, /UID: fsuweb@fsu\.ca:Event: 1004647\r\nDTSTART:20270107T140000/);
  assert.match(result.ics, /LOCATION:Main Hall/);
  assert.doesNotMatch(result.ics, /ignored|private|ATTENDEE|CLASS:|STATUS:|<|20261231|20270201/);
});

test('Fanshawe rejects incomplete responses and invalid date windows', async () => {
  await assert.rejects(read('not a calendar'), /Missing Fanshawe calendar/);
  await assert.rejects(read(makeFeed(event(london)), '<html></html>'), /Missing Fanshawe event list/);
  await assert.rejects(read(makeFeed(event(london, 'CLASS:CONFIDENTIAL'))), /No verified/);
  await assert.rejects(read(makeFeed(event(london, '', '20270132'))), /Unexpected Fanshawe date/);
  await assert.rejects(read(makeFeed(event(london).replace('END:VEVENT', ''))), /Incomplete Fanshawe/);
  await assert.rejects(fanshaweRows('2027-01-01', '2028-04-03', () => assert.fail()), /Invalid Fanshawe/);
});
