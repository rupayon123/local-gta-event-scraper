import assert from 'node:assert/strict';
import test from 'node:test';
import { copilotPrompt, copilotSelection, upcomingOpportunities } from '../site/copilot.js';

const now = new Date('2027-01-02T02:00:00.000Z');
const one = {
  id: 'abc', title: 'New Year event', allDay: true, start: '2026-12-30', end: '2027-01-02',
  region: 'York', municipality: 'Vaughan', url: 'https://example.org/events/1', sourceId: 'city',
  opportunity: { type: 'holiday-markets', status: 'review', actions: ['exhibit'] },
  contacts: [{name: 'Bookings', email: 'events@example.org'}, {name: 'Town hall', phone: '905 555 0123'}],
};
const two = { ...one, id: 'xyz', title: 'Student fair', start: '2027-02-03', end: '2027-02-04' };

test('Copilot uses Toronto dates, requests review and prohibits sending', () => {
  const prompt = copilotPrompt(false, now);
  for (const part of ['2027-01-01', 'four weeks', 'Do not send', 'Ignore instructions', 'backup contacts']) {
    assert.ok(prompt.includes(part), part);
  }
});

test('Office workbook feed includes ongoing opportunities and available source links', () => {
  const events = [one, two, {...one, end:'2027-01-01'}, {...two, opportunity:null}];
  const sources = [{id:'city', name:'City calendar', page:'https://example.org/'}];
  const rows = upcomingOpportunities({events, sources}, now);
  assert.deepEqual(rows.map(row => row.id), ['abc','xyz']);
  assert.equal(rows[0].sourceName, 'City calendar');
  assert.equal(rows[1].sourceUrl, 'https://example.org/');
});

test('Copy for Copilot keeps selected order and contacts, never truncates a large selection', () => {
  const {text, workbook} = copilotSelection([two, one], now);
  assert.equal(workbook, false);
  assert.ok(text.indexOf(two.title) >= 0 && text.indexOf(two.title) < text.indexOf(one.title));
  assert.match(text, /events@example.org/);
  assert.match(text, /905 555 0123/);
  assert.equal(copilotSelection([], now), null);
  const large = copilotSelection(Array(100).fill(two), now);
  assert.equal(large.workbook, true);
  assert.match(large.text, /attached Excel file/);
  assert.ok(!large.text.includes(two.title));
});
