import { dateKey, safeWebUrl, scheduleLabel } from './event-tools.js';

const dayMs = 86400000;
const today = dateKey(new Date());
const firstMonth = today.slice(0, 7);
const monthLabel = new Intl.DateTimeFormat('en-CA', { month: 'long', year: 'numeric', timeZone: 'UTC' });
const dayLabel = new Intl.DateTimeFormat('en-CA', { dateStyle: 'full', timeZone: 'UTC' });
const weeks = [
  ['Sun', 'Sunday'], ['Mon', 'Monday'], ['Tue', 'Tuesday'], ['Wed', 'Wednesday'],
  ['Thu', 'Thursday'], ['Fri', 'Friday'], ['Sat', 'Saturday'],
];
const el = (id) => document.getElementById(id);
const tools = el('calendar-tools');
const monthsRoot = el('calendar-months');
const monthSelect = el('calendar-month');
const region = el('calendar-region');
const opportunityOnly = el('calendar-opportunities');
const alertLink = el('calendar-alerts-link');
const previous = el('calendar-prev');
const next = el('calendar-next');
const status = el('calendar-status');
const retry = el('calendar-retry');
const dialog = el('calendar-day');
const dayList = el('calendar-day-list');
const more = el('calendar-more');
const dayButtons = new Map();

let events = [];
let months = [firstMonth];
let dayIndex = new Map();
let focusDay = today;
let activeDay = '';
let visibleCount = 0;
let dialogOrigin = null;
let scrollPending = false;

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

function readEvent(event) {
  if (!event || typeof event.title !== 'string' || !event.title.trim()) return null;
  const first = dateKey(event.localStartDay || event.start);
  if (!first) return null;
  const explicitLast = dateKey(event.localEndDay);
  const end = dateKey(event.end);
  const fallbackLast = end && event.allDay && /^\d{4}-\d{2}-\d{2}$/.test(event.end) ? dateShift(end, -1) : end;
  const last = explicitLast || fallbackLast || first;
  return { event, first, last: last >= first ? last : first };
}

function rebuildIndex() {
  dayIndex = new Map();
  const first = `${firstMonth}-01`;
  const lastMonth = months.at(-1);
  const last = `${lastMonth}-${daysInMonth(lastMonth)}`;
  const selected = events.filter(({ event }) =>
    (!region.value || event.region === region.value) && (!opportunityOnly.checked || event.opportunity));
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

function makeDate(day) {
  const entries = dayIndex.get(day) || [];
  const button = node('button', 'calendar-date');
  button.type = 'button';
  button.dataset.date = day;
  button.tabIndex = day === focusDay ? 0 : -1;
  button.setAttribute('aria-haspopup', 'dialog');
  button.setAttribute('aria-label', `${dayLabel.format(utcDate(day))}, ${entries.length} ${entries.length === 1 ? 'event' : 'events'}`);
  if (day === today) button.setAttribute('aria-current', 'date');
  const top = node('span', 'calendar-date-top');
  top.setAttribute('aria-hidden', 'true');
  top.append(node('span', 'calendar-date-number', String(Number(day.slice(-2)))));
  if (entries.length) top.append(node('span', 'calendar-count', String(entries.length)));
  button.append(top);
  for (const { event } of entries.slice(0, 3)) {
    const preview = node('span', `calendar-date-preview${event.opportunity ? ' calendar-opportunity' : ''}`, event.title);
    preview.setAttribute('aria-hidden', 'true');
    button.append(preview);
  }
  dayButtons.set(day, button);
  return button;
}

function makeMonth(month) {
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
  for (let week = 0; week < weekCount; week++) {
    const row = node('div');
    row.setAttribute('role', 'row');
    for (let column = 0; column < 7; column++) {
      const cell = node('div');
      cell.setAttribute('role', 'gridcell');
      const day = week * 7 + column - offset + 1;
      if (day < 1 || day > days) cell.className = 'calendar-blank';
      else cell.append(makeDate(`${month}-${String(day).padStart(2, '0')}`));
      row.append(cell);
    }
    grid.append(row);
  }
  section.append(heading, grid);
  return section;
}

function render() {
  const count = rebuildIndex();
  const [singular, plural] = opportunityOnly.checked ? ['opportunity', 'opportunities'] : ['event', 'events'];
  status.textContent = count
    ? `${count.toLocaleString('en-CA')} ${count === 1 ? singular : plural} across ${months.length} ${months.length === 1 ? 'month' : 'months'}`
    : 'No events match these filters.';
  dayButtons.clear();
  monthsRoot.replaceChildren(...months.map(makeMonth));
}

function setActiveMonth(month) {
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
  if (tools.hidden) return;
  const threshold = tools.getBoundingClientRect().bottom + 16;
  let active = months[0];
  for (const section of monthsRoot.children) {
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
  setRovingDate(day);
  button.focus({ preventScroll: true });
  const { top, bottom } = button.getBoundingClientRect();
  if (top < toolbarInset() || bottom > window.innerHeight) scrollBelowToolbar(button);
}

function makeDetail({ event }) {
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
  item.append(title);
  item.append(node('p', '', scheduleLabel(event)));
  const place = [event.venue, event.municipality].filter(Boolean).join(' · ') || event.region;
  if (place) item.append(node('p', '', place));
  if (event.opportunity?.detail) item.append(node('p', '', event.opportunity.detail));
  const actionUrl = safeWebUrl(event.opportunity?.actionUrl);
  const sourceUrl = safeWebUrl(event.sourceUrl);
  const discoveryUrl = safeWebUrl(event.discoveryUrl);
  const links = node('div', 'calendar-detail-actions');
  const sources = [[actionUrl, 'Participation details'], [sourceUrl, 'Organizer website'],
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
  return item;
}

function showMore(focusNew = false) {
  const entries = dayIndex.get(activeDay) || [];
  const batch = entries.slice(visibleCount, visibleCount + 32);
  const items = batch.map(makeDetail);
  dayList.append(...items);
  visibleCount += batch.length;
  more.hidden = visibleCount >= entries.length;
  if (focusNew && items.length) {
    const firstItem = items[0];
    const target = firstItem.querySelector('a[href]') || firstItem.querySelector('h3');
    if (!target.matches('a')) target.tabIndex = -1;
    target.focus();
  }
}

function openDay(button) {
  activeDay = button.dataset.date;
  setRovingDate(activeDay);
  dialogOrigin = button;
  const entries = dayIndex.get(activeDay) || [];
  el('calendar-day-title').textContent = dayLabel.format(utcDate(activeDay));
  el('calendar-day-count').textContent = entries.length
    ? `${entries.length} ${entries.length === 1 ? 'event' : 'events'}`
    : 'No events match your filters on this day.';
  dayList.replaceChildren();
  visibleCount = 0;
  showMore();
  dialog.showModal();
  dialog.scrollTop = 0;
}

function updateAlertLink() {
  const url = new URL('alerts.html', location.href);
  if (!opportunityOnly.checked) url.searchParams.set('mode', 'calendar');
  if (region.value) url.searchParams.set('region', region.value);
  alertLink.href = url.href;
}

function writeFilters() {
  const url = new URL(location.href);
  if (region.value) url.searchParams.set('region', region.value);
  else url.searchParams.delete('region');
  if (opportunityOnly.checked) url.searchParams.set('opportunities', '1');
  else url.searchParams.delete('opportunities');
  history.replaceState(null, '', url);
}

function readFilters() {
  const params = new URLSearchParams(location.search);
  const selectedRegion = params.get('region') || '';
  if (Array.from(region.options).some((option) => option.value === selectedRegion)) region.value = selectedRegion;
  opportunityOnly.checked = params.get('opportunities') === '1';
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
    const last = events.reduce((day, entry) => entry.last > day ? entry.last : day, today);
    months = monthRange(last);
    monthSelect.replaceChildren(...months.map((month) => new Option(monthLabel.format(utcDate(`${month}-01`)), month)));
    tools.hidden = false;
    render();
    setActiveMonth(firstMonth);
  } catch {
    status.textContent = 'The calendar couldn’t load. Please try again.';
    retry.hidden = false;
  }
}

monthsRoot.addEventListener('click', (event) => {
  const button = event.target.closest('.calendar-date');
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
more.addEventListener('click', () => showMore(true));
retry.addEventListener('click', load);
el('calendar-today').addEventListener('click', () => {
  setActiveMonth(firstMonth);
  moveFocus(today);
  scrollBelowToolbar(dayButtons.get(today));
});
previous.addEventListener('click', () => jump(months[months.indexOf(monthSelect.value) - 1]));
next.addEventListener('click', () => jump(months[months.indexOf(monthSelect.value) + 1]));
monthSelect.addEventListener('change', () => jump(monthSelect.value));
for (const filter of [region, opportunityOnly]) {
  filter.addEventListener('change', () => {
    const month = monthSelect.value;
    writeFilters();
    updateAlertLink();
    render();
    if (month !== firstMonth) jump(month);
  });
}
window.addEventListener('scroll', () => {
  if (!scrollPending) {
    scrollPending = true;
    requestAnimationFrame(trackMonth);
  }
}, { passive: true });

readFilters();
updateAlertLink();
load();
