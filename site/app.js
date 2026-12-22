import { copyEvent, leadTimeLabel, publicContacts, savedIds, savedStorageKey, toggleSaved } from './event-tools.js';

const $ = (selector) => document.querySelector(selector);
const form = $('#filters');
const query = $('#query');
const region = $('#region');
const dateRange = $('#date-range');
const category = $('#category');
const opportunityType = $('#opportunity-type');
const viewMode = $('#view-mode');
const opportunityMode = $('#mode-opportunities');
const calendarMode = $('#mode-calendar');
const explore = $('#explore');
const resultTitle = $('#result-title');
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
const more = $('#show-more');
const summary = $('#filter-summary');
const subscriptionForm = $('#subscription-form');
const subscriptionPrivacy = $('#subscription-privacy');
const subscriptionStatus = $('#subscription-status');
const subscriptionEmail = $('#subscribe-email');
const subscriptionCadence = $('#subscribe-cadence');
const subscriptionButton = $('#subscribe-button');
const timezone = 'America/Toronto';
const dayMs = 86400000;
const pageSize = 18;
const dateOnly = /^\d{4}-\d{2}-\d{2}$/;
const basicDate = new Intl.DateTimeFormat('en-CA', { timeZone: timezone, year: 'numeric', month: '2-digit', day: '2-digit' });
const tileMonth = new Intl.DateTimeFormat('en-CA', { timeZone: 'UTC', month: 'short' });
const displayDate = new Intl.DateTimeFormat('en-CA', { timeZone: 'UTC', weekday: 'short', month: 'short', day: 'numeric', year: 'numeric' });
const shortDate = new Intl.DateTimeFormat('en-CA', { timeZone: 'UTC', month: 'short', day: 'numeric', year: 'numeric' });
const freshnessDate = new Intl.DateTimeFormat('en-CA', { timeZone: timezone, month: 'short', day: 'numeric' });
const displayTime = new Intl.DateTimeFormat('en-CA', { timeZone: timezone, hour: 'numeric', minute: '2-digit' });
const number = new Intl.NumberFormat('en-CA');
const admissionLabels = { free: 'Free', paid: 'Paid', unknown: 'Price unlisted' };
const fields = [region, dateRange, category, opportunityType, price];
const dateOffsets = { today: 0, week: 6, 'two-weeks': 13, 'four-weeks': 27, month: 29 };
const cadenceDescriptions = {
  daily: 'Daily updates',
  weekly: 'Weekly on Mondays',
  monthly: 'Monthly on the first day',
};
const opportunityTypes = new Map([...opportunityType.options].map((option) => [option.value, option.textContent]));
const opportunityStatuses = {
  'organizer-invites': { label: 'Organizer invites participation', action: 'See participation details' },
  review: { label: 'Confirm with organizer', action: 'Review organizer details' },
  'drive-through-visit': { label: 'Drive-through visit', action: 'See visit details' },
};
const switches = [accessibility, seasonal];
let feed = null;
let records = [];
let visible = pageSize;
let searchTimer;
let subscriptionsEnabled = false;
const subscriptionEndpoint = getSubscriptionEndpoint();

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
    sourceUrl: source?.page || source?.url || '',
    category: String(event.category || 'other').toLowerCase(),
    accessLabels,
    seasonalLabels,
    verifiedAccess,
    verifiedSeasonal,
    searchText: normalize([event.title, event.municipality, event.venue, event.region, event.category, event.description, source?.name, opportunity?.typeLabel, ...accessLabels, ...seasonalLabels].filter(Boolean).join(' ')),
  };
}

function prepareOpportunity(value, organizerPage) {
  if (!value?.type || !opportunityTypes.has(value.type) || !Object.hasOwn(opportunityStatuses, value.status)) return null;
  const status = opportunityStatuses[value.status];
  return {
    type: value.type,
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
  resultTitle.textContent = calendarMode.checked ? 'Upcoming events' : 'Upcoming opportunities';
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
  selectMode(values.get('mode'));
  query.value = (values.get(query.name) || '').slice(0, query.maxLength);
  for (const field of fields) {
    const desired = values.get(field.name);
    field.selectedIndex = Math.max(0, Array.from(field.options).findIndex(({ value }) => desired === value));
  }
  for (const toggle of switches) toggle.checked = values.get(toggle.name) === '1';
  leadUnit.value = values.get(leadUnit.name) === 'weeks' ? 'weeks' : 'days';
  setLead(values.get(minimumLead.name));
}

function stateToUrl() {
  const url = new URL(window.location.href);
  if (calendarMode.checked) url.searchParams.set('mode', 'calendar');
  else url.searchParams.delete('mode');
  if (query.value.trim()) url.searchParams.set(query.name, query.value.trim());
  else url.searchParams.delete(query.name);
  for (const field of fields) {
    if (!field.disabled && field.selectedIndex > 0) url.searchParams.set(field.name, field.value);
    else url.searchParams.delete(field.name);
  }
  for (const toggle of switches) {
    if (toggle.checked) url.searchParams.set(toggle.name, '1');
    else url.searchParams.delete(toggle.name);
  }
  const lead = normalizedLead(minimumLead.value);
  if (lead > 0) {
    url.searchParams.set(minimumLead.name, String(lead));
    url.searchParams.set(leadUnit.name, leadUnit.value);
  } else {
    url.searchParams.delete(minimumLead.name);
    url.searchParams.delete(leadUnit.name);
  }
  if (url.href !== window.location.href) history.replaceState(null, '', url);
}

function activeFilters() {
  return Boolean(query.value.trim() || fields.some((field) => !field.disabled && field.selectedIndex > 0)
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
  const matches = records.filter((event) =>
    event.lastDay >= start
    && (!end || event.firstDay <= end)
    && (!earliestStart || event.firstDay >= earliestStart)
    && (event.allDay || !event.startsAt || (event.endsAt || event.startsAt) >= now.getTime())
    && (!region.value || event.region === region.value)
    && (calendarMode.checked || (event.opportunity && (!opportunityType.value || event.opportunity.type === opportunityType.value)))
    && (category.disabled || !category.value || event.category === category.value)
    && (price.value === 'all' || event.price === price.value)
    && (!accessibility.checked || event.verifiedAccess)
    && (!seasonal.checked || event.verifiedSeasonal)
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
  const match = Array.from(category.options).find(({ value }) => value === event.category);
  setText(card, '.category', calendarMode.checked ? match?.textContent || event.category : event.opportunity?.typeLabel);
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
  const places = [...new Set([event.venue, event.municipality || event.region].filter(Boolean))];
  setText(card, '.event-place', places.join(' · '));
  setText(card, '.event-description', limitedText(event.description, 145));

  const features = card.querySelector('.event-features');
  const access = event.accessLabels.length ? event.accessLabels : event.verifiedAccess ? ['Accessibility details'] : [];
  const season = event.seasonalLabels.length ? event.seasonalLabels : event.verifiedSeasonal && event.category !== 'seasonal' ? ['Seasonal'] : [];
  for (const label of [...access, ...season]) {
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

function updateSubscriptionSummary() {
  const selected = [calendarMode.checked ? 'All events' : 'Outreach opportunities'];
  if (query.value.trim()) selected.push('“' + query.value.trim() + '”');
  for (const field of fields) {
    if (!field.disabled && (field === dateRange || field.selectedIndex > 0)) {
      selected.push(field.selectedOptions[0].textContent.trim());
    }
  }
  if (accessibility.checked) selected.push('Accessibility details');
  if (seasonal.checked) selected.push('Seasonal events');
  const lead = normalizedLead(minimumLead.value);
  if (lead) {
    const unit = lead === 1 ? leadUnit.value.slice(0, -1) : leadUnit.value;
    selected.push('At least ' + number.format(lead) + ' ' + unit + ' ahead');
  }
  selected.push(cadenceDescriptions[subscriptionCadence.value]);
  summary.textContent = selected.join(' · ');
}

function renderResults() {
  const filtered = activeFilters();
  clearFilters.hidden = !filtered;
  updateSubscriptionSummary();
  if (!feed) return;

  const matches = getMatches();
  const shown = matches.slice(0, visible);
  const unit = calendarMode.checked ? ['event', 'events'] : ['opportunity', 'opportunities'];
  count.textContent = number.format(matches.length) + ' ' + unit[Number(matches.length !== 1)] + (shown.length < matches.length ? ' · Showing ' + number.format(shown.length) : '');
  const today = key();
  const saved = savedIds();
  list.replaceChildren(...shown.map((event) => renderEvent(event, today, saved)));
  pagination.hidden = shown.length === matches.length;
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
    if (source.status === 'stale') details.push('Using previous results');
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
  if (data.sources.some((source) => source.status === 'stale' || source.status === 'unavailable')) {
    warning.textContent = 'Some calendars are temporarily unavailable. The source list shows their current status.';
    warning.hidden = false;
  } else {
    warning.hidden = true;
  }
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
  } catch {
    count.textContent = 'Listings are temporarily unavailable';
    $('#source-list').firstElementChild.textContent = 'Calendar sources are temporarily unavailable.';
    showMessage('Could not load listings', 'Please try again in a moment.', 'Retry', loadEvents);
  } finally {
    list.setAttribute('aria-busy', 'false');
  }
}

function getSubscriptionEndpoint() {
  const value = $('meta[name="subscriptions-endpoint"]')?.content;
  const fallback = new URL('/api/subscriptions', window.location.origin);
  try {
    const url = new URL(value || fallback, window.location.origin);
    if ((url.origin === fallback.origin || url.protocol === 'https:') && !url.username && !url.password
      && !url.search && !url.hash && url.pathname === fallback.pathname) return url;
  } catch {
    // The default works when the Worker and site share an origin.
  }
  return fallback;
}

async function checkSubscriptionService() {
  try {
    const response = await fetch(subscriptionEndpoint, { cache: 'no-store' });
    if (!response.ok) throw new Error('Alerts unavailable');
    const status = await response.json();
    subscriptionsEnabled = status.available === true || status.enabled === true;
  } catch {
    subscriptionsEnabled = false;
  }
  subscriptionPrivacy.href = subscriptionEndpoint.href + '/privacy';
  subscriptionPrivacy.hidden = !subscriptionsEnabled;
  subscriptionEmail.disabled = !subscriptionsEnabled;
  subscriptionButton.disabled = !subscriptionsEnabled;
  subscriptionStatus.textContent = subscriptionsEnabled ? 'We’ll send a link to confirm your email address.' : 'Email alerts are offline while sender setup is completed.';
}

async function subscribe(event) {
  event.preventDefault();
  if (!subscriptionsEnabled || subscriptionButton.disabled) return;
  subscriptionButton.disabled = true;
  subscriptionStatus.textContent = 'Requesting your confirmation email…';
  subscriptionStatus.classList.remove('error');
  try {
    const response = await fetch(subscriptionEndpoint, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        email: subscriptionEmail.value.trim(),
        filters: {
          query: query.value.trim(),
          regions: region.value ? [region.value] : [],
          categories: !category.disabled && category.value ? [category.value] : [],
          mode: calendarMode.checked ? 'calendar' : 'opportunities',
          cadence: subscriptionCadence.value,
          opportunityType: opportunityType.disabled ? '' : opportunityType.value,
          price: price.value,
          accessibility: accessibility.checked,
          seasonal: seasonal.checked,
          dateRange: dateRange.value,
          minLeadDays: leadDays(),
        },
      }),
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) {
      const details = typeof result.error === 'string' ? result.error : 'Your request could not be submitted. Please try again.';
      throw new Error(details);
    }
    subscriptionEmail.value = '';
    subscriptionStatus.textContent = result.message || 'Check your inbox for a link to confirm your email.';
  } catch (error) {
    subscriptionStatus.classList.add('error');
    subscriptionStatus.textContent = error.message;
  } finally {
    subscriptionButton.disabled = false;
  }
}

function applyFilters({ sync = true } = {}) {
  clearTimeout(searchTimer);
  visible = pageSize;
  if (sync) stateToUrl();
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
  clearTimeout(searchTimer);
  searchTimer = setTimeout(applyFilters, 140);
});
form.addEventListener('change', (event) => {
  if ([minimumLead, leadUnit].includes(event.target)) setLead(minimumLead.value);
  if (event.target !== query) applyFilters();
});
form.addEventListener('reset', () => {
  requestAnimationFrame(() => {
    setLead(0);
    applyFilters();
    query.focus();
  });
});
more.addEventListener('click', () => {
  const firstNew = visible;
  visible += pageSize;
  renderResults();
  const newItem = list.children[firstNew];
  const focus = newItem?.querySelector('a[href]') || newItem;
  if (focus) {
    if (focus === newItem) focus.tabIndex = -1;
    focus.focus();
  }
});
window.addEventListener('popstate', () => {
  stateFromUrl();
  applyFilters({ sync: false });
});
window.addEventListener('storage', (event) => {
  if (event.key !== null && event.key !== savedStorageKey) return;
  const saved = savedIds();
  for (const button of list.querySelectorAll('.save-event')) {
    updateSaveButton(button, saved.has(button.dataset.eventId));
  }
});
subscriptionForm.addEventListener('submit', subscribe);
subscriptionCadence.addEventListener('change', updateSubscriptionSummary);
stateFromUrl();
updateSubscriptionSummary();
loadEvents();
checkSubscriptionService();
