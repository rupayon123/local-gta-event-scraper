import { pageSizes, defaultSize, pageBounds } from './pagination.js';
import { dailyHighlights, previewFirst } from './calendar-highlights.js';
import { attendanceLabel, attendanceShort, attendanceLine } from './attendance.js';
import { durations, eventDuration } from './calendar-duration.js';
import { matchesCampus, populateCampuses, matchesRegion } from './campus.js';
import { focusControls } from './focus-controls.js';
import { FOCUS_LABELS, eventFocusLabels, matchesFocus, extraKeywords, matchesOpportunity } from './event-focus.js';
import { contactPanel, copyEvent, dateKey, eventPlace, safeWebUrl, loadSaved, savedIds, savedLinkResolver, savedStorageKey, scheduleLabel, toggleSaved } from './event-tools.js';
import { eventTypeBadge } from './event-type-icons.js';
import { enhanceOpportunityTypes, selectedOpportunityTypes } from './opportunity-types.js';

const dayMs = 86400000;
const today = dateKey(new Date());
const firstMonth = today.slice(0, 7);
const monthLabel = new Intl.DateTimeFormat('en-CA', { month: 'long', year: 'numeric', timeZone: 'UTC' });
const shortMonthLabel = new Intl.DateTimeFormat('en-CA', { month: 'short', year: 'numeric', timeZone: 'UTC' });
const compactMonth = window.matchMedia('(max-width: 375px)');
const dayLabel = new Intl.DateTimeFormat('en-CA', { dateStyle: 'full', timeZone: 'UTC' });
const rangeLabel = new Intl.DateTimeFormat('en-CA', { month: 'short', day: 'numeric', timeZone: 'UTC' });
const dateOffsets = { today: 0, week: 6, 'two-weeks': 13, 'four-weeks': 27, month: 29 };
const dateOnly = /^\d{4}-\d{2}-\d{2}$/;
const weeks = [
  ['Sun', 'Sunday'], ['Mon', 'Monday'], ['Tue', 'Tuesday'], ['Wed', 'Wednesday'],
  ['Thu', 'Thursday'], ['Fri', 'Friday'], ['Sat', 'Saturday'],
];
const interests = focusControls(document.querySelector('.event-focus'));
const el = (id) => document.getElementById(id);
const tools = el('calendar-tools');
const monthsRoot = el('calendar-months');
const monthSelect = el('calendar-month');
const region = el('calendar-region');
const opportunityOnly = el('calendar-opportunities');
const savedOnly = el('calendar-saved');
const filterPanel = el('calendar-filter-panel');
const filterForm = el('calendar-filter-form');
const filterSummary = filterPanel.querySelector('summary');
const filterCount = el('calendar-filter-count');
const filterTray = el('calendar-filter-tray');
const filterChips = el('calendar-chips');
const expandChips = el('calendar-expand-chips');
const firstMatch = el('calendar-first-match');
const filterShortcut = el('calendar-filter-shortcut');
const query = el('calendar-query');
const dateRange = el('calendar-date-range');
const category = el('calendar-category');
const opportunityType = el('calendar-opportunity-type');
const syncTypes = enhanceOpportunityTypes(opportunityType);
const price = el('calendar-price');
const campus = el('calendar-campus');
populateCampuses(campus);
const accessibility = el('calendar-accessibility');
const seasonal = el('calendar-seasonal');
const lead = el('calendar-lead');
const leadUnit = el('calendar-lead-unit');
const clear = el('calendar-clear');
const selects = [dateRange, category, price, region, campus];
const social = el('calendar-social');
const checkboxes = [accessibility, seasonal, social];
const alertLink = el('calendar-alerts-link');
const exploreLink = el('calendar-explore-link');
const previous = el('calendar-prev');
const next = el('calendar-next');
const status = el('calendar-status');
const retry = el('calendar-retry');
const dialog = el('calendar-day');
const dayList = el('calendar-day-list');
const dayOptions = el('calendar-day-options');
const dayStepper = el('calendar-day-stepper');
const daySize = el('calendar-day-size');
const dayPage = el('calendar-day-page');
const dayPrev = el('calendar-day-prev');
const dayNext = el('calendar-day-next');
for (const size of pageSizes) daySize.add(new Option(String(size), String(size)));
daySize.value = String(defaultSize);
const dayButtons = new Map();

let events = [];
let byId = new Map();
let resolveSaved = savedLinkResolver();
let savedUnavailable = false;
let savedTotal = 0;
let months = [firstMonth];
let dayIndex = new Map();
let focusDay = today;
let showPastWeeks = false;
let dialogEntries = [];
let dialogOrigin = null;
let scrollPending = false;
let searchTimer;

function utcDate(day) {
  return new Date(`${day}T00:00:00Z`);
}

function toKey(date) {
  return date.toISOString().slice(0, 10);
}

function dateShift(day, amount) {
  return toKey(new Date(utcDate(day).getTime() + amount * dayMs));
}

function node(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

function daysInMonth(month) {
  const end = utcDate(`${month}-01`);
  end.setUTCMonth(end.getUTCMonth() + 1, 0);
  return end.getUTCDate();
}

function monthRange(lastDay) {
  const result = [];
  const date = utcDate(`${firstMonth}-01`);
  while (result.length < 13) {
    const month = toKey(date).slice(0, 7);
    result.push(month);
    if (month >= lastDay.slice(0, 7)) break;
    date.setUTCMonth(date.getUTCMonth() + 1);
  }
  return result;
}

function words(value) {
  return Array.isArray(value) ? value.filter((word) => typeof word === 'string')
    : typeof value === 'string' ? [value] : [];
}

function normalize(value) {
  return value.normalize('NFKD').replace(/\p{M}/gu, '').toLocaleLowerCase('en-CA');
}

function readEvent(event) {
  if (!event || typeof event.title !== 'string' || !event.title.trim()) return null;
  const first = dateKey(event.localStartDay || event.start);
  if (!first) return null;
  const explicitLast = dateKey(event.localEndDay);
  const end = dateKey(event.end);
  const fallbackLast = end && dateOnly.test(event.end) ? dateShift(end, -1) : end;
  const last = explicitLast || fallbackLast || first;
  const eventCategory = String(event.category || 'other').toLowerCase();
  const verifiedAccess = event.accessibility === true || words(event.accessibility).some((label) => label.trim());
  const verifiedSeasonal = event.seasonal === true || words(event.seasonal).some((label) => label.trim()) || eventCategory === 'seasonal';
  const searchText = normalize([
    event.title, event.description, event.venue, event.municipality, event.region, eventCategory,
    event.sourceName || event.source, event.opportunity?.label, String(event.opportunity?.type || '').replaceAll('-', ' '),
    event.audienceKeywords, extraKeywords(event), ...words(event.audiences), ...words(event.accessibility), ...words(event.seasonal),
  ].filter(Boolean).join(' '));
  return { event, first, last: last >= first ? last : first, eventCategory, verifiedAccess, verifiedSeasonal, searchText };
}

function calendarWindow() {
  const offset = dateOffsets[dateRange.value];
  if (Number.isInteger(offset)) return [today, dateShift(today, offset)];
  if (dateRange.value === 'weekend') {
    const weekday = utcDate(today).getUTCDay();
    if (!weekday) return [today, today];
    return [dateShift(today, 6 - weekday), dateShift(today, 7 - weekday)];
  }
  const lastMonth = months.at(-1);
  return [`${firstMonth}-01`, `${lastMonth}-${daysInMonth(lastMonth)}`];
}

function leadAmount() {
  const maximum = leadUnit.value === 'weeks' ? 52 : 365;
  return Math.max(0, Math.min(maximum, Math.trunc(lead.valueAsNumber || 0)));
}

function calendarEntries() {
  if (!savedOnly.checked) return events;
  // Keep private selections in this browser, using current dates when available.
  let snapshots;
  try {
    snapshots = loadSaved();
    savedUnavailable = false;
  } catch {
    savedUnavailable = true;
    return [];
  }
  const rows = new Map();
  for (const snapshot of snapshots) {
    const local = !byId.has(snapshot.id);
    const entry = local ? readEvent(resolveSaved(snapshot)) : byId.get(snapshot.id);
    if (entry && entry.last >= today) rows.set(snapshot.id, local ? { ...entry, local: true } : entry);
  }
  return Array.from(rows.values());
}

function rebuildIndex() {
  dayIndex = new Map();
  const entries = calendarEntries();
  savedTotal = savedOnly.checked ? entries.length : 0;
  const horizon = entries.reduce((day, entry) => entry.last > day ? entry.last : day, today);
  const range = monthRange(horizon);
  if (range.at(-1) !== months.at(-1) || !monthSelect.options.length) {
    const active = monthSelect.value;
    months = range;
    monthSelect.replaceChildren(...months.map((month) => new Option('', month)));
    updateMonthLabels();
    setActiveMonth(months.includes(active) ? active : firstMonth);
  }
  const [first, last] = calendarWindow();
  const planningDays = leadAmount() * (leadUnit.value === 'weeks' ? 7 : 1);
  const earliest = planningDays ? dateShift(today, planningDays) : '';
  const terms = normalize(query.value.trim()).split(/\s+/).filter(Boolean);
  const types = selectedOpportunityTypes(opportunityType);
  const focus = interests.selected();
  const selected = entries.filter((entry) => {
    const { event, eventCategory, verifiedAccess, verifiedSeasonal, searchText } = entry;
    const admission = event.price === 'free' || event.price === 'paid' ? event.price : 'unknown';
    return entry.last >= first && entry.first <= last && (!earliest || entry.first >= earliest)
      && matchesFocus(event, focus)
      && matchesCampus(event, campus.value)
      && matchesRegion(event, region.value)
      && (!opportunityOnly.checked || matchesOpportunity(event.opportunity, types))
      && (category.disabled || !category.value || eventCategory === category.value)
      && (price.value === 'all' || price.value === admission)
      && (!accessibility.checked || verifiedAccess)
      && (!seasonal.checked || verifiedSeasonal)
      && (!social.checked || event.discoveryPlatform)
      && terms.every((term) => searchText.includes(term));
  });
  for (const entry of selected) {
    const { first: starts, last: ends } = entry;
    const start = starts > first ? starts : first;
    const finish = ends < last ? ends : last;
    for (let day = start; day <= finish; day = dateShift(day, 1)) {
      if (!dayIndex.has(day)) dayIndex.set(day, []);
      dayIndex.get(day).push(entry);
    }
  }

  for (const [day, entries] of dayIndex) {
    entries.sort((a, b) =>
      Number(b.first === day) - Number(a.first === day)
      || Number(Boolean(b.event.opportunity)) - Number(Boolean(a.event.opportunity))
      || String(a.event.start).localeCompare(String(b.event.start))
      || a.event.title.localeCompare(b.event.title));
  }
  return selected.length;
}

function describeHighlight({event}) {
  return event.title + ' · ' + attendanceLabel(event);
}

// Keep attendance outside the two-line title clamp so long names cannot hide it.
function makeHighlight(entry, agenda = false) {
  const {event} = entry;
  const item = node('span', agenda ? 'calendar-agenda-item' : 'calendar-preview-item');
  item.title = describeHighlight(entry);
  item.setAttribute('aria-hidden', 'true');
  const title = node('span', agenda ? 'calendar-agenda-title' : 'calendar-date-preview', event.title);
  if (!agenda && event.opportunity) title.classList.add('calendar-opportunity');
  item.append(title);
  const size = attendanceShort(event);
  if (size && size !== '—') {
    item.append(node('span', 'calendar-preview-attendance', agenda ? attendanceLabel(event) : size));
  }
  return item;
}

function makeDate(day, highlights) {
  const entries = dayIndex.get(day) || [];
  const multiDayCount = entries.filter(({ first, last }) => first !== last).length;
  const button = node('button', 'calendar-date');
  button.type = 'button';
  button.dataset.date = day;
  button.tabIndex = day === focusDay ? 0 : -1;
  button.setAttribute('aria-haspopup', 'dialog');
  const rangeCount = multiDayCount ? `, ${multiDayCount} multi-day` : '';
  button.setAttribute('aria-label', `${dayLabel.format(utcDate(day))}, ${entries.length} ${entries.length === 1 ? 'event' : 'events'}${rangeCount}`);
  if (day === today) button.setAttribute('aria-current', 'date');
  const top = node('span', 'calendar-date-top');
  top.setAttribute('aria-hidden', 'true');
  top.append(node('span', 'calendar-date-number', String(Number(day.slice(-2)))));
  if (entries.length) top.append(node('span', 'calendar-count', String(entries.length)));
  button.append(top);
  if (highlights.length) button.setAttribute('aria-description', highlights.map(describeHighlight).join(', '));
  for (const entry of highlights) button.append(makeHighlight(entry));
  if (entries.length > highlights.length && highlights.length) {
    const label = node('span', 'calendar-show-day', 'View all ' + entries.length + ' ›');
    label.setAttribute('aria-hidden', 'true');
    button.append(label);
  }
  dayButtons.set(day, button);
  return button;
}

// Narrow screens keep all seven columns for date and duration alignment.
// List the same daily titles at the full width of the week so they stay readable.
function makeAgenda(dates, highlights) {
  const row = node('div', 'calendar-agenda');
  row.setAttribute('role', 'row');
  const list = node('div', 'calendar-agenda-days');
  list.setAttribute('role', 'gridcell');
  list.setAttribute('aria-colspan', '7');
  for (const day of dates) {
    const picks = highlights.get(day);
    if (!picks?.length) continue;
    const total = dayIndex.get(day).length;
    const button = node('button', 'calendar-agenda-day');
    button.type = 'button';
    button.dataset.day = day;
    button.setAttribute('aria-haspopup', 'dialog');
    const stamp = node('span', 'calendar-agenda-stamp');
    stamp.append(node('span', '', weeks[utcDate(day).getUTCDay()][0]),
      node('strong', '', String(Number(day.slice(-2)))));
    const names = node('span', 'calendar-agenda-names');
    const shown = picks.slice(0, 2);
    for (const entry of shown) names.append(makeHighlight(entry, true));
    const action = node('span', 'calendar-agenda-action', total > shown.length ? 'All ' + total : 'View');
    action.setAttribute('aria-hidden', 'true');
    button.setAttribute('aria-label', [dayLabel.format(utcDate(day)), ...shown.map(describeHighlight),
      'View ' + total + (total === 1 ? ' event' : ' events')].join(', '));
    button.append(stamp, names, action);
    list.append(button);
  }
  if (!list.childElementCount) return null;
  row.append(list);
  return row;
}

function makeSpanLanes(days) {
  const spans = new Map();
  for (const [column, day] of days.entries()) {
    for (const entry of dayIndex.get(day) || []) {
      if (entry.first === entry.last) continue;
      const span = spans.get(entry);
      if (span) span.right = column;
      else spans.set(entry, { entry, left: column, right: column });
    }
  }
  if (!spans.size) return null;

  const firstDay = days.find(Boolean);
  const ordered = Array.from(spans.values()).sort((a, b) =>
    Number(Boolean(b.entry.event.opportunity)) - Number(Boolean(a.entry.event.opportunity))
    || Number(a.entry.first < firstDay) - Number(b.entry.first < firstDay)
    || a.left - b.left || a.right - b.right);
  const occupancy = [Array(7).fill(false), Array(7).fill(false)];
  const lanes = node('div', 'calendar-span-lanes');
  const overflow = [];
  for (const { entry, left, right } of ordered) {
    const lane = occupancy.findIndex((slots) => !slots.slice(left, right + 1).some(Boolean));
    if (lane === -1) {
      overflow.push(entry);
      continue;
    }
    occupancy[lane].fill(true, left, right + 1);
    const { event, first, last } = entry;
    const bar = node('button', 'calendar-span');
    bar.type = 'button';
    bar.setAttribute('aria-haspopup', 'dialog');
    if (right - left < 2) bar.classList.add('calendar-span-short');
    const duration = eventDuration(first, last);
    bar.dataset.duration = duration.key;
    if (first < days[left]) bar.classList.add('calendar-span-from-earlier');
    if (last > days[right]) bar.classList.add('calendar-span-through-later');
    bar.style.gridColumn = `${left + 1} / ${right + 2}`;
    bar.style.gridRow = String(lane + 1);
    const range = rangeLabel.formatRange(utcDate(first), utcDate(last));
    bar.title = `${event.title} · ${range} · ${duration.days} days · ${attendanceLabel(event)}`;
    const identity = node('span', 'calendar-span-content');
    identity.append(node('span', 'calendar-span-name', event.title));
    const size = attendanceShort(event);
    if (size && size !== '—') identity.append(node('span', 'calendar-span-attendance', size));
    bar.append(identity, node('span', 'calendar-span-range', range));
    bar.setAttribute('aria-label', bar.title);
    bar.addEventListener('click', () => openEntries(bar, range, [entry]));
    lanes.append(bar);
  }
  if (overflow.length) {
    const label = overflow.length === 1 ? '1 more multi-day event' : overflow.length + ' more multi-day events';
    const button = node('button', 'calendar-extra-events', '+ ' + label);
    button.type = 'button';
    const range = rangeLabel.formatRange(utcDate(firstDay), utcDate(days.filter(Boolean).at(-1)));
    button.setAttribute('aria-label', label + ' · ' + range);
    button.setAttribute('aria-haspopup', 'dialog');
    button.addEventListener('click', () => openEntries(button, range, overflow));
    lanes.append(button);
  }
  return lanes;
}

function makeMonth(month, highlights) {
  const section = node('section', 'calendar-month-section');
  section.id = `month-${month}`;
  const heading = node('h2', '', monthLabel.format(utcDate(`${month}-01`)));
  heading.id = `title-${month}`;
  const grid = node('div', 'calendar-grid');
  grid.setAttribute('role', 'grid');
  grid.setAttribute('aria-labelledby', heading.id);

  const weekdayRow = node('div', 'calendar-weekdays');
  weekdayRow.setAttribute('role', 'row');
  for (const [short, full] of weeks) {
    const header = node('span', '', short);
    header.setAttribute('role', 'columnheader');
    header.setAttribute('aria-label', full);
    weekdayRow.append(header);
  }
  grid.append(weekdayRow);

  const offset = utcDate(`${month}-01`).getUTCDay();
  const days = daysInMonth(month);
  const weekCount = Math.ceil((offset + days) / 7);
  const currentWeek = month === firstMonth ? Math.floor((offset + Number(today.slice(-2)) - 1) / 7) : 0;
  const pastWeeks = [];
  for (let week = 0; week < weekCount; week++) {
    const group = node('div', 'calendar-week');
    group.setAttribute('role', 'rowgroup');
    if (week < currentWeek) {
      group.hidden = !showPastWeeks;
      pastWeeks.push(group);
    }
    const row = node('div');
    row.setAttribute('role', 'row');
    const dates = [];
    for (let column = 0; column < 7; column++) {
      const cell = node('div');
      cell.setAttribute('role', 'gridcell');
      const day = week * 7 + column - offset + 1;
      const date = day < 1 || day > days ? null : `${month}-${String(day).padStart(2, '0')}`;
      if (date) cell.append(makeDate(date, highlights.get(date) || []));
      else cell.className = 'calendar-blank';
      dates.push(date);
      row.append(cell);
    }
    group.append(row);
    const lanes = makeSpanLanes(dates);
    if (lanes) {
      const ranges = node('div');
      ranges.setAttribute('role', 'row');
      lanes.setAttribute('role', 'gridcell');
      lanes.setAttribute('aria-colspan', '7');
      ranges.append(lanes);
      group.append(ranges);
    }
    const agenda = makeAgenda(dates, highlights);
    if (agenda) group.append(agenda);
    grid.append(group);
  }
  const header = node('div', 'calendar-month-header');
  const title = node('div', 'calendar-month-title');
  title.append(heading);
  if (pastWeeks.length) {
    const toggle = node('button', 'calendar-earlier');
    toggle.type = 'button';
    function syncEarlier() {
      toggle.setAttribute('aria-expanded', String(showPastWeeks));
      toggle.textContent = showPastWeeks ? 'Hide earlier weeks' : 'Show earlier weeks';
      for (const group of pastWeeks) group.hidden = !showPastWeeks;
      if (!showPastWeeks && dayButtons.get(focusDay)?.closest('.calendar-week')?.hidden) setRovingDate(today);
    }
    toggle.addEventListener('click', () => {
      showPastWeeks = !showPastWeeks;
      syncEarlier();
    });
    syncEarlier();
    title.append(toggle);
  }
  header.append(title);
  if (grid.querySelector('.calendar-span')) {
    const legend = node('ul', 'calendar-duration-key');
    legend.setAttribute('aria-label', 'Multi-day event length');
    for (const {key, label} of durations) {
      const item = node('li', '', label);
      item.dataset.duration = key;
      legend.append(item);
    }
    header.append(legend);
  }
  section.append(header, grid);
  return section;
}

function render() {
  const count = rebuildIndex();
  const dates = [...dayIndex.keys()].sort();
  const first = dates.find((day) => day >= today);
  const monthCount = new Set(dates.map(day => day.slice(0, 7))).size;
  function jumpToMatch() {
    if (!first) return;
    filterPanel.open = false;
    jump(first.slice(0, 7));
    moveFocus(first);
  }
  interests.showCount(count, jumpToMatch);
  firstMatch.hidden = savedOnly.checked || filterTray.hidden || !first || first.startsWith(firstMonth);
  if (!firstMatch.hidden) {
    firstMatch.textContent = `First match · ${rangeLabel.format(utcDate(first))} ↓`;
    firstMatch.onclick = jumpToMatch;
  }
  const [singular, plural] = opportunityOnly.checked ? ['opportunity', 'opportunities'] : ['event', 'events'];
  status.textContent = count
    ? `${count.toLocaleString('en-CA')} ${count === 1 ? singular : plural} across ${monthCount} ${monthCount === 1 ? 'month' : 'months'}`
    : filterTray.hidden ? 'No upcoming events are listed.' : 'No events match these filters.';
  if (savedOnly.checked) {
    if (savedUnavailable) status.textContent = 'Saved events aren’t available in this browser.';
    else if (!savedTotal) status.textContent = 'No upcoming saved events. Turn off Saved to browse all events.';
    else if (!count) status.textContent = 'No saved events match your other filters.';
    else status.textContent = status.textContent.replace(' ', ' saved ');
  }
  dayButtons.clear();
  const highlights = new Map();
  for (const day of dates) {
    const entries = dayIndex.get(day);
    const previous = highlights.get(dateShift(day, -1)) || [];
    const picks = dailyHighlights(entries, new Set(previous.map(row => row.event.title)));
    highlights.set(day, picks);
    // The names on the calendar must also appear first when a busy day opens.
    if (picks.length) dayIndex.set(day, previewFirst(entries, picks));
  }
  monthsRoot.replaceChildren(...months.map(month => makeMonth(month, highlights)));
  // Lead with the first month containing a match on the saved calendar.
  // Earlier months remain reachable through Today, Back and the month picker.
  if (savedOnly.checked && first) {
    const start = first.slice(0, 7);
    for (const section of monthsRoot.children) section.hidden = section.id.slice(6) < start;
    setActiveMonth(start);
    setRovingDate(first);
  }
  el('calendar-span-help').hidden = !monthsRoot.querySelector('.calendar-span');
}

function updateMonthLabels() {
  const formatter = compactMonth.matches ? shortMonthLabel : monthLabel;
  for (const option of monthSelect.options) {
    option.text = formatter.format(utcDate(`${option.value}-01`)).replace('.', '');
  }
}

function setActiveMonth(month) {
  for (const section of monthsRoot.children) {
    if (section.hidden && section.id.slice(6) >= month) section.hidden = false;
  }
  monthSelect.value = month;
  const index = months.indexOf(month);
  previous.disabled = index <= 0;
  next.disabled = index >= months.length - 1;
  if (!focusDay.startsWith(month)) setRovingDate(month === firstMonth ? today : `${month}-01`);
}

function toolbarInset() {
  const stickyTop = Number.parseFloat(getComputedStyle(tools).top) || 0;
  return stickyTop + tools.getBoundingClientRect().height + 12;
}

function scrollBelowToolbar(target) {
  if (!target) return;
  const top = window.scrollY + target.getBoundingClientRect().top - toolbarInset();
  window.scrollTo({ top, behavior: 'instant' });
}

function jump(month) {
  if (!months.includes(month)) return;
  setActiveMonth(month);
  scrollBelowToolbar(document.getElementById(`month-${month}`));
}

function trackMonth() {
  scrollPending = false;
  if (tools.hidden || !monthsRoot.firstElementChild) return;
  updateFilterShortcut();
  // Browser jumps include both the document padding and the month heading's margin.
  const inset = parseFloat(getComputedStyle(document.documentElement).scrollPaddingTop) || 0;
  const margin = parseFloat(getComputedStyle(monthsRoot.firstElementChild).scrollMarginTop) || 0;
  const threshold = Math.max(tools.getBoundingClientRect().bottom + 16, inset + margin + 1);
  let active = monthsRoot.querySelector(".calendar-month-section:not([hidden])").id.slice(6);
  for (const section of monthsRoot.children) {
    if (section.hidden) continue;
    if (section.getBoundingClientRect().top > threshold) break;
    active = section.id.slice(6);
  }
  if (window.scrollY > 0 && window.scrollY + window.innerHeight >= document.documentElement.scrollHeight - 2) {
    active = months.at(-1);
  }
  if (monthSelect.value !== active) setActiveMonth(active);
}

function setRovingDate(day) {
  const button = dayButtons.get(day);
  if (!button) return;
  if (dayButtons.has(focusDay)) dayButtons.get(focusDay).tabIndex = -1;
  button.tabIndex = 0;
  focusDay = day;
}

function moveFocus(day) {
  const button = dayButtons.get(day);
  if (!button) return;
  if (button.closest('.calendar-week')?.hidden) monthsRoot.querySelector('.calendar-earlier')?.click();
  setRovingDate(day);
  button.focus({ preventScroll: true });
  const { top, bottom } = button.getBoundingClientRect();
  if (top < toolbarInset() || bottom > window.innerHeight) scrollBelowToolbar(button);
}

function setSaved(button, saved) {
  button.setAttribute('aria-pressed', String(saved));
  button.textContent = saved ? 'Saved' : 'Save event';
}

function addEventActions(item, event, saved) {
  const actions = node('div', 'event-actions');
  const save = node('button', 'save-event');
  const copy = node('button', 'copy-event', 'Copy event info');
  const feedback = node('p', 'action-feedback');
  feedback.setAttribute('role', 'status');
  save.type = copy.type = 'button';
  save.dataset.eventId = event.id;
  save.setAttribute('aria-label', 'Save event: ' + event.title);
  copy.setAttribute('aria-label', 'Copy event info: ' + event.title);
  setSaved(save, saved.has(event.id));
  save.addEventListener('click', () => {
    try {
      const added = toggleSaved(event);
      setSaved(save, added);
      if (savedOnly.checked && !added) refreshSavedView();
      feedback.textContent = '';
    } catch {
      feedback.textContent = 'The saved list is unavailable in this browser.';
    }
  });
  copy.addEventListener('click', async () => {
    try {
      await copyEvent(event);
      feedback.textContent = 'Event info copied.';
    } catch {
      feedback.textContent = 'Could not copy the event info.';
    }
  });
  actions.append(save, copy);
  item.append(actions, feedback);
}

function makeDetail({ event, first, last, local }, saved) {
  const item = node('li');
  const title = node('h3');
  const url = safeWebUrl(event.url) || safeWebUrl(event.opportunity?.actionUrl);
  if (url) {
    const link = node('a', '', event.title);
    link.href = url;
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    title.append(link);
  } else title.textContent = event.title;
  item.append(title, eventTypeBadge(event));
  if (local) item.append(node('p', '', 'Saved copy. Check dates with the organizer.'));
  const duration = eventDuration(first, last);
  if (duration) {
    const badge = node('span', 'calendar-multi-day', `${duration.days} days`);
    badge.dataset.duration = duration.key;
    item.append(' ', badge);
  }
  const labels = eventFocusLabels(event);
  if (labels.length) item.append(node('p', '', labels.join(' · ')));
  item.append(node('p', '', scheduleLabel(event)), attendanceLine(event));
  const place = eventPlace(event);
  if (place) item.append(node('p', '', place));
  if (event.opportunity?.detail) item.append(node('p', '', event.opportunity.detail));
  const actionUrl = safeWebUrl(event.opportunity?.actionUrl);
  const sourceUrl = safeWebUrl(event.sourceUrl);
  const discoveryUrl = safeWebUrl(event.discoveryUrl);
  const links = node('div', 'calendar-detail-actions');
  const sources = [[actionUrl, 'Participation details'], [sourceUrl, 'Event source'],
    [discoveryUrl, 'Public announcement']];
  for (const [address, label] of sources) {
    if (!address || address === url) continue;
    const link = node('a', '', label);
    link.href = address;
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    links.append(link);
  }
  if (links.childElementCount) item.append(links);
  item.append(contactPanel(event));
  addEventActions(item, event, saved);
  return item;
}

function renderDayPage(requestedPage) {
  const total = dialogEntries.length;
  const {page, pages, start, end} = pageBounds(total, requestedPage, Number(daySize.value));
  dayOptions.hidden = total <= pageSizes[0];
  dayStepper.hidden = pages === 1;
  dayPrev.disabled = page === 1;
  dayNext.disabled = page === pages;
  if (dayPage.options.length !== pages) {
    dayPage.replaceChildren(...Array.from({length: pages}, (_, i) => new Option(`${i + 1} of ${pages}`, String(i + 1))));
  }
  dayPage.value = String(page);
  const range = pages > 1 ? `${start + 1}–${end} of ` : '';
  el('calendar-day-count').textContent = total
    ? `${range}${total} ${total === 1 ? 'event' : 'events'}`
    : 'No events match your filters on this day.';
  const saved = savedIds();
  dayList.replaceChildren(...dialogEntries.slice(start, end).map(entry => makeDetail(entry, saved)));
  dayList.scrollTop = 0;
  dialog.scrollTop = 0;
}

function openDay(button) {
  const day = button.dataset.date || button.dataset.day;
  setRovingDate(day);
  openEntries(button, dayLabel.format(utcDate(day)), dayIndex.get(day) || []);
}

function openEntries(button, heading, entries) {
  dialogOrigin = button;
  dialogEntries = entries;
  el('calendar-day-title').textContent = heading;
  renderDayPage(1);
  dialog.showModal();
}

function filterParams() {
  const params = new URLSearchParams();
  if (savedOnly.checked) params.set('saved', '1');
  interests.write(params);
  if (query.value.trim()) params.set('q', query.value.trim());
  for (const field of selects) {
    if (!field.disabled && field.selectedIndex > 0) params.set(field.name, field.value);
  }
  for (const field of checkboxes) {
    if (field.checked) params.set(field.name, '1');
  }
  if (opportunityOnly.checked) {
    params.set('opportunities', '1');
    for (const type of selectedOpportunityTypes(opportunityType)) params.append('type', type);
  }
  if (leadAmount()) {
    params.set('lead', String(leadAmount()));
    params.set('unit', leadUnit.value);
  }
  return params;
}

function updateModeFields() {
  category.disabled = opportunityOnly.checked;
  opportunityType.disabled = !opportunityOnly.checked;
  el('calendar-category-field').hidden = category.disabled;
  el('calendar-type-field').hidden = opportunityType.disabled;
  syncTypes();
}

function setLeadLimit() {
  lead.max = leadUnit.value === 'weeks' ? '52' : '365';
  lead.value = String(leadAmount());
}

// Keep a way to review selections even after scrolling several months down.
function updateFilterShortcut() {
  filterShortcut.hidden = filterTray.hidden || filterTray.getBoundingClientRect().bottom > 0;
}

function filterLabel(key, value) {
  if (key === 'focus') return FOCUS_LABELS.get(value);
  if (key === 'type') return Array.from(opportunityType.options).find(option => option.value === value).label;
  if (key === 'saved') return 'Saved only';
  if (key === 'opportunities') return 'Opportunities only';
  if (key === 'q') return `“${value}”`;
  if (key === 'lead') {
    const unit = leadUnit.value === 'weeks' ? 'week' : 'day';
    return `${value}+ ${unit}${value === '1' ? '' : 's'} ahead`;
  }
  const field = selects.find(item => item.name === key);
  if (field) return field.selectedOptions[0].label;
  return checkboxes.find(item => item.name === key).closest('label').textContent.trim();
}

// Wrap up to two complete rows, with the remaining chips available on demand.
function layoutChips() {
  if (filterTray.hidden) return;
  const chips = [...filterChips.children];
  for (const chip of chips) chip.hidden = false;
  const tops = chips.map(chip => chip.offsetTop);
  const row3 = [...new Set(tops)][2];
  const extra = row3 === undefined ? 0 : chips.length - tops.indexOf(row3);
  const expanded = expandChips.getAttribute('aria-expanded') === 'true';
  expandChips.hidden = !extra;
  expandChips.textContent = expanded ? 'Show less' : `+${extra} more`;
  expandChips.setAttribute('aria-label', expanded ? 'Show less' : `Show ${extra} more active filters`);
  if (extra && !expanded) {
    for (const chip of chips.slice(-extra)) chip.hidden = true;
  }
}

function syncActiveFilters(params) {
  // Use the same selections as shared links. A time unit belongs to its lead value.
  const entries = [...params];
  const chips = [];
  for (const [key, value] of entries) {
    if (key === 'unit') continue;
    const label = filterLabel(key, value);
    const chip = el('calendar-chip-template').content.firstElementChild.cloneNode(true);
    chip.querySelector('span').textContent = label;
    chip.setAttribute('aria-label', `Remove ${label} filter`);
    const index = chips.length;
    chip.addEventListener('click', () => {
      const remaining = new URLSearchParams(entries.filter(([name, item]) => name !== key || item !== value));
      if (key === 'opportunities') remaining.delete('type');
      if (key === 'lead') remaining.delete('unit');
      readFilters(remaining);
      applyFilters();
      const nextChip = filterChips.children[index] || filterChips.lastElementChild;
      (nextChip?.hidden ? expandChips : nextChip || filterSummary).focus();
    });
    chips.push(chip);
  }
  filterChips.replaceChildren(...chips);
  filterCount.textContent = `${chips.length} active`;
  filterCount.hidden = filterTray.hidden = !chips.length;
  if (!chips.length) expandChips.setAttribute('aria-expanded', 'false');
  layoutChips();
  filterShortcut.querySelector('span').textContent = chips.length;
  filterShortcut.setAttribute('aria-label', `Edit ${chips.length} active filter${chips.length === 1 ? '' : 's'}`);
  updateFilterShortcut();
}

function syncFilters({ write = false } = {}) {
  const params = filterParams();
  if (write) {
    const url = new URL(location.href);
    for (const key of ['saved', 'q', 'region', 'date', 'category', 'type', 'focus', 'price', 'campus', 'accessibility', 'seasonal', 'social', 'opportunities', 'lead', 'unit']) {
      url.searchParams.delete(key);
    }
    for (const [key, value] of params) url.searchParams.append(key, value);
    if (url.href !== location.href) history.replaceState(null, '', url);
  }
  syncActiveFilters(params);
  params.delete('saved');
  params.delete('opportunities');
  if (!opportunityOnly.checked) params.set('mode', 'calendar');
  for (const link of [alertLink, exploreLink]) {
    const url = new URL(link.href);
    url.search = params.toString();
    link.href = url.href;
  }
}

function readFilters(params) {
  savedOnly.checked = params.get('saved') === '1';
  interests.restore(params);
  query.value = (params.get('q') || '').slice(0, query.maxLength);
  for (const field of selects) {
    const chosen = params.get(field.name);
    field.selectedIndex = Math.max(0, Array.from(field.options).findIndex((option) => option.value === chosen));
  }
  for (const field of checkboxes) field.checked = params.get(field.name) === '1';
  const selectedTypes = new Set(params.getAll('type'));
  for (const option of opportunityType.options) option.selected = selectedTypes.has(option.value);
  opportunityOnly.checked = params.get('opportunities') === '1' || selectedOpportunityTypes(opportunityType).length > 0;
  leadUnit.value = params.get('unit') === 'weeks' ? 'weeks' : 'days';
  lead.value = params.get('lead') || '0';
  setLeadLimit();
  updateModeFields();
}

function applyFilters() {
  clearTimeout(searchTimer);
  updateModeFields();
  const [first, last] = calendarWindow();
  const month = monthSelect.value;
  const target = month < first.slice(0, 7) || month > last.slice(0, 7) ? first.slice(0, 7) : month;
  syncFilters({ write: true });
  render();
  if (!savedOnly.checked && (target !== firstMonth || target !== month)) jump(target);
}

async function load() {
  retry.hidden = true;
  status.textContent = 'Loading upcoming events…';
  try {
    const response = await fetch('./data/events.json');
    if (!response.ok) throw new Error('Calendar data unavailable');
    const data = await response.json();
    if (!Array.isArray(data.events)) throw new Error('Calendar data unavailable');
    events = data.events.map(readEvent).filter((entry) => entry && entry.last >= `${firstMonth}-01`);
    byId = new Map(events.map((entry) => [entry.event.id, entry]));
    resolveSaved = savedLinkResolver(data.linkUpdates);
    tools.hidden = false;
    filterPanel.hidden = false;
    syncFilters();
    render();
    if (!savedOnly.checked) setActiveMonth(firstMonth);
  } catch {
    status.textContent = 'The calendar couldn’t load. Please try again.';
    retry.hidden = false;
  }
}

monthsRoot.addEventListener('click', (event) => {
  const button = event.target.closest('.calendar-date, .calendar-agenda-day');
  if (button) openDay(button);
});
monthsRoot.addEventListener('keydown', (event) => {
  const button = event.target.closest('.calendar-date');
  const offsets = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 };
  if (!button || !(event.key in offsets)) return;
  event.preventDefault();
  moveFocus(dateShift(button.dataset.date, offsets[event.key]));
});
dialog.addEventListener('close', () => dialogOrigin?.focus({ preventScroll: true }));
function refreshSavedView() {
  if (tools.hidden || !savedOnly.checked) return;
  const day = dialogOrigin?.dataset.date || focusDay;
  render();
  if (!dialog.open) return;
  dialogOrigin = dayButtons.get(day) || savedOnly;
  const saved = savedIds();
  dialogEntries = dialogEntries.filter(entry => saved.has(entry.event.id));
  if (!dialogEntries.length) {
    dialog.close();
    return;
  }
  renderDayPage(Number(dayPage.value));
  dayList.querySelector('.save-event')?.focus({ preventScroll: true });
}

window.addEventListener('pageshow', event => {
  if (event.persisted) refreshSavedView();
});
window.addEventListener('storage', (event) => {
  if (event.key !== null && event.key !== savedStorageKey) return;
  if (savedOnly.checked) return refreshSavedView();
  if (!dialog.open) return;
  const saved = savedIds();
  for (const button of dayList.querySelectorAll('.save-event')) {
    setSaved(button, saved.has(button.dataset.eventId));
  }
});
daySize.addEventListener('change', () => renderDayPage(1));
dayPage.addEventListener('change', () => renderDayPage(Number(dayPage.value)));
for (const button of [dayPrev, dayNext]) {
  button.addEventListener('click', () => {
    renderDayPage(Number(dayPage.value) + (button === dayNext ? 1 : -1));
    if (button.disabled) dayPage.focus();
  });
}
retry.addEventListener('click', load);
el('calendar-today').addEventListener('click', () => {
  setActiveMonth(firstMonth);
  moveFocus(today);
  scrollBelowToolbar(dayButtons.get(today));
});
previous.addEventListener('click', () => jump(months[months.indexOf(monthSelect.value) - 1]));
next.addEventListener('click', () => jump(months[months.indexOf(monthSelect.value) + 1]));
monthSelect.addEventListener('change', () => jump(monthSelect.value));
compactMonth.addEventListener('change', updateMonthLabels);
region.addEventListener('change', applyFilters);
opportunityOnly.addEventListener('change', applyFilters);
savedOnly.addEventListener('change', applyFilters);
query.addEventListener('input', () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(applyFilters, 150);
});
filterForm.addEventListener('change', (event) => {
  if (event.target.name !== 'focus' && ![...selects, ...checkboxes, opportunityType, lead, leadUnit].includes(event.target)) return;
  if ((event.target === campus && campus.value && campus.value !== 'exclude') ||
      (event.target.value === 'orientation' && event.target.checked)) opportunityOnly.checked = false;
  if ([lead, leadUnit].includes(event.target)) setLeadLimit();
  applyFilters();
});
filterForm.addEventListener('submit', (event) => {
  event.preventDefault();
  applyFilters();
});
clear.addEventListener('click', () => {
  filterForm.reset();
  savedOnly.checked = false;
  region.selectedIndex = 0;
  opportunityOnly.checked = false;
  setLeadLimit();
  applyFilters();
  filterSummary.focus();
});
filterShortcut.addEventListener('click', () => {
  filterPanel.open = true;
  filterSummary.focus({preventScroll: true});
  filterSummary.scrollIntoView({block: 'start'});
});
expandChips.addEventListener('click', () => {
  const firstHidden = filterChips.querySelector('[hidden]');
  expandChips.setAttribute('aria-expanded', String(Boolean(firstHidden)));
  layoutChips();
  firstHidden?.focus();
});
window.addEventListener('resize', () => {
  layoutChips();
  updateFilterShortcut();
});
window.addEventListener('scroll', () => {
  if (!scrollPending) {
    scrollPending = true;
    requestAnimationFrame(trackMonth);
  }
}, { passive: true });

readFilters(new URLSearchParams(location.search));
load();
