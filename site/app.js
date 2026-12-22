const $ = (selector) => document.querySelector(selector);
const form = $('#filters');
const query = $('#query');
const region = $('#region');
const dateRange = $('#date-range');
const category = $('#category');
const price = $('#price');
const accessibility = $('#accessibility');
const seasonal = $('#seasonal');
const clearFilters = $('#reset-filters');
const count = $('#result-count');
const list = $('#event-list');
const template = $('#event-template');
const message = $('#feed-message');
const freshness = $('#freshness');
const warning = $('#feed-warning');
const pagination = $('#pagination');
const more = $('#show-more');
const summary = $('#filter-summary');
const subscriptionForm = $('#subscription-form');
const subscriptionStatus = $('#subscription-status');
const subscriptionEmail = $('#subscribe-email');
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
const fields = [region, dateRange, category, price];
const switches = [accessibility, seasonal];
let feed = null;
let records = [];
let visible = pageSize;
let searchTimer;
let subscriptionsEnabled = false;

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
    sourceName: source?.name || event.sourceName || event.source || '',
    sourceUrl: source?.page || source?.url || '',
    category: String(event.category || 'other').toLowerCase(),
    accessLabels,
    seasonalLabels,
    verifiedAccess,
    verifiedSeasonal,
    searchText: normalize([event.title, event.municipality, event.venue, event.region, event.category, event.description, source?.name, ...accessLabels, ...seasonalLabels].filter(Boolean).join(' ')),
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

function stateFromUrl() {
  const values = new URLSearchParams(window.location.search);
  query.value = (values.get(query.name) || '').slice(0, query.maxLength);
  for (const field of fields) {
    const desired = values.get(field.name);
    field.selectedIndex = Math.max(0, Array.from(field.options).findIndex(({ value }) => desired === value));
  }
  for (const toggle of switches) toggle.checked = values.get(toggle.name) === '1';
}

function stateToUrl() {
  const url = new URL(window.location.href);
  if (query.value.trim()) url.searchParams.set(query.name, query.value.trim());
  else url.searchParams.delete(query.name);
  for (const field of fields) {
    if (field.selectedIndex > 0) url.searchParams.set(field.name, field.value);
    else url.searchParams.delete(field.name);
  }
  for (const toggle of switches) {
    if (toggle.checked) url.searchParams.set(toggle.name, '1');
    else url.searchParams.delete(toggle.name);
  }
  if (url.href !== window.location.href) history.replaceState(null, '', url);
}

function activeFilters() {
  return Boolean(query.value.trim() || fields.some((field) => field.selectedIndex > 0) || switches.some((field) => field.checked));
}

function getDateWindow(today, range) {
  if (range === 'today') return [today, today];
  if (range === 'week') return [today, shiftDate(today, 6)];
  if (range === 'month') return [today, shiftDate(today, 29)];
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
  const terms = normalize(query.value.trim()).split(/\s+/).filter(Boolean);
  const matches = records.filter((event) =>
    event.lastDay >= start
    && (!end || event.firstDay <= end)
    && (event.allDay || !event.startsAt || (event.endsAt || event.startsAt) >= now.getTime())
    && (!region.value || event.region === region.value)
    && (!category.value || event.category === category.value)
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
  return upcoming.concat(ongoing);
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

function renderEvent(event, today) {
  const card = template.content.cloneNode(true);
  const ongoing = event.firstDay < today;
  const date = dateFromKey(ongoing ? event.lastDay : event.firstDay);
  if (ongoing) card.querySelector('.date-tile').classList.add('end-date');
  setText(card, '.month', tileMonth.format(date).replace('.', ''));
  setText(card, '.day', String(date.getUTCDate()));
  const match = Array.from(category.options).find(({ value }) => value === event.category);
  setText(card, '.category', match?.textContent || event.category);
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
  const source = setText(card, '.event-source', event.sourceName ? 'Source: ' + event.sourceName : '');
  if (event.sourceName && safeLink(event.sourceUrl)) {
    const sourceLink = document.createElement('a');
    sourceLink.href = safeLink(event.sourceUrl);
    sourceLink.rel = 'noopener noreferrer';
    sourceLink.textContent = event.sourceName;
    source.replaceChildren('Source: ', sourceLink);
  }
  return card;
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
  const selected = [];
  if (query.value.trim()) selected.push('“' + query.value.trim() + '”');
  for (const field of fields) {
    if (field.selectedIndex > 0) selected.push(field.options[field.selectedIndex].textContent.trim());
  }
  if (accessibility.checked) selected.push('Accessibility details');
  if (seasonal.checked) selected.push('Seasonal events');
  summary.textContent = selected.length ? selected.join(' · ') : 'All upcoming events across the GTA';
}

function renderResults() {
  const filtered = activeFilters();
  clearFilters.hidden = !filtered;
  updateSubscriptionSummary();
  if (!feed) return;

  const matches = getMatches();
  const shown = matches.slice(0, visible);
  count.textContent = number.format(matches.length) + (matches.length === 1 ? ' event' : ' events') + (shown.length < matches.length ? ' · Showing ' + number.format(shown.length) : '');
  const today = key();
  list.replaceChildren(...shown.map((event) => renderEvent(event, today)));
  pagination.hidden = shown.length === matches.length;
  message.hidden = Boolean(matches.length);
  if (!matches.length) {
    showMessage(
      filtered ? 'No matching events' : 'No upcoming events in the current feed',
      filtered ? 'Try a different keyword, a wider date range, or fewer filters.' : 'Explore the public calendars below for more listings.',
      filtered ? 'Clear filters' : '',
      () => {
        form.reset();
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
  count.textContent = 'Loading upcoming events…';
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
    count.textContent = 'Events are temporarily unavailable';
    $('#source-list').firstElementChild.textContent = 'Calendar sources are temporarily unavailable.';
    showMessage('Could not load events', 'Please try again in a moment.', 'Retry', loadEvents);
  } finally {
    list.setAttribute('aria-busy', 'false');
  }
}

async function checkSubscriptionService() {
  try {
    const response = await fetch('/api/subscriptions', { cache: 'no-store' });
    if (!response.ok) throw new Error('Alerts unavailable');
    const status = await response.json();
    subscriptionsEnabled = status.available === true || status.enabled === true;
  } catch {
    subscriptionsEnabled = false;
  }
  $('#subscription-privacy').hidden = !subscriptionsEnabled;
  subscriptionEmail.disabled = !subscriptionsEnabled;
  subscriptionButton.disabled = !subscriptionsEnabled;
  subscriptionStatus.textContent = subscriptionsEnabled ? 'We’ll send a link to confirm your email address.' : 'Email alerts are unavailable on this deployment.';
}

async function subscribe(event) {
  event.preventDefault();
  if (!subscriptionsEnabled || subscriptionButton.disabled) return;
  subscriptionButton.disabled = true;
  subscriptionStatus.textContent = 'Requesting your confirmation email…';
  subscriptionStatus.classList.remove('error');
  try {
    const response = await fetch('/api/subscriptions', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        email: subscriptionEmail.value.trim(),
        filters: {
          query: query.value.trim(),
          regions: region.value ? [region.value] : [],
          categories: category.value ? [category.value] : [],
          price: price.value,
          accessibility: accessibility.checked,
          seasonal: seasonal.checked,
          dateRange: dateRange.value,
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

form.addEventListener('submit', (event) => {
  event.preventDefault();
  applyFilters();
});
form.addEventListener('input', (event) => {
  if (event.target !== query) return;
  clearTimeout(searchTimer);
  searchTimer = setTimeout(applyFilters, 140);
});
form.addEventListener('change', (event) => {
  if (event.target !== query) applyFilters();
});
form.addEventListener('reset', () => {
  requestAnimationFrame(() => {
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
subscriptionForm.addEventListener('submit', subscribe);
stateFromUrl();
updateSubscriptionSummary();
loadEvents();
checkSubscriptionService();
