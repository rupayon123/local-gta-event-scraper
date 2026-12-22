import assert from 'node:assert/strict';
import test from 'node:test';
import {
  formatSavedBrief, loadSaved, refreshSavedCopies, savedLinkResolver, toggleSaved,
} from '../site/event-tools.js';
import { calendarFile, csvFile, jsonFile } from '../site/saved-export.js';

const old = 'https://heritagetrust.on.ca/ewg/calendar/cinderella';
const corrected = 'https://www.heritagetrust.on.ca/ewg/calendar/cinderella';
const dead = 'https://example.org/removed';
const saved = {
  id: 'legacy', title: 'Cinderella', start: '2026-12-26', url: old,
  sourceUrl: dead, discoveryUrl: dead + '#tickets',
  opportunity: { type: 'community-events', status: 'review', actionUrl: dead },
  contacts: [{ name: 'Box office', email: 'box@example.org', url: dead + '#people' },
    { name: 'Closed desk', url: dead }, { name: 'Venue', url: old }],
};

test('saved Cinderella record repairs immediately and never borrows a different event date', () => {
  const resolve = savedLinkResolver();
  assert.equal(resolve(saved).url, corrected);
  const row = resolve(saved, { ...saved, id: 'later', url: 'https://example.org/other', start: '2027-01-01' });
  assert.equal(row.url, corrected);
  assert.equal(row.start, saved.start);
  assert.equal(row.contacts.at(-1).url, corrected);
  assert.equal(saved.url, old);
});

test('live details replace the cached record even when an announcement has disappeared', () => {
  const fresh = { id: saved.id, url: 'https://example.org/today', title: saved.title, start: saved.start };
  const row = savedLinkResolver()(saved, fresh);
  assert.equal(row.url, fresh.url);
  assert.equal(row.discoveryUrl, '');
  assert.equal(row.sourceUrl, '');
  assert.equal(row.opportunity, undefined);
  assert.deepEqual(row.contacts, []);
});

test('removed URLs are absent in saved briefs, CSV, JSON and calendar while the contact email survives', async () => {
  const resolve = savedLinkResolver({ [dead]: '' });
  const row = resolve(saved);
  assert.equal(row.contacts.length, 2);
  assert.equal(row.contacts[0].email, 'box@example.org');
  assert.equal(row.contacts[1].url, corrected);
  for (const text of [formatSavedBrief([row]), await csvFile([row]).text(), await jsonFile([row]).text(),
    (await calendarFile([row]).text()).replaceAll('\r\n ', '')]) {
    assert.ok(!text.includes(dead));
    assert.ok(!text.includes(old));
    assert.ok(text.includes(corrected));
    assert.ok(text.includes('box@example.org'));
  }
});

test('URL changes are scoped by query string and reject unsafe replacements or loops', () => {
  const resolve = savedLinkResolver({
    [dead]: 'javascript:alert(1)', [old]: corrected, [corrected]: old,
    [dead + '?a']: 'https://user:pass@example.org/hidden',
  });
  for (const url of [dead, old, corrected, dead + '?a']) assert.equal(resolve({ ...saved, url }).url, '');
  assert.equal(resolve({ ...saved, url: dead + '?b' }).url, dead + '?b');
});

test('corrected URLs persist in offline copies with their original save order', (t) => {
  const original = Object.getOwnPropertyDescriptor(globalThis, 'localStorage');
  const store = new Map();
  Object.defineProperty(globalThis, 'localStorage', {
    configurable: true, value: { getItem: key => store.get(key), setItem: (key, value) => store.set(key, value) },
  });
  t.after(() => {
    if (original) Object.defineProperty(globalThis, 'localStorage', original);
    else delete globalThis.localStorage;
  });
  toggleSaved(saved);
  toggleSaved({ ...saved, id: 'second', url: dead });
  refreshSavedCopies(savedLinkResolver({ [dead]: '' }));
  assert.deepEqual(loadSaved().map(row => [row.id, row.url]), [['legacy', corrected], ['second', '']]);
});
