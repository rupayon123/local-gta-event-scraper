import { focusControls } from './focus-controls.js';
import { populateCampuses, matchesCampus, matchesRegion, campusLabel } from './campus.js';
import { FOCUS_LABELS, matchesFocus, extraKeywords, matchesOpportunity, EVENT_FORMATS } from './event-focus.js';
import { dateKey, formatEventBrief, safeWebUrl } from './event-tools.js';
import { eventTypeBadge } from './event-type-icons.js';
import { enhanceOpportunityTypes, selectedOpportunityTypes } from './opportunity-types.js';

const interests = focusControls(document.querySelector('.event-focus'));
const form = document.querySelector('#subscription-form');
const fields = form.elements;
const endpoint = form.getAttribute('action');
const email = fields.namedItem('email');
const cadence = fields.namedItem('cadence');
const lead = fields.namedItem('lead');
const leadUnit = fields.namedItem('unit');
const category = fields.namedItem('category');
const campus = fields.namedItem('campus');
populateCampuses(campus);
const query = fields.namedItem('q');
const opportunityType = fields.namedItem('type');
const syncOpportunityTypes = enhanceOpportunityTypes(opportunityType);
const submit = document.querySelector('#subscribe-button');
const status = document.querySelector('#subscription-status');
const capacityCount = document.querySelector('#capacity-count');
const capacityHelp = document.querySelector('#capacity-help span');
const alternatives = document.querySelector('#alert-alternatives');
const retry = document.querySelector('#subscription-retry');
const privacy = document.querySelector('#subscription-privacy');
const sendTest = document.querySelector('#send-test-email');
const previewButton = document.querySelector('#test-email-update');
const preview = document.querySelector('#alert-preview');
const previewStatus = document.querySelector('#preview-status');
const previewContent = document.querySelector('#preview-content');

const fullDay = 86_400_000;
const dateOnly = /^\d{4}-\d{2}-\d{2}$/;
const dateOffsets = { today: 0, week: 6, 'two-weeks': 13, 'four-weeks': 27, month: 29 };
const typeLabels = new Map([...opportunityType.options].map((option) => [option.value, option.textContent.trim()]));
const opportunityStatuses = new Set(['organizer-invites', 'review', 'drive-through-visit']);
let previewVersion = 0;

const schedules = {
  daily: 'Daily',
  weekly: 'Weekly on Mondays',
  monthly: 'Monthly on the first day',
};

function selectMode() {
  const calendar = fields.namedItem('mode').value === 'calendar';
  category.disabled = !calendar;
  opportunityType.disabled = calendar;
  document.querySelector('#event-category-field').hidden = !calendar;
  document.querySelector('#opportunity-type-field').hidden = calendar;
  syncOpportunityTypes();
}

function updateLeadLimit() {
  lead.max = leadUnit.value === 'weeks' ? '52' : '365';
  if (lead.valueAsNumber > Number(lead.max)) lead.value = lead.max;
}

function prefillFilters() {
  const params = new URLSearchParams(window.location.search);
  for (const name of ['region', 'date', 'category', 'price', 'campus', 'unit', 'cadence']) {
    const field = fields.namedItem(name);
    const value = params.get(name);
    if (Array.from(field.options).some((option) => option.value === value)) field.value = value;
  }
  interests.restore(params);
  const requestedTypes = new Set(params.getAll('type'));
  for (const option of opportunityType.options) option.selected = requestedTypes.has(option.value);
  query.value = (params.get('q') || '').slice(0, query.maxLength);
  if (params.get('mode') === 'calendar') fields.namedItem('mode').value = 'calendar';
  for (const name of ['accessibility', 'seasonal', 'social']) {
    fields.namedItem(name).checked = params.get(name) === '1';
  }
  const startingLead = Number(params.get('lead'));
  if (Number.isFinite(startingLead)) lead.value = String(Math.max(0, Math.trunc(startingLead)));
  selectMode();
  updateLeadLimit();
}

function report(message, state = '') {
  status.textContent = message;
  status.dataset.state = state;
}

function showCapacity(capacity) {
  const { limit, remaining } = capacity ?? {};
  if (!Number.isSafeInteger(limit) || limit < 1 || !Number.isSafeInteger(remaining)
      || remaining < 0 || remaining > limit) return;
  const full = capacity.full === true || remaining === 0;
  capacityCount.parentElement.dataset.full = String(full);
  capacityCount.textContent = full ? `List full · ${limit} subscribers`
    : `${remaining} of ${limit} spots open`;
  document.querySelector('#alert-intro').hidden = full;
  alternatives.hidden = !full;
  document.querySelector('#subscribe-label').textContent = full ? 'Subscribed email address' : 'Email address';
  submit.textContent = full ? 'Send update link' : 'Send confirmation link';
  capacityHelp.textContent = full
    ? 'The list is full. Existing subscribers can still change settings and send tests.'
    : `We limit alerts to ${limit} confirmed subscribers to keep delivery free.`;
}

async function readAvailability() {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 6500);
  try {
    const response = await fetch(endpoint, {cache: 'no-store', redirect: 'error', signal: controller.signal});
    const result = response.ok && await response.json();
    if (result?.enabled === true || result?.available === true) {
      showCapacity(result.capacity);
      return true;
    }
  } catch {
    // A failed background refresh must leave confirmation feedback intact.
  } finally {
    clearTimeout(timeout);
  }
  return false;
}

async function checkAvailability() {
  const wasFocused = document.activeElement === retry;
  retry.disabled = true;
  report('Checking email alert availability…');
  let available = await readAvailability();
  // Only retry the read-only health check, never a subscription or test send.
  if (!available) {
    await new Promise((resolve) => setTimeout(resolve, 650));
    available = await readAvailability();
  }
  email.disabled = !available;
  submit.disabled = sendTest.disabled = !available;
  privacy.hidden = !available;
  retry.hidden = available;
  retry.disabled = false;
  report(available ? 'Your settings take effect after you confirm by email.' : 'Email signup is temporarily unavailable. You can still preview an email.');
  if (available && wasFocused && (document.activeElement === retry || document.activeElement === document.body)) {
    email.focus();
  }
}

function selectedFilters() {
  const region = fields.namedItem('region').value;
  return {
    query: query.value.trim(),
    focus: interests.selected(),
    regions: region ? [region] : [],
    campus: campus.value,
    categories: !category.disabled && category.value ? [category.value] : [],
    mode: fields.namedItem('mode').value,
    cadence: cadence.value,
    opportunityTypes: opportunityType.disabled ? [] : selectedOpportunityTypes(opportunityType),
    price: fields.namedItem('price').value,
    accessibility: fields.namedItem('accessibility').checked,
    seasonal: fields.namedItem('seasonal').checked,
    social: fields.namedItem('social').checked,
    dateRange: fields.namedItem('date').value,
    minLeadDays: (lead.valueAsNumber || 0) * (leadUnit.value === 'weeks' ? 7 : 1),
  };
}

async function fetchMatches(filters) {
  const response = await fetch('data/events.json', {cache: 'no-cache'});
  if (!response.ok) throw new Error('Event listings are unavailable.');
  const data = await response.json();
  if (!Array.isArray(data?.events)) throw new Error('Event listings are unavailable.');
  return previewMatches(data.events, filters, new Date());
}

async function subscribe(event) {
  event.preventDefault();
  if (submit.disabled) return;

  const test = event.currentTarget === sendTest;
  if (test && !form.reportValidity()) return;
  const payload = { email: email.value.trim(), filters: selectedFilters() };
  submit.disabled = sendTest.disabled = true;
  email.readOnly = true;
  report(test ? 'Finding matches for your test email…' : 'Requesting a confirmation email…');
  try {
    if (test) {
      const matches = await fetchMatches(payload.filters);
      payload.eventIds = matches.slice(0, 4).map((item) => item.id);
    }
    const response = await fetch(test ? endpoint + '/test' : endpoint, {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(payload),
      redirect: 'error',
    });
    const result = await response.json().catch(() => null);
    if (!test) void readAvailability();
    if (response.ok && result?.ok === true) {
      if (!test) email.value = '';
      report(result.message || (test ? 'Test requested for a confirmed address.' : 'Check your inbox for a link to confirm your email.'), 'success');
    } else {
      const message = typeof result?.error === 'string' ? result.error : 'Could not request a confirmation email. Try again.';
      report(message, 'error');
    }
  } catch {
    report('Could not connect to email alerts. Try again.', 'error');
  } finally {
    email.readOnly = false;
    submit.disabled = sendTest.disabled = false;
  }
}

function shiftDay(day, offset) {
  return new Date(Date.parse(day) + offset * fullDay).toISOString().slice(0, 10);
}

function dateWindow(today, range) {
  const offset = dateOffsets[range];
  if (Number.isInteger(offset)) return [today, shiftDay(today, offset)];
  if (range !== 'weekend') return [today, '9999-12-31'];
  const day = new Date(today).getUTCDay();
  if (day === 0) return [today, today];
  return [shiftDay(today, 6 - day), shiftDay(today, 7 - day)];
}

function searchText(value) {
  return value.normalize('NFKD').replace(/\p{M}/gu, '').toLocaleLowerCase('en-CA');
}

function featureLabels(value) {
  const entries = Array.isArray(value) ? value : [value];
  return entries.filter((entry) => typeof entry === 'string' && entry.trim());
}

function previewMatches(events, filters, now) {
  const today = dateKey(now);
  const [from, through] = dateWindow(today, filters.dateRange);
  const firstAllowed = filters.minLeadDays ? shiftDay(today, filters.minLeadDays) : '';
  const terms = searchText(filters.query).split(/\s+/).filter(Boolean);

  return events.filter((event) => {
    if (!event?.id || !event.title || !safeWebUrl(event.url)) return false;
    const opportunity = event.opportunity;
    if (filters.mode === 'opportunities' && (!EVENT_FORMATS.has(opportunity?.type)
        || !opportunityStatuses.has(opportunity.status)
        || !matchesOpportunity(opportunity, filters.opportunityTypes))) return false;
    if (!matchesFocus(event, filters.focus)) return false;
    if (!matchesCampus(event, filters.campus)) return false;
    if (filters.social && !event.discoveryPlatform) return false;
    if (filters.regions.length && !filters.regions.some(region => matchesRegion(event, region))) return false;
    if (filters.categories.length && !filters.categories.includes(event.category)) return false;
    if (filters.price !== 'all' && filters.price !== (event.price || 'unknown')) return false;

    const first = dateKey(event.localStartDay || event.start);
    if (!first || first < firstAllowed || first > through) return false;
    const end = dateKey(event.end);
    const statedLast = dateKey(event.localEndDay) || (end && dateOnly.test(event.end) ? shiftDay(end, -1) : end);
    const last = statedLast > first ? statedLast : first;
    if (last < from || (!event.allDay && !dateOnly.test(event.start) && Date.parse(event.end || event.start) < now)) return false;

    const access = featureLabels(event.accessibility);
    const seasons = featureLabels(event.seasonal);
    if (filters.accessibility && event.accessibility !== true && !access.length) return false;
    if (filters.seasonal && event.seasonal !== true && !seasons.length && event.category !== 'seasonal') return false;
    if (!terms.length) return true;
    const type = EVENT_FORMATS.get(opportunity?.type);
    const text = searchText([event.title, event.description, event.venue, event.municipality, event.region,
      event.category, event.sourceName || event.source, type, event.audienceKeywords, extraKeywords(event), ...access, ...seasons].filter(Boolean).join(' '));
    return terms.every((term) => text.includes(term));
  });
}

function describeSettings(filters) {
  const mode = filters.mode === 'calendar' ? 'All events' : 'Opportunities';
  const eventType = filters.mode === 'calendar' ? category.selectedOptions[0].label
    : filters.opportunityTypes.map((type) => typeLabels.get(type)).join(', ') || 'All types';
  const area = fields.namedItem('region').selectedOptions[0].label;
  const school = campusLabel(filters.campus);
  const dates = fields.namedItem('date').selectedOptions[0].label;
  const admission = fields.namedItem('price').selectedOptions[0].label;
  const refinements = [
    filters.focus.map((key) => FOCUS_LABELS.get(key)).join(', '),
    filters.query && 'Keywords “' + filters.query + '”',
    filters.price !== 'all' && admission,
    filters.accessibility && 'Access details listed',
    filters.seasonal && 'Seasonal events only',
    filters.social && 'Social listings',
    filters.minLeadDays > 0 && 'At least ' + filters.minLeadDays + (filters.minLeadDays === 1 ? ' day' : ' days') + ' to plan',
  ].filter(Boolean).join(' · ');
  return {
    events: mode + ' · ' + eventType,
    window: [area, school, dates].filter(Boolean).join(' · '),
    filters: refinements,
    schedule: schedules[filters.cadence],
  };
}

function renderSelectedSettings() {
  const settings = describeSettings(selectedFilters());
  const footer = document.querySelector('.focus-foot');
  if (!footer.querySelector('a')) {
    const link = document.createElement('a');
    link.href = '#delivery-settings';
    link.textContent = 'Delivery ↓';
    footer.append(link);
  }
  for (const [key, value] of Object.entries(settings)) {
    document.querySelector('#review-' + key).textContent = value;
  }
  document.querySelector('#review-narrowing').hidden = !settings.filters;
}

function previewEvent(event, now) {
  const brief = formatEventBrief(event, now);
  if (!brief) return null;
  const article = document.createElement('article');
  article.className = 'preview-event';
  const heading = document.createElement('h3');
  const link = document.createElement('a');
  link.href = safeWebUrl(event.url);
  link.textContent = event.title;
  const body = document.createElement('p');
  body.textContent = brief.slice(brief.indexOf('\n') + 1);
  heading.append(link);
  article.append(heading, eventTypeBadge(event), body);
  return article;
}

async function openPreview() {
  if (!lead.reportValidity()) return;
  const version = ++previewVersion;
  const filters = selectedFilters();
  const settings = document.createElement('p');
  settings.className = 'preview-filters';
  settings.textContent = Object.values(describeSettings(filters)).filter(Boolean).join(' · ');
  previewContent.replaceChildren(settings);
  previewStatus.textContent = 'Loading current matches…';
  preview.showModal();
  try {
    const matches = await fetchMatches(filters);
    if (!preview.open || version !== previewVersion) return;
    const now = new Date();
    if (!matches.length) {
      previewStatus.textContent = 'No current events match these filters. Try a wider date range or fewer filters.';
      return;
    }
    const samples = matches.slice(0, 4).map((event) => previewEvent(event, now)).filter(Boolean);
    const subject = document.createElement('p');
    subject.className = 'preview-subject';
    subject.textContent = 'Sample subject: GTA event matches | Local GTA Event Scraper';
    previewStatus.textContent = `Showing ${samples.length} of ${matches.length.toLocaleString('en-CA')} current matches.`;
    previewContent.replaceChildren(subject, settings, ...samples);
  } catch {
    if (preview.open && version === previewVersion) {
      previewStatus.textContent = 'Could not load event listings. Close this preview and try again.';
    }
  }
}

prefillFilters();
renderSelectedSettings();
form.addEventListener('input', (event) => {
  if (event.target === query || event.target === lead) renderSelectedSettings();
});
form.addEventListener('change', (event) => {
  if (!event.target.name || event.target === email) return;
  if ((event.target === campus && campus.value && campus.value !== 'exclude') ||
      (event.target.value === 'orientation' && event.target.checked)) {
    fields.namedItem('mode').value = 'calendar';
    selectMode();
  }
  if (event.target.name === 'mode') selectMode();
  if (event.target === leadUnit) updateLeadLimit();
  renderSelectedSettings();
});
form.addEventListener('submit', subscribe);
sendTest.addEventListener('click', subscribe);
retry.addEventListener('click', checkAvailability);
previewButton.addEventListener('click', openPreview);
preview.addEventListener('close', () => previewButton.focus({ preventScroll: true }));
window.addEventListener('pageshow', (event) => {
  if (event.persisted) checkAvailability();
});
checkAvailability();
