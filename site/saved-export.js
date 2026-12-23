import { attendanceLabel } from './attendance.js';
import { ACTIONS, EVENT_FORMATS, eventFocusLabels } from './event-focus.js';
import {
  dateKey, eventPlace, formatEventBrief, publicContacts, safeWebUrl, scheduleLabel,
} from './event-tools.js';

const dayOnly = /^\d{4}-\d{2}-\d{2}$/;
const dayMs = 86400000;
const lineEnd = '\r\n';

function days(event) {
  const start = event.localStartDay || dateKey(event.start);
  const exclusive = dayOnly.test(event.end);
  const last = event.localEndDay || (exclusive
    ? new Date(Date.parse(event.end) - dayMs).toISOString().slice(0, 10)
    : dateKey(event.end));
  return { start, last: last > start ? last : start };
}

function actions(event) {
  return (event.opportunity?.actions || []).map(key => ACTIONS.get(key)).filter(Boolean).join(', ');
}

function category(event) {
  const name = event.category;
  if (!name || name === 'other') return '';
  return name.charAt(0).toUpperCase() + name.slice(1);
}

function admission(event) {
  return event.price === 'free' ? 'Free' : event.price === 'paid' ? 'Paid' : 'Price unlisted';
}

function access(event) {
  const value = event.accessibility;
  if (Array.isArray(value)) return value.join(', ');
  return value === true ? 'Organizer lists access details' : value || '';
}

// Excel can evaluate quoted CSV cells. Prefix formula-like values before quoting,
// including phone numbers beginning with "+" and formulas after whitespace.
function csvCell(value) {
  let text = String(value ?? '').replace(/\r\n?|\n/g, lineEnd);
  if (/^[\t\r\n]|^[\s\u0000-\u001f]*[=+\-@＝＋－＠]/u.test(text)) text = "'" + text;
  return '"' + text.replaceAll('"', '""') + '"';
}

export function csvFile(events) {
  const contacts = events.map(publicContacts);
  const count = contacts.reduce((n, row) => Math.max(n, row.length), 1);
  const header = [
    'Order', 'Event', 'Schedule (Toronto time)', 'Start date', 'Last date', 'Venue', 'Municipality',
    'Region', 'School', 'Category', 'Admission', 'Accessibility', 'Interests', 'Event website',
    'Organizer or source', 'Source website', 'Public announcement', 'Description', 'Opportunity',
    'Participation', 'Status', 'Details', 'Action', 'Action URL', 'Attendance', 'Attendance source',
  ];
  for (let i = 1; i <= count; i++) {
    for (const label of ['name', 'role', 'email', 'phone', 'URL']) header.push('Contact ' + i + ' ' + label);
  }
  const record = row => row.map(csvCell).join(',') + lineEnd;
  const contents = ['\uFEFF', record(header)];
  events.forEach((event, index) => {
    const { start, last } = days(event);
    const option = event.opportunity || {};
    const row = [
      index + 1, event.title, scheduleLabel(event), start, last, event.venue, event.municipality,
      event.region, event.campus, category(event), admission(event), access(event),
      eventFocusLabels(event).join(', '), safeWebUrl(event.url), event.sourceName || event.source,
      safeWebUrl(event.sourceUrl), safeWebUrl(event.discoveryUrl), event.description,
      EVENT_FORMATS.get(option.type), actions(event), option.status, option.detail,
      option.label || option.actionText, safeWebUrl(option.actionUrl), attendanceLabel(event), safeWebUrl(event.attendance?.sourceUrl),
    ];
    for (const contact of contacts[index]) {
      row.push(contact.name, contact.role, contact.email, contact.phone, contact.url);
    }
    while (row.length < header.length) row.push('');
    contents.push(record(row));
  });
  return new Blob(contents, { type: 'text/csv;charset=utf-8' });
}

export function jsonFile(events) {
  return new Blob([JSON.stringify(events, null, 2), '\n'], { type: 'application/json;charset=utf-8' });
}

function calendarText(value) {
  return String(value).replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f]/g, '')
    .replace(/[\\,;]/g, '\\$&').replace(/\r\n?|\n/g, '\\n');
}

// RFC 5545 uses UTF-8 octets, including the continuation space, not JS length.
function foldLine(line) {
  let folded = '';
  let length = 0;
  for (const char of line) {
    const code = char.codePointAt(0);
    const bytes = code <= 0x7f ? 1 : code <= 0x7ff ? 2 : code <= 0xffff ? 3 : 4;
    if (length + bytes > 75) {
      folded += lineEnd + ' ';
      length = 1;
    }
    folded += char;
    length += bytes;
  }
  return folded;
}

function utcStamp(value) {
  return new Date(value).toISOString().replace(/[-:]/g, '').replace(/\.\d{3}Z$/, 'Z');
}

export function calendarFile(events) {
  const now = new Date();
  const lines = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Local GTA & Ontario Event Hunter//Saved events//EN', 'CALSCALE:GREGORIAN'];
  for (const event of events) {
    lines.push('BEGIN:VEVENT', 'UID:' + calendarText(event.id) + '@local-gta-event-scraper.pages.dev',
      'DTSTAMP:' + utcStamp(now), 'SUMMARY:' + calendarText(event.title));
    if (event.allDay || dayOnly.test(event.start)) {
      const { start, last } = days(event);
      // Our displayed last day is inclusive, iCalendar DTEND is exclusive.
      const end = new Date(Date.parse(last) + dayMs).toISOString().slice(0, 10);
      lines.push('DTSTART;VALUE=DATE:' + start.replaceAll('-', ''), 'DTEND;VALUE=DATE:' + end.replaceAll('-', ''));
    } else {
      // The feed supplies Toronto's UTC offset, including daylight saving time.
      lines.push('DTSTART:' + utcStamp(event.start));
      if (Date.parse(event.end) > Date.parse(event.start)) lines.push('DTEND:' + utcStamp(event.end));
    }
    const place = eventPlace(event);
    const url = safeWebUrl(event.url) || safeWebUrl(event.sourceUrl);
    if (place) lines.push('LOCATION:' + calendarText(place));
    if (url) lines.push('URL:' + url);
    lines.push('DESCRIPTION:' + calendarText(formatEventBrief(event, now)), 'END:VEVENT');
  }
  lines.push('END:VCALENDAR');
  return new Blob([lines.map(foldLine).join(lineEnd), lineEnd], { type: 'text/calendar;charset=utf-8' });
}

const printStyles = [
  '@media print {',
  '@page { margin: 15mm 16mm; }',
  'html, body { color-scheme: light; margin: 0; padding: 0; background: white !important; }',
  'body > :not(#saved-print) { display: none !important; }',
  '#saved-print { display: block !important; overflow-wrap: anywhere; color: #151515; font: 10pt/1.42 Arial, sans-serif; }',
  '#saved-print h1 { margin: 0 0 3pt; font: bold 25pt/1.1 Arial, sans-serif; letter-spacing: -.04em; }',
  '#saved-print header { break-after: avoid; border-bottom: 1.5pt solid; padding-bottom: 10pt; }',
  '#saved-print article { break-inside: avoid; padding: 13pt 0; border-bottom: .5pt solid #b5b5b5; }',
  '#saved-print h2 { break-after: avoid; margin: 2pt 0 3pt; font: bold 15pt/1.25 Arial, sans-serif; letter-spacing: -.02em; }',
  '#saved-print p { margin: 3pt 0; orphans: 3; widows: 3; }',
  '#saved-print small { color: #474747; font-weight: bold; font-size: 9pt; }',
  '#saved-print a { color: #181818; text-decoration: underline; text-underline-offset: 2px; }',
  '#saved-print ul { padding: 0; margin: 6pt 0 0; list-style: none; }',
  '#saved-print li { padding: 3pt 0 3pt 9pt; border-left: 1.5pt solid #a0a0a0; break-inside: avoid; }',
  '}',
].join('\n');

function add(parent, tag, content) {
  const child = document.createElement(tag);
  child.textContent = content || '';
  parent.append(child);
  return child;
}

function printableEvent(parent, event, index) {
  const article = add(parent, 'article');
  const source = event.sourceName || event.source;
  add(article, 'small', [String(index + 1).padStart(2, '0'), event.region, admission(event)].filter(Boolean).join('   /   '));
  add(article, 'h2', event.title);
  add(article, 'strong', scheduleLabel(event));
  add(article, 'p', attendanceLabel(event));
  const place = eventPlace(event);
  if (place) add(article, 'p', place);
  const topics = [...new Set([category(event), ...eventFocusLabels(event)].filter(Boolean))];
  if (topics.length) add(article, 'p', topics.join(' · '));
  if (access(event)) add(article, 'p', 'Accessibility · ' + access(event));
  if (event.description) add(article, 'p', event.description);
  const option = event.opportunity;
  if (option) {
    const participation = [EVENT_FORMATS.get(option.type), actions(event), option.label || option.actionText];
    add(article, 'strong', participation.filter(Boolean).join(' · '));
    if (option.detail) add(article, 'p', option.detail);
  }
  const urls = new Set();
  function link(container, label, target) {
    const url = safeWebUrl(target);
    if (!url || urls.has(url)) return;
    urls.add(url);
    const line = add(container, 'p');
    add(line, 'b', label + '  ');
    add(line, 'a', url).href = url;
  }
  if (source) add(article, 'p', 'Source · ' + source);
  link(article, 'Event', event.url);
  link(article, 'Participation', option?.actionUrl);
  link(article, 'Source', event.sourceUrl);
  link(article, event.discoveryPlatform || 'Announcement', event.discoveryUrl);
  const people = publicContacts(event);
  if (!people.length) return;
  const list = add(article, 'ul');
  for (const person of people) {
    const entry = add(list, 'li');
    add(entry, 'b', [person.name, person.role].filter(Boolean).join(' · ') || 'Organizer contact');
    entry.append('  ' + [person.email, person.phone].filter(Boolean).join(' · '));
    link(entry, 'Contact', person.url);
  }
}

// Use the browser's own print dialog. No popups and no event data leaves this tab.
export function printPdf(events) {
  if (!events.length) throw new Error('Select at least one saved event.');
  document.getElementById('saved-print')?.remove();
  const report = document.createElement('section');
  report.id = 'saved-print';
  report.hidden = true;
  add(report, 'style', printStyles);
  const header = add(report, 'header');
  add(header, 'h1', 'Saved events');
  add(header, 'p', 'Local GTA & Ontario Event Hunter · ' + events.length + (events.length === 1 ? ' event' : ' events') + ' · Toronto time');
  events.forEach((event, index) => printableEvent(report, event, index));
  document.body.append(report);
  const cleanup = () => report.remove();
  window.addEventListener('afterprint', cleanup, { once: true });
  try {
    window.print();
  } catch (error) {
    window.removeEventListener('afterprint', cleanup);
    cleanup();
    throw error;
  }
}
