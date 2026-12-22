import assert from 'node:assert/strict';
import test from 'node:test';
import { eventPlace, formatEventBrief, formatSavedBrief, loadSaved, toggleSaved } from '../site/event-tools.js';
import { calendarFile, csvFile } from '../site/saved-export.js';

const event = {
  id: 'orientation', title: 'Winter orientation', start: '2027-01-07',
  venue: 'Student Centre', audiences: ['post-secondary students'],
};

function useSavedStorage(t) {
  const original = Object.getOwnPropertyDescriptor(globalThis, 'localStorage');
  const store = new Map();
  Object.defineProperty(globalThis, 'localStorage', {
    configurable: true,
    value: { getItem: key => store.get(key), setItem: (key, value) => store.set(key, value) },
  });
  t.after(() => {
    if (original) Object.defineProperty(globalThis, 'localStorage', original);
    else delete globalThis.localStorage;
  });
}

test('school survives a saved copy and appears separately from the venue in exports', (t) => {
  useSavedStorage(t);
  const row = { ...event, campus: ' University of\nToronto ' };
  assert.equal(toggleSaved(row), true);
  const saved = loadSaved();
  assert.equal(saved[0].campus, 'University of Toronto');
  for (const text of [formatEventBrief(row), formatSavedBrief(saved)]) {
    assert.match(text, /^School: University of Toronto\nWhere: Student Centre$/m);
  }
});

test('saved copies preserve recognized participation options for offline export', async (t) => {
  useSavedStorage(t);
  const opportunity = { type: 'community-events', status: 'review', label: 'Contact the host' };
  toggleSaved({ ...event, opportunity: { ...opportunity,
    actions: ['partner', 'exhibit', null, 'unknown', 'partner', '__proto__'] } });
  toggleSaved({ ...event, id: 'legacy', opportunity });
  toggleSaved({ ...event, id: 'invalid', opportunity: { ...opportunity, actions: 'exhibit' } });
  const saved = loadSaved();
  assert.deepEqual(saved.map(row => row.opportunity.actions), [['partner', 'exhibit'], [], []]);
  assert.equal(saved[1].opportunity.label, 'Contact the host');
  assert.doesNotMatch(formatEventBrief(saved[1]), /^Participation:/m);
  const options = 'Partner with organizers, Exhibit or book a booth';
  assert.ok(formatSavedBrief(saved).includes('Participation: ' + options));
  assert.ok((await csvFile(saved).text()).includes('"' + options + '"'));
  const calendar = (await calendarFile(saved).text()).replaceAll('\r\n ', '');
  assert.ok(calendar.includes('Participation: ' + options.replace(',', '\\,')));
});

test('student attendance alone never implies a school in a brief', () => {
  assert.doesNotMatch(formatEventBrief(event), /^School:/m);
  assert.doesNotMatch(formatEventBrief({ ...event, campus: true }), /^School:/m);
});

test('school and city display once even if an organizer embeds both in a venue', () => {
  const campus = 'York University', municipality = 'Markham';
  assert.equal(eventPlace({ campus, municipality, venue: 'York University, Markham' }), 'York University, Markham');
  assert.equal(eventPlace({ campus, municipality, venue: 'Room 3' }), 'York University · Room 3 · Markham');
});
