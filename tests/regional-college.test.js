import assert from 'node:assert/strict';
import test from 'node:test';
import {collegeRows} from '../hosting/regional/college.js';

const base = 'https://blogs1.conestogac.on.ca/events/';
const december = base + '2026/12/';
const january = base + '2027/01/';
const month = (day, body) => `<table title="Event listings"><tbody>
<tr><th scope="col" colspan="3">${day}</th></tr>${body}</tbody></table>`;
const row = (name, label) => `<tr><td><!-- Clock --> 5:30 p.m. - 6 p.m.</td>
<td><A href="${name}.php"> ${label} </A></td><td>Waterloo&nbsp;campus</td></tr>`;
const index = [december, january, january, base + '2027/02/', 'https://example.org/events/2027/01/']
  .map(url => `<a href="${url}">Archive</a>`).join('');

test('Conestoga reads each relevant month once and groups multiple events by date', async () => {
  const calls = [];
  const pages = {
    [base]: index,
    [december]: month('December 30, 2026', row('past', 'Earlier session')),
    [january]: month('January  1, 2027 ', row('new_1', 'A &amp; B') + row(january + 'new_2', 'Open <b>house</b>')
      + '<tr><th>January 3, 2027</th></tr>' + row('later', 'Later session')),
  };
  const rows = await collegeRows('2026-12-31', '2027-01-03', async url => {
    calls.push(url);
    return pages[url];
  });
  assert.deepEqual(calls, [base, december, january]);
  assert.deepEqual(rows, [
    {day: '2027-01-01', time: '5:30 p.m. - 6 p.m.', title: 'A & B', venue: 'Waterloo campus', url: january + 'new_1.php'},
    {day: '2027-01-01', time: '5:30 p.m. - 6 p.m.', title: 'Open house', venue: 'Waterloo campus', url: january + 'new_2.php'},
  ]);
});

test('Conestoga rejects missing archives, truncated tables, foreign links and invalid dates', async () => {
  const good = row('open_house', 'Open house');
  for (const page of [
    '', month('January 1, 2027', ''), month('January 1, 2027', good + '<tr><td>Truncated'),
    month('January 1, 2027', good + row('https://example.org/events/demo', 'Redirect')),
    month('December 1, 2026', good), month('January 32, 2027', good), month('January 1, 2027', good).slice(0, -12),
  ]) {
    await assert.rejects(collegeRows('2027-01-01', '2027-02-01', async url => url === base ? index : page), /Conestoga/);
  }
  await assert.rejects(collegeRows('2027-01-01', '2027-02-01', async () => ''), /No Conestoga archives/);
  await assert.rejects(collegeRows('2027-02-30', '2027-03-02', assert.fail), /Invalid Conestoga date range/);
  await assert.rejects(collegeRows('2027-01-01', '2028-01-01', assert.fail), /Invalid Conestoga date range/);
});

test('Conestoga never publishes an earlier month as a successful recovery if a later request fails', async () => {
  await assert.rejects(collegeRows('2026-12-22', '2027-01-02', async url => {
    if (url === base) return index;
    if (url === december) return month('December 23, 2026', row('old', 'Old'));
    throw new Error('Timeout');
  }), /Timeout/);
});
