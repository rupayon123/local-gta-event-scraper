import { pageSizes, readPaging, writePaging, pageBounds, pageLinks } from './pagination.js';
import { populateCampuses, matchesCampus, matchesRegion } from './campus.js';
import { focusControls } from './focus-controls.js';
import { eventFocusLabels, matchesFocus, extraKeywords, matchesOpportunity, EVENT_FORMATS } from './event-focus.js';
import { copyEvent, eventPlace, leadTimeLabel, publicContacts, savedIds, savedStorageKey, toggleSaved } from './event-tools.js';
import { enhanceOpportunityTypes, selectedOpportunityTypes } from './opportunity-types.js';
import { eventTypeBadge } from './event-type-icons.js';

const interests = focusControls(document.querySelector('.event-focus'));
const $ = (selector) => document.querySelector(selector);
const form = $('#filters');
const query = $('#query');
const region = $('#region');
const dateRange = $('#date-range');
const category = $('#category');
const opportunityType = $('#opportunity-type');
const syncOpportunityTypes = enhanceOpportunityTypes(opportunityType);
const viewMode = $('#view-mode');
const opportunityMode = $('#mode-opportunities');
const calendarMode = $('#mode-calendar');
const explore = $('#explore');
const resultTitle = $('#result-title');
const campus = $('#campus');
populateCampuses(campus);
const price = $('#price');
const accessibility = $('#accessibility');
const seasonal = $('#seasonal');
const minimumLead = $('#min-lead');
const leadUnit = $('#lead-unit');
const clearFilters = $('#reset-filters');
const count = $('#result-count');
const list = $('#event-list');
const template = $('#event-template');
const message = $('#feed-message');
const cardActionStatus = $('#card-action-status');
const freshness = $('#freshness');
const warning = $('#feed-warning');
const pagination = $('#pagination');
const pageSize = $('#page-size');
for (const size of pageSizes) pageSize.add(new Option(String(size), String(size)));
const pageNumber = $('#page-number');
const compactPages = window.matchMedia('(max-width: 580px)');
const calendarLink = document.querySelector('a[href="calendar.html"]');
const alertLinks = document.querySelectorAll('[data-alerts-link]');
const timezone = 'America/Toronto';
const dayMs = 86400000;
const dateOnly = /^\d{4}-\d{2}-\d{2}$/;
const basicDate = new Intl.DateTimeFormat('en-CA', { timeZone: timezone, year: 'numeric', month: '2-digit', day: '2-digit' });
const tileMonth = new Intl.DateTimeFormat('en-CA', { timeZone: 'UTC', month: 'short' });
const displayDate = new Intl.DateTimeFormat('en-CA', { timeZone: 'UTC', weekday: 'short', month: 'short', day: 'numeric', year: 'numeric' });
const shortDate = new Intl.DateTimeFormat('en-CA', { timeZone: 'UTC', month: 'short', day: 'numeric', year: 'numeric' });
const freshnessDate = new Intl.DateTimeFormat('en-CA', { timeZone: timezone, month: 'short', day: 'numeric' });
const displayTime = new Intl.DateTimeFormat('en-CA', { timeZone: timezone, hour: 'numeric', minute: '2-digit' });
const number = new Intl.NumberFormat('en-CA');
const admissionLabels = { free: 'Free', paid: 'Paid', unknown: 'Price unlisted' };
const fields = [region, dateRange, category, price, campus];
const dateOffsets = { today: 0, week: 6, 'two-weeks': 13, 'four-weeks': 27, month: 29 };
const opportunityTypes = EVENT_FORMATS;
const opportunityStatuses = {
  'organizer-invites': { label: 'Organizer invites participation', action: 'See participation details' },
  review: { label: 'Confirm with organizer', action: 'Review organizer details' },
  'drive-through-visit': { label: 'Drive-through visit', action: 'See visit details' },
};
const social = $('#social');
const switches = [accessibility, seasonal, social];
let feed = null;
let records = [];
let page = 1;
let pages = 1;
let searchTimer;

function key(date = new Date()) {
  const parts = Object.fromEntries(basicDate.formatToParts(date).map(({ type, value }) => [type, value]));
  return parts.year + '-' + parts.month + '-' + parts.day;
}

function dateFromKey(dateKey) {
  return new Date(dateKey + 'T00:00:00Z');
}

function shiftDate(dateKey, offset) {
  return new Date(dateFromKey(dateKey).getTime() + offset * dayMs).toISOString().slice(0, 10);
}

function eventKey(value) {
  if (typeof value !== 'string' || !value) return null;
  const date = new Date(value);
  if (!Number.isFinite(date.getTime())) return null;
  return dateOnly.test(value) ? date.toISOString().slice(0, 10) : key(date);
}

function prepareEvent(event, sourceMap) {
  if (typeof event?.title !== 'string' || !event.title.trim()) return null;
  const firstDay = eventKey(event.localStartDay) || eventKey(event.start);
  if (!firstDay) return null;
  const suppliedEndDay = eventKey(event.localEndDay);
  let lastDay = suppliedEndDay || eventKey(event.end) || firstDay;
  if (!suppliedEndDay && dateOnly.test(event.end)) lastDay = shiftDate(lastDay, -1);
  if (lastDay < firstDay) lastDay = firstDay;
  const source = sourceMap.get(event.sourceId || event.source);
  const opportunity = prepareOpportunity(event.opportunity, source?.status === 'listed');
  const accessLabels = featureNames(event.accessibility);
  const seasonalLabels = featureNames(event.seasonal);
  const verifiedAccess = event.accessibility === true || accessLabels.length > 0;
  const verifiedSeasonal = event.seasonal === true || seasonalLabels.length > 0 || normalize(event.category) === 'seasonal';
  return {
    ...event,
    firstDay,
    lastDay,
    startsAt: dateOnly.test(event.start) ? 0 : new Date(event.start).getTime(),
    endsAt: dateOnly.test(event.end) ? NaN : new Date(event.end || '').getTime(),
    price: Object.hasOwn(admissionLabels, event.price) ? event.price : 'unknown',
    opportunity,
    sourceName: source?.name || event.sourceName || event.source || '',
    sourceUrl: event.sourceUrl || source?.page || source?.url || '',
    category: String(event.category || 'other').toLowerCase(),
    accessLabels,
    seasonalLabels,
    verifiedAccess,
    verifiedSeasonal,
    searchText: normalize([event.title, event.municipality, event.venue, event.region, event.category, event.description,
      source?.name, opportunity?.typeLabel, event.audienceKeywords, extraKeywords(event), ...accessLabels, ...seasonalLabels].filter(Boolean).join(' ')),
  };
}

function prepareOpportunity(value, organizerPage) {
  if (!value?.type || !opportunityTypes.has(value.type) || !Object.hasOwn(opportunityStatuses, value.status)) return null;
  const status = opportunityStatuses[value.status];
  return {
    type: value.type,
    actions: value.actions,
    status: value.status,
    typeLabel: opportunityTypes.get(value.type),
    label: status.label,
    detail: limitedText(value.detail, 315),
    actionText: (organizerPage && limitedText(value.label, 70)) || status.action,
    actionUrl: safeLink(value.actionUrl),
  };
}

function featureNames(value) {
  if (Array.isArray(value)) {
    return [...new Set(value.filter((item) => typeof item === 'string').map((item) => item.trim()).filter(Boolean))];
  }
  return typeof value === 'string' && value.trim() ? [value.trim()] : [];
}

function normalize(value) {
  return String(value || '').normalize('NFKD').replace(/\p{M}/gu, '').toLocaleLowerCase('en-CA');
}

function selectMode(mode) {
  calendarMode.checked = mode === 'calendar';
  opportunityMode.checked = !calendarMode.checked;
  updateModeFields();
}

function updateModeFields() {
  $('#event-category-field').hidden = !calendarMode.checked;
  category.disabled = !calendarMode.checked;
  $('#opportunity-type-field').hidden = calendarMode.checked;
  opportunityType.disabled = calendarMode.checked;
  syncOpportunityTypes();
}

function leadLimit() {
  return leadUnit.value === 'weeks' ? 52 : 365;
}

function normalizedLead(value) {
  const amount = Number(value);
  return Number.isFinite(amount) ? Math.max(0, Math.min(Math.trunc(amount), leadLimit())) : 0;
}

function leadDays() {
  return normalizedLead(minimumLead.value) * (leadUnit.value === 'weeks' ? 7 : 1);
}

function setLead(value) {
  minimumLead.max = String(leadLimit());
  minimumLead.value = String(normalizedLead(value));
}

function stateFromUrl() {
  const values = new URLSearchParams(window.location.search);
  const paging = readPaging(values);
  page = paging.page;
  pageSize.value = String(paging.size);
  interests.restore(values);
  query.value = (values.get(query.name) || '').slice(0, query.maxLength);
  for (const field of fields) {
    const desired = values.get(field.name);
    field.selectedIndex = Math.max(0, Array.from(field.options).findIndex(({ value }) => desired === value));
  }
  const types = new Set(values.getAll(opportunityType.name));
  for (const option of opportunityType.options) option.selected = types.has(option.value);
  for (const toggle of switches) toggle.checked = values.get(toggle.name) === '1';
  leadUnit.value = values.get(leadUnit.name) === 'weeks' ? 'weeks' : 'days';
  setLead(values.get(minimumLead.name));
  selectMode(values.get('mode'));
}

function writeFilterParams(params) {
  interests.write(params);
  if (calendarMode.checked) params.set('mode', 'calendar');
  else params.delete('mode');
  if (query.value.trim()) params.set(query.name, query.value.trim());
  else params.delete(query.name);
  for (const field of fields) {
    if (!field.disabled && field.selectedIndex > 0) params.set(field.name, field.value);
    else params.delete(field.name);
  }
  params.delete(opportunityType.name);
  if (!opportunityType.disabled) {
    for (const type of selectedOpportunityTypes(opportunityType)) params.append(opportunityType.name, type);
  }
  for (const toggle of switches) {
    if (toggle.checked) params.set(toggle.name, '1');
    else params.delete(toggle.name);
  }
  const lead = normalizedLead(minimumLead.value);
  if (lead > 0) {
    params.set(minimumLead.name, String(lead));
    params.set(leadUnit.name, leadUnit.value);
  } else {
    params.delete(minimumLead.name);
    params.delete(leadUnit.name);
  }
}

function listingsUrl(target = page) {
  const url = new URL(window.location.href);
  writeFilterParams(url.searchParams);
  writePaging(url.searchParams, target, Number(pageSize.value));
  return url;
}

function stateToUrl() {
  const url = listingsUrl();
  if (url.href !== window.location.href) history.replaceState(null, '', url);
}

function updateAlertLinks() {
  const url = new URL('alerts.html', window.location.href);
  writeFilterParams(url.searchParams);
  for (const link of alertLinks) link.href = url.href;
  const schedule = new URL('calendar.html', window.location.href);
  if (activeFilters()) {
    schedule.search = url.search;
    schedule.searchParams.delete('mode');
    if (opportunityMode.checked) schedule.searchParams.set('opportunities', '1');
  }
  calendarLink.href = schedule.href;
}

function activeFilters() {
  return Boolean(interests.selected().length || query.value.trim() || fields.some((field) => !field.disabled && field.selectedIndex > 0)
    || (!opportunityType.disabled && selectedOpportunityTypes(opportunityType).length)
    || switches.some((field) => field.checked) || leadDays());
}

function getDateWindow(today, range) {
  const offset = dateOffsets[range];
  if (Number.isInteger(offset)) return [today, shiftDate(today, offset)];
  if (range === 'weekend') {
    const weekday = dateFromKey(today).getUTCDay();
    if (weekday === 0) return [today, today];
    if (weekday === 6) return [today, shiftDate(today, 1)];
    return [shiftDate(today, 6 - weekday), shiftDate(today, 7 - weekday)];
  }
  return [today, null];
}

function getMatches() {
  const now = new Date();
  const today = key(now);
  const [start, end] = getDateWindow(today, dateRange.value);
  const lead = leadDays();
  const earliestStart = lead ? shiftDate(today, lead) : '';
  const terms = normalize(query.value.trim()).split(/\s+/).filter(Boolean);
  const types = selectedOpportunityTypes(opportunityType);
  const focus = interests.selected();
  const matches = records.filter((event) =>
    event.lastDay >= start
    && (!end || event.firstDay <= end)
    && (!earliestStart || event.firstDay >= earliestStart)
    && (event.allDay || !event.startsAt || (event.endsAt || event.startsAt) >= now.getTime())
    && matchesFocus(event, focus)
    && matchesCampus(event, campus.value)
    && matchesRegion(event, region.value)
    && (calendarMode.checked || matchesOpportunity(event.opportunity, types))
    && (category.disabled || !category.value || event.category === category.value)
    && (price.value === 'all' || event.price === price.value)
    && (!accessibility.checked || event.verifiedAccess)
    && (!seasonal.checked || event.verifiedSeasonal)
    && (!social.checked || event.discoveryPlatform)
    && terms.every((term) => event.searchText.includes(term)),
  );
  const upcoming = [];
  const ongoing = [];
  for (const event of matches) {
    if (event.firstDay < today) ongoing.push(event);
    else upcoming.push(event);
  }
  ongoing.sort((left, right) => left.lastDay.localeCompare(right.lastDay));
  if (calendarMode.checked) return upcoming.concat(ongoing);

  const activeVisits = [];
  const otherOngoing = [];
  for (const event of ongoing) {
    if (event.opportunity.status === 'drive-through-visit') activeVisits.push(event);
    else otherOngoing.push(event);
  }
  return activeVisits.concat(upcoming, otherOngoing);
}

function safeLink(value) {
  try {
    const url = new URL(value);
    return (url.protocol === 'https:' || url.protocol === 'http:') && !url.username && !url.password ? url.href : '';
  } catch {
    return '';
  }
}

function setText(parent, selector, value) {
  const node = parent.querySelector(selector);
  node.textContent = value || '';
  node.hidden = !value;
  return node;
}

function cardDate(event, ongoing) {
  if (ongoing) return 'Ongoing through ' + shortDate.format(dateFromKey(event.lastDay));
  const date = displayDate.format(dateFromKey(event.firstDay));
  const start = event.startsAt && !event.allDay ? displayTime.format(event.startsAt) : '';
  if (event.lastDay !== event.firstDay) {
    return date + ' to ' + displayDate.format(dateFromKey(event.lastDay));
  }
  if (!start) return date;
  const end = event.endsAt && !event.allDay ? displayTime.format(event.endsAt) : '';
  return date + ' · ' + start + (end ? '–' + end : '');
}

function limitedText(value, maximum) {
  const text = typeof value === 'string' ? value.replace(/\s+/g, ' ').trim() : '';
  if (text.length <= maximum) return text;
  const excerpt = text.slice(0, maximum).replace(/\s\S*$/, '');
  return excerpt.trim() + '…';
}

function renderEvent(event, today, saved) {
  const card = template.content.cloneNode(true);
  const ongoing = event.firstDay < today;
  const date = dateFromKey(ongoing ? event.lastDay : event.firstDay);
  if (ongoing) card.querySelector('.date-tile').classList.add('end-date');
  setText(card, '.month', tileMonth.format(date).replace('.', ''));
  setText(card, '.day', String(date.getUTCDate()));
  const type = eventTypeBadge(event);
  type.classList.add('category');
  card.querySelector('.category').replaceWith(type);
  const priceTag = setText(card, '.price-tag', admissionLabels[event.price]);
  priceTag.classList.toggle('is-free', event.price === 'free');

  const url = safeLink(event.url);
  const link = card.querySelector('.event-link');
  setText(card, '.event-title', event.title);
  if (url) {
    link.href = url;
    link.rel = 'noopener noreferrer';
  } else {
    const title = document.createElement('span');
    title.textContent = event.title;
    link.replaceWith(title);
  }

  setText(card, '.event-date', cardDate(event, ongoing));
  if (!calendarMode.checked) setText(card, '.event-planning', leadTimeLabel(event));
  setText(card, '.event-place', eventPlace(event));
  setText(card, '.event-description', limitedText(event.description, 145));

  const features = card.querySelector('.event-features');
  const access = event.accessLabels.length ? event.accessLabels : event.verifiedAccess ? ['Accessibility details'] : [];
  const season = event.seasonalLabels.length ? event.seasonalLabels : event.verifiedSeasonal && event.category !== 'seasonal' ? ['Seasonal'] : [];
  const topics = eventFocusLabels(event);
  const otherLabels = event.winterHoliday || topics.includes('Seasonal') ? [] : season;
  for (const label of [...topics.filter((tag) => !event.winterHoliday || tag !== 'Seasonal'), ...access, ...otherLabels]) {
    const badge = document.createElement('span');
    badge.className = 'feature-tag';
    badge.textContent = label;
    features.append(badge);
  }
  if (event.opportunity) renderOpportunity(card, event.opportunity);
  renderContacts(card, publicContacts(event));
  const source = setText(card, '.event-source', event.sourceName ? 'Source: ' + event.sourceName : '');
  if (event.sourceName && safeLink(event.sourceUrl)) {
    const sourceLink = document.createElement('a');
    sourceLink.href = safeLink(event.sourceUrl);
    sourceLink.rel = 'noopener noreferrer';
    sourceLink.textContent = event.sourceName;
    source.replaceChildren('Source: ', sourceLink);
  }
  const announcement = safeLink(event.discoveryUrl);
  if (announcement && announcement !== safeLink(event.sourceUrl) && !event.sourceName.includes(event.discoveryPlatform)) {
    const discoveryLink = document.createElement('a');
    discoveryLink.href = announcement;
    discoveryLink.rel = 'noopener noreferrer';
    discoveryLink.textContent = limitedText(event.discoveryPlatform, 30) + ' listing';
    source.append(' · ', discoveryLink);
  }
  wireEventActions(card, event, saved.has(event.id));
  return card;
}

function renderOpportunity(card, opportunity) {
  const panel = card.querySelector('.opportunity-info');
  const link = panel.querySelector('.opportunity-link');
  panel.hidden = false;
  setText(panel, '.opportunity-label', opportunity.label);
  setText(panel, '.opportunity-detail', opportunity.detail);
  link.hidden = !opportunity.actionUrl;
  if (opportunity.actionUrl) {
    link.href = opportunity.actionUrl;
    link.rel = 'noopener noreferrer';
    setText(link, '.opportunity-action', opportunity.actionText);
  }
}

function renderContacts(card, contacts) {
  if (!contacts.length) return;
  const details = card.querySelector('.verified-contacts');
  const contactList = details.querySelector('ul');
  details.hidden = false;
  for (const contact of contacts) {
    const row = document.createElement('li');
    const label = document.createElement('strong');
    label.textContent = [contact.name, contact.role].filter(Boolean).join(' · ') || 'Organizer contact';
    row.append(label);
    if (contact.email) {
      const link = document.createElement('a');
      link.href = 'mailto:' + contact.email;
      link.textContent = contact.email;
      row.append(link);
    }
    if (contact.phone) {
      const phone = document.createElement('span');
      phone.textContent = contact.phone;
      row.append(phone);
    }
    if (contact.url) {
      const link = document.createElement('a');
      link.href = contact.url;
      link.rel = 'noopener noreferrer';
      link.textContent = 'Contact page ↗';
      row.append(link);
    }
    contactList.append(row);
  }
}

function updateSaveButton(button, saved) {
  button.setAttribute('aria-pressed', String(saved));
  button.textContent = saved ? 'Saved' : 'Save event';
  button.setAttribute('aria-label', button.textContent + ': ' + button.dataset.eventTitle);
}

function wireEventActions(card, event, saved) {
  const save = card.querySelector('.save-event');
  const copy = card.querySelector('.copy-event');
  const feedback = card.querySelector('.action-feedback');
  const announce = (text) => {
    cardActionStatus.textContent = text;
    feedback.textContent = text;
    feedback.hidden = !text;
  };
  save.dataset.eventId = event.id;
  save.dataset.eventTitle = event.title;
  copy.setAttribute('aria-label', 'Copy event info: ' + event.title);
  updateSaveButton(save, saved);
  save.addEventListener('click', () => {
    try {
      updateSaveButton(save, toggleSaved(event));
      announce('');
    } catch {
      announce('The saved list is unavailable in this browser.');
    }
  });
  copy.addEventListener('click', async () => {
    try {
      await copyEvent(event);
      announce('Event info copied.');
    } catch {
      announce('Could not copy the event info.');
    }
  });
}

function showMessage(title, detail, action, callback) {
  const heading = document.createElement('h3');
  const description = document.createElement('p');
  heading.textContent = title;
  description.textContent = detail;
  message.replaceChildren(heading, description);
  if (action) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'text-button';
    button.textContent = action;
    button.addEventListener('click', callback);
    message.append(button);
  }
  message.hidden = false;
}

function drawPageLinks() {
  const compact = compactPages.matches;
  $('#page-position').textContent = compact ? page + ' of ' + pages : 'Page ' + number.format(page) + ' of ' + number.format(pages);
  $('#page-jump').hidden = pages <= (compact ? 3 : 7);
  const links = pageLinks(page, pages, compact).map(target => {
    if (target === null) {
      const gap = document.createElement('span');
      gap.textContent = '…';
      gap.setAttribute('aria-hidden', 'true');
      return gap;
    }
    const link = document.createElement('a');
    const url = listingsUrl(target);
    url.hash = 'event-results';
    link.href = url.href;
    link.dataset.page = target;
    link.textContent = String(target);
    link.setAttribute('aria-label', 'Page ' + number.format(target));
    if (target === page) link.setAttribute('aria-current', 'page');
    return link;
  });
  $('#page-links').replaceChildren(...links);
}

function updatePagination(total) {
  const bounds = pageBounds(total, page, Number(pageSize.value));
  ({page, pages} = bounds);
  $('#page-options').hidden = total === 0;
  pagination.hidden = $('#page-stepper').hidden = pages === 1;
  for (const button of document.querySelectorAll('#event-results [data-step]')) {
    button.disabled = button.dataset.step === '-1' ? page === 1 : page === pages;
  }
  pageNumber.value = String(page);
  pageNumber.setCustomValidity('');
  $('#page-limit').textContent = 'of ' + number.format(pages);
  if (pages > 1) drawPageLinks();
  return bounds;
}

function renderResults() {
  resultTitle.textContent = calendarMode.checked
    ? (campus.value && campus.value !== 'exclude' ? 'Upcoming campus events' : 'Upcoming events')
    : 'Upcoming opportunities';
  const filtered = activeFilters();
  clearFilters.hidden = !filtered;
  updateAlertLinks();
  if (!feed) return;

  const matches = getMatches();
  interests.showCount(matches.length, () => {
    const results = $('#event-results');
    results.focus({preventScroll: true});
    results.scrollIntoView({block: 'start'});
  });
  const {start, end} = updatePagination(matches.length);
  const shown = matches.slice(start, end);
  const unit = calendarMode.checked ? ['event', 'events'] : ['opportunity', 'opportunities'];
  const range = pages > 1 ? ' · Showing ' + number.format(start + 1) + '–' + number.format(end) : '';
  count.textContent = number.format(matches.length) + ' ' + unit[Number(matches.length !== 1)] + range;
  const today = key();
  const saved = savedIds();
  list.replaceChildren(...shown.map((event) => renderEvent(event, today, saved)));
  message.hidden = Boolean(matches.length);
  if (!matches.length) {
    showMessage(
      filtered ? 'No matching listings' : calendarMode.checked ? 'No upcoming events in the current feed' : 'No upcoming opportunities in the current feed',
      filtered ? 'Try a different keyword, a wider date range, or fewer filters.' : 'Browse the public calendars below for more listings.',
      filtered ? 'Clear filters' : calendarMode.checked ? '' : 'Browse all events',
      () => {
        if (filtered) form.reset();
        else {
          selectMode('calendar');
          applyFilters();
        }
        query.focus();
      },
    );
  }
}

function renderSources(sources) {
  const sourceList = $('#source-list');
  $('#source-count').textContent = '(' + number.format(sources.length) + ')';
  sourceList.replaceChildren();
  if (!sources.length) {
    const item = document.createElement('li');
    item.textContent = 'No source information is available.';
    sourceList.append(item);
  }
  for (const source of sources) {
    const item = document.createElement('li');
    const sourceUrl = safeLink(source.page || source.url);
    const name = document.createElement(sourceUrl ? 'a' : 'strong');
    name.textContent = source.name || source.id || 'Calendar';
    if (sourceUrl) name.href = sourceUrl;
    const status = document.createElement('span');
    const details = [source.municipality || source.region];
    if (Number.isInteger(source.eventCount)) details.push(number.format(source.eventCount) + (source.eventCount === 1 ? ' event' : ' events'));
    if (source.backup) details.push('Checked via ' + source.backup);
    if (source.status === 'stale') {
      const checked = new Date(source.lastSuccessAt);
      details.push(Number.isFinite(checked.getTime()) ? 'Last checked ' + freshnessDate.format(checked) : 'Using previous listings');
    }
    if (source.status === 'unavailable') details.push('Temporarily unavailable');
    if (source.status === 'listed') details.push('Organizer page');
    status.textContent = details.filter(Boolean).join(' · ');
    item.append(name, status);
    sourceList.append(item);
  }
}

function renderFreshness(data) {
  const refreshed = new Date(data.updatedAt || data.generatedAt || '');
  if (Number.isFinite(refreshed.getTime())) {
    const stale = Date.now() - refreshed.getTime() > dayMs * 1.5;
    freshness.textContent = 'Updated ' + freshnessDate.format(refreshed);
    freshness.hidden = false;
    freshness.classList.toggle('stale', stale);
    if (stale) {
      warning.textContent = 'The calendar has not refreshed recently. Check the organizer before making plans.';
      warning.hidden = false;
      return;
    }
  }
  const calendars = data.sources.filter((source) => source.status !== 'listed');
  const current = calendars.filter((source) => source.status === 'ok').length;
  const previous = calendars.filter((source) => source.status === 'stale').length;
  const unavailable = calendars.length - current - previous;
  warning.hidden = current === calendars.length;
  if (!warning.hidden) {
    const details = document.createElement('a');
    details.href = '#sources';
    details.textContent = 'View sources';
    details.addEventListener('click', () => { document.querySelector('#sources details').open = true; });
    const stats = [current + ' calendars updated', previous && previous + ' using earlier listings',
      unavailable && unavailable + ' unavailable'].filter(Boolean);
    warning.replaceChildren(stats.join(' · ') + ' · ', details);
  }
}

function preserveInitialFragment() {
  const fragment = window.location.hash;
  if (fragment !== '#email-alerts' && fragment !== '#sources' && fragment !== '#event-results') return () => {};

  const target = $(fragment);
  const cancellation = new AbortController();
  const stop = (event) => {
    const pageFocus = event.type === 'focusin' && (event.target === target || event.target === document.body);
    if (event.isTrusted && !pageFocus) cancellation.abort();
  };
  for (const type of ['keydown', 'pointerdown', 'touchstart', 'wheel', 'focusin', 'hashchange']) {
    window.addEventListener(type, stop, { capture: true, passive: true, signal: cancellation.signal });
  }

  return () => requestAnimationFrame(() => {
    const stillRequested = !cancellation.signal.aborted && window.location.hash === fragment;
    cancellation.abort();
    if (stillRequested) target.scrollIntoView({ block: 'start', behavior: 'instant' });
  });
}

async function loadEvents() {
  count.textContent = 'Loading listings…';
  message.hidden = true;
  list.setAttribute('aria-busy', 'true');
  try {
    const response = await fetch('data/events.json', { cache: 'no-cache' });
    if (!response.ok) throw new Error('Event feed is unavailable');
    const data = await response.json();
    if (!Array.isArray(data.events) || !Array.isArray(data.sources)) throw new Error('Invalid event feed');
    data.sources = data.sources.filter((source) => source && typeof source === 'object');
    const sourceMap = new Map(data.sources.map((source) => [source.id, source]));
    records = data.events.map((event) => prepareEvent(event, sourceMap)).filter(Boolean).sort(
      (left, right) => left.firstDay.localeCompare(right.firstDay) || left.startsAt - right.startsAt || left.title.localeCompare(right.title),
    );
    for (const id of new Set(records.map((event) => event.category))) {
      if (!Array.from(category.options).some((option) => option.value === id)) {
        category.add(new Option(id, id));
      }
    }
    const categoryInUrl = new URLSearchParams(window.location.search).get(category.name);
    if (Array.from(category.options).some((option) => option.value === categoryInUrl)) {
      category.value = categoryInUrl;
    }
    feed = data;
    renderFreshness(data);
    renderSources(data.sources);
    renderResults();
    // Clamp stale or malformed page links after the feed is available.
    const url = new URL(window.location.href);
    writePaging(url.searchParams, page, Number(pageSize.value));
    if (url.href !== window.location.href) history.replaceState(null, '', url);
  } catch {
    count.textContent = 'Listings are temporarily unavailable';
    $('#source-list').firstElementChild.textContent = 'Calendar sources are temporarily unavailable.';
    showMessage('Could not load listings', 'Please try again in a moment.', 'Retry', loadEvents);
  } finally {
    list.setAttribute('aria-busy', 'false');
  }
}

function applyFilters() {
  clearTimeout(searchTimer);
  page = 1;
  stateToUrl();
  renderResults();
}

viewMode.addEventListener('change', () => {
  updateModeFields();
  applyFilters();
});
for (const link of document.querySelectorAll('a[data-view]')) {
  link.addEventListener('click', (event) => {
    if (event.button || event.metaKey || event.ctrlKey || event.altKey || event.shiftKey) return;
    event.preventDefault();
    selectMode(link.dataset.view);
    applyFilters();
    history.replaceState(null, '', '#explore');
    explore.focus({ preventScroll: true });
    explore.scrollIntoView();
  });
}
form.addEventListener('submit', (event) => {
  event.preventDefault();
  applyFilters();
});
form.addEventListener('input', (event) => {
  if (event.target === minimumLead) {
    applyFilters();
    return;
  }
  if (event.target !== query) return;
  updateAlertLinks();
  clearTimeout(searchTimer);
  searchTimer = setTimeout(applyFilters, 140);
});
form.addEventListener('change', (event) => {
  if ((event.target === campus && campus.value && campus.value !== 'exclude') ||
      (event.target.value === 'orientation' && event.target.checked)) selectMode('calendar');
  if ([minimumLead, leadUnit].includes(event.target)) setLead(minimumLead.value);
  if (event.target !== query) applyFilters();
});
form.addEventListener('reset', () => {
  requestAnimationFrame(() => {
    setLead(0);
    syncOpportunityTypes();
    applyFilters();
    query.focus();
  });
});
function goToPage(target) {
  clearTimeout(searchTimer);
  page = target;
  renderResults();
  const url = listingsUrl();
  url.hash = 'event-results';
  if (url.href !== window.location.href) history.pushState(null, '', url);
  const results = $('#event-results');
  results.focus({ preventScroll: true });
  results.scrollIntoView({ block: 'start' });
}

pageSize.addEventListener('change', () => goToPage(1));
for (const button of document.querySelectorAll('#event-results [data-step]')) {
  button.addEventListener('click', () => goToPage(page + Number(button.dataset.step)));
}
$('#page-links').addEventListener('click', (event) => {
  const link = event.target.closest('a[data-page]');
  if (!link || event.button || event.metaKey || event.ctrlKey || event.altKey || event.shiftKey) return;
  event.preventDefault();
  goToPage(Number(link.dataset.page));
});
pageNumber.addEventListener('input', () => {
  const value = Number(pageNumber.value);
  pageNumber.setCustomValidity(Number.isInteger(value) && value >= 1 && value <= pages
    ? '' : 'Enter a page from 1 to ' + number.format(pages) + '.');
});
$('#page-jump').addEventListener('submit', (event) => {
  event.preventDefault();
  goToPage(Number(pageNumber.value));
});
compactPages.addEventListener('change', () => {
  if (pages > 1) drawPageLinks();
});
window.addEventListener('popstate', () => {
  clearTimeout(searchTimer);
  stateFromUrl();
  renderResults();
});
window.addEventListener('storage', (event) => {
  if (event.key !== null && event.key !== savedStorageKey) return;
  const saved = savedIds();
  for (const button of list.querySelectorAll('.save-event')) {
    updateSaveButton(button, saved.has(button.dataset.eventId));
  }
});
stateFromUrl();
updateAlertLinks();
const restoreInitialFragment = preserveInitialFragment();
loadEvents().finally(restoreInitialFragment);
