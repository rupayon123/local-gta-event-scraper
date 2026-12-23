// Keep the evidence type with the number, even in a narrow calendar cell.
// Missing figures (and hidden RSVP lists) must never look like empty events.
const types = new Set(['expected', 'registered', 'rsvp', 'capacity', 'venue', 'historical', 'typical', 'average', 'appointment']);
const fmt = new Intl.NumberFormat('en-CA');
const valid = n => Number.isSafeInteger(n) && n > 0 && n <= 100000000;
const unavailable = 'Attendance not published';

export function attendanceData(event) {
  const value = event?.attendance;
  if (!value || !types.has(value.kind) || !valid(value.count)) return null;
  const info = {kind: value.kind, count: value.count};
  if (valid(value.upper) && value.upper > value.count) info.upper = value.upper;
  if (Number.isInteger(value.year) && value.year >= 2000 && value.year <= 2100) info.year = value.year;
  if (['average','historical'].includes(info.kind) && !info.year) return null;
  for (const flag of ['atLeast','approximate','wholeEvent','perDate','visits']) if (value[flag] === true) info[flag] = true;
  for (const key of ['label','group','note']) {
    if (typeof value[key] === 'string') info[key] = value[key].replace(/[\u0000-\u001F\u007F]/g, ' ').trim().slice(0, key==='note' ? 280 : 130);
  }
  if (typeof value.sourceUrl==='string' && value.sourceUrl.length <= 2048) {
    try {
      const url = new URL(value.sourceUrl);
      if (['https:', 'http:'].includes(url.protocol) && !url.username && !url.password) info.sourceUrl = url.href;
    } catch { /* The figure can stand without a malformed external link. */ }
  }
  return info;
}

function numberText(info, compact) {
  const n = fmt.format(info.count);
  if (info.upper) return n + '–' + fmt.format(info.upper);
  if (info.atLeast) return n + '+';
  if (info.approximate) return (compact ? '≈' : 'About ') + n;
  return n;
}

export function attendanceLabel(event) {
  const info = attendanceData(event);
  if (!info) return unavailable;
  if (info.label) return info.label;
  const n = numberText(info, false);
  const scope = info.wholeEvent ? ' · full event' : '';
  return ({
    expected: n + ' expected' + scope,
    registered: n + ' registered',
    rsvp: n + (n === '1' ? ' RSVP' : ' RSVPs'),
    capacity: 'Capacity · ' + n,
    venue: 'Venue seats · ' + n,
    appointment: '1 person per appointment',
    historical: n + (info.visits ? ' visits in ' : ' attended in ') + info.year + scope,
    typical: n + ' typical turnout' + (info.perDate ? ' per date' : scope),
    average: info.year + ' ' + (info.group || 'library') + ' avg. · ' + n + ' per session',
  })[info.kind];
}

export function attendanceShort(event) {
  const info = attendanceData(event);
  if (!info) return '—';
  const suffix = {
    expected: 'exp.', registered: 'reg.', rsvp: 'RSVP', capacity: 'cap.', venue: 'seats',
    historical: (info.visits ? 'visits ' : 'in ') + info.year, typical: 'typical', average: 'avg.', appointment: 'per appt.',
  }[info.kind];
  return numberText(info, true) + ' ' + suffix + (info.perDate ? ' per date' : info.wholeEvent ? ' total' : '');
}

export function attendanceLine(event) {
  const data = attendanceData(event);
  const row = document.createElement('p');
  row.className = 'event-attendance';
  row.dataset.kind = data?.kind || 'unknown';
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  const path = document.createElementNS(svg.namespaceURI, 'path');
  svg.setAttribute('viewBox','0 0 24 24');
  svg.setAttribute('aria-hidden','true');
  svg.setAttribute('width','17');
  svg.setAttribute('height','17');
  path.setAttribute('d','M2 20v-2c0-2.5 2-4.5 4.5-4.5h5C14 13.5 16 15.5 16 18v2M12.5 7A3.5 3.5 0 1 1 5.5 7a3.5 3.5 0 1 1 7 0ZM16 4a3.5 3.5 0 0 1 0 6.7m2 3a5 5 0 0 1 4 4.8V20');
  svg.append(path);
  const label = document.createElement('span');
  label.textContent = attendanceLabel(event);
  row.append(svg, label);
  if (data?.note) row.title = data.note;
  if (data?.sourceUrl) {
    const link = document.createElement('a');
    link.href = data.sourceUrl;
    link.rel = 'noopener noreferrer';
    link.textContent = 'Source';
    link.setAttribute('aria-label', 'Source for ' + label.textContent + ' · ' + event.title);
    row.append(link);
  }
  return row;
}
