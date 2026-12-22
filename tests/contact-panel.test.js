import test from 'node:test';
import assert from 'node:assert/strict';
import { contactPhoneUrl, formatEventBrief, publicContacts } from '../site/event-tools.js';

test('tap to call links preserve extensions and reject ambiguous numbers', () => {
  assert.equal(contactPhoneUrl('(416) 555-0151'), 'tel:+14165550151');
  assert.equal(contactPhoneUrl('905-555-0143 ext. 3982'), 'tel:+19055550143;ext=3982');
  assert.equal(contactPhoneUrl('+1 519 555 0133 x 33'), 'tel:+15195550133;ext=33');
  assert.equal(contactPhoneUrl('+44 20 7946 0958'), 'tel:+442079460958');
  assert.equal(contactPhoneUrl('416-555-0151 / 416-555-0122'), '');
  assert.equal(contactPhoneUrl('416-555-0151?wrong'), '');
});

test('brief identifies primary and backup contacts with public details and gaps', () => {
  const data = { title: 'Winter market', id: 'market', start: '2027-01-07', contacts: [
    {name: 'Events team', role: 'Vendors', email: 'team@example.org', url: 'https://example.org/vendors'},
    {name: 'Town hall', role: 'Reception', phone: '416-555-0151', url: 'https://example.org/office'},
    {name: 'Bad record', email: 'wrong', url: 'javascript:alert(1)'},
  ] };
  assert.equal(publicContacts(data).length, 2);
  const brief = formatEventBrief(data);
  assert.match(brief, /Primary · Events team — Vendors .*team@example.org.*Phone unlisted.*example.org\/vendors/);
  assert.match(brief, /Backup · Town hall — Reception .*Email unlisted.*416-555-0151.*example.org\/office/);
  assert.doesNotMatch(brief, /Bad record|No backup contact/);
  assert.match(formatEventBrief({...data, contacts: data.contacts.slice(0, 1)}), /No backup contact listed/);
  assert.match(formatEventBrief({...data, contacts: []}), /No public contact listed/);
});
