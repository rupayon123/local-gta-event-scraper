import { attendanceData, attendanceLabel } from './attendance.js';
import { ACTIONS, eventFocusLabels } from './event-focus.js';

export const savedStorageKey = 'gta-events:saved:v1';

const torontoZone = 'America/Toronto';
const dayPattern = /^\d{4}-\d{2}-\d{2}$/;
const dayMs = 86_400_000;
const dateKeyFormat = new Intl.DateTimeFormat('en-CA', { timeZone: torontoZone, year: 'numeric', month: '2-digit', day: '2-digit' });
const localDateFormat = new Intl.DateTimeFormat('en-CA', { timeZone: 'UTC', dateStyle: 'full' });
const localTimeFormat = new Intl.DateTimeFormat('en-CA', { timeZone: torontoZone, timeStyle: 'short' });
const opportunityStatus = {
  'organizer-invites': 'Organizer invites participation',
  review: 'Confirm participation with the organizer',
  'drive-through-visit': 'Verified drive-through visit',
};
const opportunityTypes = {
  'cultural-festivals': 'Cultural & religious festivals',
  'pet-shows': 'Pet shows & conventions',
  'drive-through': 'Drive-through experiences',
  halloween: 'Halloween events',
  'tech-accessibility': 'Tech & accessibility summits',
  'holiday-markets': 'Holiday markets',
  'public-expos': 'Expos & conventions',
  'community-events': 'Community events',
};
const categories = {
  arts: 'Arts & culture', community: 'Community', family: 'Family', food: 'Food & markets', learning: 'Learning',
  music: 'Music', outdoors: 'Outdoors', sports: 'Sports & recreation', seasonal: 'Seasonal', other: 'Other',
};
const admission = { free: 'Free', paid: 'Paid', unknown: 'Price unlisted' };

function oneLine(value, max) {
  return typeof value === 'string' ? value.replace(/[\s\u0000-\u001f\u007f]+/g, ' ').trim().slice(0, max) : '';
}

export function safeWebUrl(value) {
  if (typeof value !== 'string' || value.length > 2048) return '';
  try {
    const url = new URL(value);
    return /^https?:$/.test(url.protocol) && !url.username && !url.password ? url.href : '';
  } catch {
    return '';
  }
}

// Some saved records predate a corrected listing or outlive its calendar ID.
// Resolve exact URLs only. Matching by title could switch dates or organizers.
export function savedLinkResolver(updates) {
  const corrections = new Map([
    ['https://heritagetrust.on.ca/ewg/calendar/cinderella', 'https://www.heritagetrust.on.ca/ewg/calendar/cinderella'],
  ]);
  for (const [old, replacement] of Object.entries(updates || {})) {
    const key = safeWebUrl(old).split('#')[0];
    if (key) corrections.set(key, safeWebUrl(replacement));
  }
  function resolve(value) {
    let url = safeWebUrl(value);
    const seen = new Set();
    while (url) {
      const key = url.split('#')[0];
      if (!corrections.has(key)) return url;
      if (seen.has(key)) return '';
      seen.add(key);
      url = corrections.get(key);
      if (url.split('#')[0] === key) return url;
    }
    return '';
  }
  return (snapshot, current) => {
    const event = current?.id === snapshot.id ? current : snapshot;
    const row = {
      ...event,
      url: resolve(event.url),
      sourceUrl: resolve(event.sourceUrl),
      discoveryUrl: resolve(event.discoveryUrl),
      contacts: publicContacts(event).map(contact => ({ ...contact, url: resolve(contact.url) }))
        .filter(contact => contact.url || contact.email || contact.phone),
    };
    if (event.opportunity) {
      row.opportunity = { ...event.opportunity, actionUrl: resolve(event.opportunity.actionUrl) };
    }
    return row;
  };
}

export function validEmail(value) {
  return typeof value === 'string' && value.length <= 254 && /^[\w.!#$%&'*+\/=?^_`{|}~-]+@[\w-]+(?:\.[\w-]+)+$/i.test(value);
}

export function publicContacts(event) {
  if (!Array.isArray(event?.contacts)) return [];
  const contacts = event.contacts.slice(0, 12).map((entry) => {
    const email = oneLine(entry?.email, 254);
    return {
      name: oneLine(entry?.name, 180),
      role: oneLine(entry?.role, 150),
      email: validEmail(email) ? email : '',
      phone: oneLine(entry?.phone, 60),
      url: safeWebUrl(entry?.url),
    };
  });
  return contacts.filter(({ email, phone, url }) => email || phone || url);
}

// Convert a single published line into a dial link. Never concatenate alternate numbers.
export function contactPhoneUrl(value) {
  const parts = /^([+]?\d[\d. ()-]*|\(\d{3}\)[\d. -]+?)(?:\s*(?:ext\.?|x|#)\s*(\d{1,10}))?$/i.exec(value);
  if (!parts) return '';
  const digits = parts[1].replace(/\D/g, '');
  let number;
  if (parts[1].startsWith('+') && /^[1-9]\d{6,14}$/.test(digits)) number = '+' + digits;
  else if (/^1?\d{10}$/.test(digits)) number = '+1' + digits.slice(-10);
  else return '';
  return 'tel:' + number + (parts[2] ? ';ext=' + parts[2] : '');
}

function contactLabel(index, count) {
  if (!index) return 'Primary';
  return count > 2 ? 'Backup ' + index : 'Backup';
}

function contactField(parent, text, href = '', className = '') {
  const element = document.createElement(href ? 'a' : 'span');
  element.textContent = text;
  if (className) element.className = className;
  if (href) element.href = href;
  if (href.startsWith('http')) {
    element.target = '_blank';
    element.rel = 'noopener noreferrer';
  }
  parent.append(element);
  return element;
}

// Both the calendar and the directory show the same published order and provenance.
export function contactPanel(event) {
  const contacts = publicContacts(event);
  const panel = document.createElement('details');
  const summary = document.createElement('summary');
  panel.className = 'verified-contacts';
  summary.textContent = contacts.length > 1
    ? 'Contacts · ' + (contacts.length - 1) + (contacts.length === 2 ? ' backup' : ' backups')
    : 'Contact details';
  panel.append(summary);
  const list = document.createElement('div');
  list.className = 'contact-list';
  panel.append(list);
  if (!contacts.length) {
    contactField(list, 'No public contact listed.', '', 'contact-note');
    const link = safeWebUrl(event.opportunity?.actionUrl) || safeWebUrl(event.url) || safeWebUrl(event.sourceUrl);
    if (link) contactField(list, 'Check the listing ↗', link);
    return panel;
  }
  for (const [index, { name, role, email, phone, url }] of contacts.entries()) {
    const row = document.createElement('div');
    row.className = 'contact-entry';
    contactField(row, contactLabel(index, contacts.length), '', 'contact-rank');
    contactField(row, name || role || 'Name unlisted', '', 'contact-name');
    if (name && role && role !== name) contactField(row, role, '', 'contact-note');
    if (email) contactField(row, email, 'mailto:' + encodeURIComponent(email).replace('%40', '@'));
    if (phone) contactField(row, phone, contactPhoneUrl(phone));
    if (!phone || !email) {
      const missing = email ? 'Phone unlisted' : phone ? 'Email unlisted' : 'Email and phone unlisted';
      contactField(row, missing, '', 'contact-note');
    }
    if (url) {
      const link = contactField(row, 'Contact source ↗', url, 'contact-source');
      link.setAttribute('aria-label', 'Contact source for ' + (name || role || event.title));
    }
    list.append(row);
  }
  if (contacts.length === 1) contactField(list, 'No backup contact listed.', '', 'contact-note');
  return panel;
}

function cleanFeature(value) {
  if (Array.isArray(value)) return value.map((item) => oneLine(item, 150)).filter(Boolean).slice(0, 15);
  return oneLine(value, 180) || (value === true);
}

function normalOpportunity(value) {
  if (!value || !Object.hasOwn(opportunityTypes, value.type) || !Object.hasOwn(opportunityStatus, value.status)) return null;
  return {
    type: value.type,
    status: value.status,
    actions: Array.isArray(value.actions) ? [...new Set(value.actions.filter(key => ACTIONS.has(key)))] : [],
    label: oneLine(value.actionText || value.label, 160),
    detail: oneLine(value.detail, 800),
    actionUrl: safeWebUrl(value.actionUrl),
  };
}

export function dateKey(value) {
  if (typeof value === 'string' && dayPattern.test(value)) {
    const date = new Date(`${value}T00:00:00Z`);
    return Number.isFinite(date.getTime()) && date.toISOString().slice(0, 10) === value ? value : '';
  }
  const date = value instanceof Date ? value : new Date(value || '');
  if (!Number.isFinite(date.getTime())) return '';
  const parts = Object.fromEntries(dateKeyFormat.formatToParts(date).map(({ type, value }) => [type, value]));
  return `${parts.year}-${parts.month}-${parts.day}`;
}

function dayDate(key) {
  return new Date(`${key}T00:00:00Z`);
}

function eventDates(event) {
  const first = dateKey(event.localStartDay || event.firstDay || event.start);
  const explicitLast = dateKey(event.localEndDay || event.lastDay);
  const end = dateKey(event.end);
  const exclusive = dayPattern.test(event.end) && !explicitLast;
  const inclusive = exclusive && end ? new Date(dayDate(end).getTime() - dayMs).toISOString().slice(0, 10) : end;
  const last = explicitLast || inclusive || first;
  return { first, last: last < first ? first : last };
}

function tidySnapshot(event) {
  const id = oneLine(event?.id, 180);
  const title = oneLine(event?.title, 380);
  const start = oneLine(event?.start, 50);
  if (!id || !title || !dateKey(start)) return null;
  const { first, last } = eventDates(event);
  return {
    id, title, start,
    attendance: attendanceData(event),
    end: dateKey(event.end) ? oneLine(event.end, 50) : '',
    localStartDay: first,
    localEndDay: last,
    allDay: event.allDay === true || dayPattern.test(start),
    campus: oneLine(event.campus, 150),
    venue: oneLine(event.venue, 250),
    municipality: oneLine(event.municipality, 130),
    region: oneLine(event.region, 130),
    category: Object.hasOwn(categories, event.category) ? event.category : 'other',
    price: Object.hasOwn(admission, event.price) ? event.price : 'unknown',
    accessibility: cleanFeature(event.accessibility),
    seasonal: cleanFeature(event.seasonal),
    audiences: Array.isArray(event.audiences) ? event.audiences.slice(0, 5).map((tag) => oneLine(tag, 40)) : [],
    winterHoliday: event.winterHoliday === true,
    interests: Array.isArray(event.interests) ? event.interests.slice(0, 16).map((tag) => oneLine(tag, 40)) : [],
    description: oneLine(event.description, 1000),
    source: oneLine(event.sourceName || event.source, 180),
    sourceUrl: safeWebUrl(event.sourceUrl),
    discoveryUrl: safeWebUrl(event.discoveryUrl),
    discoveryPlatform: oneLine(event.discoveryPlatform, 30),
    url: safeWebUrl(event.url),
    opportunity: normalOpportunity(event.opportunity),
    contacts: publicContacts(event),
  };
}

export function loadSaved() {
  const raw = localStorage.getItem(savedStorageKey);
  if (!raw) return [];
  let items;
  try { items = JSON.parse(raw); } catch { return []; }
  return Array.isArray(items) ? items.map(tidySnapshot).filter(Boolean) : [];
}

export function savedIds() {
  try { return new Set(loadSaved().map(({ id }) => id)); } catch { return new Set(); }
}

function writeSaved(events) {
  if (events.length) localStorage.setItem(savedStorageKey, JSON.stringify(events));
  else localStorage.removeItem(savedStorageKey);
}

// Retain the corrections for later offline exports without reordering the list.
export function refreshSavedCopies(resolve) {
  const previous = loadSaved();
  const updated = previous.map(item => tidySnapshot(resolve(item)) || item);
  if (JSON.stringify(previous) !== JSON.stringify(updated)) writeSaved(updated);
}

export function toggleSaved(event) {
  const snapshot = tidySnapshot(event);
  if (!snapshot) throw new Error('The event is missing a title, date or ID.');
  const events = loadSaved();
  const remaining = events.filter(({ id }) => id !== snapshot.id);
  const added = events.length === remaining.length;
  writeSaved(added ? [...remaining, snapshot] : remaining);
  return added;
}

export function removeSaved(eventId) {
  writeSaved(loadSaved().filter(({ id }) => id !== eventId));
}

export function scheduleLabel(event) {
  const { first, last } = eventDates(event);
  if (!first) return 'Date unlisted';
  const firstDate = localDateFormat.format(dayDate(first));
  const lastDate = last !== first ? localDateFormat.format(dayDate(last)) : '';
  if (event.allDay || dayPattern.test(event.start)) return lastDate ? `${firstDate} to ${lastDate}` : firstDate;
  const start = new Date(event.start);
  if (!Number.isFinite(start.getTime())) return firstDate;
  const startTime = localTimeFormat.format(start);
  const end = event.end ? new Date(event.end) : null;
  if (!Number.isFinite(end?.getTime()) || dayPattern.test(event.end)) return `${firstDate}, ${startTime}`;
  const endTime = localTimeFormat.format(end);
  return lastDate ? `${firstDate}, ${startTime} to ${lastDate}, ${endTime}` : `${firstDate}, ${startTime} to ${endTime}`;
}

export function leadTimeLabel(event, now = new Date()) {
  const { first, last } = eventDates(event);
  const today = dateKey(now);
  if (!first || !today) return '';
  const days = Math.round((dayDate(first) - dayDate(today)) / dayMs);
  const ended = event.allDay ? false : Date.parse(event.end || event.start) < now.getTime();
  if (last < today || (last === today && ended)) return 'Past event';
  if (days < 0) return 'Underway';
  if (days === 0) return 'Today';
  if (days === 1) return 'Starts tomorrow';
  if (days % 7 === 0) return `Starts in ${days / 7} ${days === 7 ? 'week' : 'weeks'}`;
  return `Starts in ${days} days`;
}

function featureLabel(value, confirmedText) {
  if (value === true) return confirmedText;
  return Array.isArray(value) ? value.join(', ') : value;
}

export function formatEventBrief(event, now = new Date()) {
  const row = tidySnapshot(event);
  if (!row) return '';
  const { opportunity, contacts } = row;
  const access = featureLabel(row.accessibility, 'Organizer mentions accessibility');
  const season = row.winterHoliday ? 'Winter holidays' : featureLabel(row.seasonal, 'Seasonal event');
  const interests = eventFocusLabels(row).filter((label) => label !== season);
  const location = [...new Set([row.venue, row.municipality, row.region].filter(Boolean))].join(', ');
  const contactLines = contacts.map(({ name, role, email, phone, url }) => [
    [name, role].filter(Boolean).join(' — ') || 'Name unlisted', email || 'Email unlisted', phone || 'Phone unlisted', url,
  ].filter(Boolean).join(' | '));
  return [
    row.title,
    `When (Toronto time): ${scheduleLabel(row)}`,
    `Lead time: ${leadTimeLabel(row, now)}`,
    row.campus && `School: ${row.campus}`,
    `Where: ${location || 'Venue unlisted'}`,
    row.attendance ? 'Attendance: ' + attendanceLabel(row) : 'Attendance not published',
    row.attendance?.sourceUrl && 'Attendance source: ' + row.attendance.sourceUrl,
    `Category: ${categories[row.category]}`,
    `Admission: ${admission[row.price]}`,
    `Accessibility: ${access || 'Details unlisted. Check with the organizer.'}`,
    interests.length && 'Interests: ' + interests.join(', '),
    season && `Season: ${season}`,
    row.source && `Organizer or source: ${row.source}`,
    row.description && `Event details: ${row.description}`,
    row.url && `Event website: ${row.url}`,
    row.sourceUrl && row.sourceUrl !== row.url && `Source website: ${row.sourceUrl}`,
    row.discoveryUrl && row.discoveryUrl !== row.url && row.discoveryUrl !== row.sourceUrl
      && `Public announcement (${row.discoveryPlatform}): ${row.discoveryUrl}`,
    opportunity && `Opportunity: ${opportunityTypes[opportunity.type]} — ${opportunityStatus[opportunity.status]}`,
    opportunity?.actions.length && 'Participation: ' + opportunity.actions.map(key => ACTIONS.get(key)).join(', '),
    opportunity?.detail && `Participation details: ${opportunity.detail}`,
    opportunity?.actionUrl && `Organizer action link${opportunity.label ? ` (${opportunity.label})` : ''}: ${opportunity.actionUrl}`,
    'Public contacts:',
    ...contactLines.map((contact, index) => `- ${contactLabel(index, contactLines.length)} · ${contact}`),
    !contactLines.length && (row.url ? '- No public contact listed. Check the event website.' : '- No public contact listed.'),
    contactLines.length === 1 && '- No backup contact listed.',
    opportunity?.status === 'organizer-invites' && 'Confirm current availability and eligibility before applying.',
  ].filter(Boolean).join('\n');
}

export function formatSavedBrief(events, now = new Date()) {
  const sections = events.map((event) => formatEventBrief(event, now)).filter(Boolean);
  return ['Local GTA & Ontario Event Hunter · Saved event briefs', ...sections].join('\n\n');
}

export async function copyText(text) {
  if (!text) throw new Error('There is no event brief to copy.');
  if (navigator.clipboard?.writeText) {
    try { await navigator.clipboard.writeText(text); return; } catch { /* Try the browser’s selection fallback. */ }
  }
  const active = document.activeElement;
  const field = document.createElement('textarea');
  field.value = text;
  field.setAttribute('readonly', '');
  field.style.cssText = 'position:fixed;inset:0 auto auto -9999px;font-size:16px;';
  document.body.append(field);
  field.focus();
  field.select();
  field.setSelectionRange(0, field.value.length);
  let copied;
  try { copied = document.execCommand('copy'); } finally {
    field.remove();
    active?.focus();
  }
  if (!copied) throw new Error('The browser could not copy the brief.');
}

export function copyEvent(event) {
  return copyText(formatEventBrief(event));
}

// Organizer feeds often repeat the school or city in the venue itself.
export function eventPlace(event) {
  const venue = oneLine(event.venue, 250);
  const parts = venue.split(/[,·]/).map(part => part.trim().toLowerCase());
  const distinct = value => value && !parts.includes(value.toLowerCase());
  const school = distinct(event.campus) ? event.campus : '';
  const city = event.municipality || event.region;
  return [...new Set([school, venue, distinct(city) ? city : ''].filter(Boolean))].join(' · ');
}
