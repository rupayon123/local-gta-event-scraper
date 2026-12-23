import { attendanceLine } from './attendance.js';
import {
  copyEvent, copyText, dateKey, formatSavedBrief, leadTimeLabel, loadSaved, removeSaved, safeWebUrl, savedStorageKey,
  refreshSavedCopies, savedLinkResolver, scheduleLabel, validEmail,
} from './event-tools.js';
import { copySelection } from './copilot.js';
import { eventTypeBadge } from './event-type-icons.js';

const $ = (selector) => document.querySelector(selector);
const list = $('#saved-events');
const empty = $('#saved-empty');
const toolbar = $('#saved-toolbar');
const feedback = $('#saved-feedback');
const status = $('#saved-status');
const emailForm = $('#saved-email');
const recipientInput = $('#saved-recipient');
const sort = $('#saved-sort');
const format = $('#saved-format');
const exportButton = $('#saved-export');
const selectAll = $('#saved-select-all');
const orderKey = 'gta-events:shortlist-order:v1';
const omitted = new Set();
let customOrder = [];
let exporting = false;
let feedById;
let resolveLinks = savedLinkResolver();
let entries = [];
let loadingFeed = false;

function report(message, error = false) {
  feedback.textContent = message;
  feedback.classList.toggle('is-error', error);
}

function element(tag, className, text = '') {
  const output = document.createElement(tag);
  if (className) output.className = className;
  output.textContent = text;
  return output;
}

function action(label, className, description, handler) {
  const button = element('button', className, label);
  button.type = 'button';
  button.setAttribute('aria-label', description);
  button.addEventListener('click', handler);
  return button;
}

function currentEvent(snapshot) {
  return resolveLinks(snapshot, feedById?.get(snapshot.id));
}

// Keep the original save sequence intact so "Recently saved" still works
// after a manual reorder. New saves go at the end of an existing custom list.
function loadOrder() {
  try {
    const view = JSON.parse(localStorage.getItem(orderKey) || '{}');
    sort.value = view.sort || 'date';
    if (!sort.value) sort.value = 'date';
    customOrder = Array.isArray(view.ids) ? view.ids.filter(id => typeof id === 'string') : [];
  } catch {
    sort.value = 'date';
    customOrder = [];
  }
}

function saveOrder() {
  try {
    if (entries.length) localStorage.setItem(orderKey, JSON.stringify({ sort: sort.value, ids: customOrder }));
    else localStorage.removeItem(orderKey);
  } catch {
    report('The order changed for this visit. This browser couldn’t remember it.', true);
  }
}

function sortEntries(rows) {
  const byTitle = (a, b) => a.title.localeCompare(b.title, 'en-CA', { numeric: true });
  const byDate = (a, b) => dateKey(a.start).localeCompare(dateKey(b.start))
    || Date.parse(a.start) - Date.parse(b.start) || byTitle(a, b);
  if (sort.value === 'added') return rows.reverse();
  if (sort.value === 'title') return rows.sort(byTitle);
  if (sort.value === 'region') {
    return rows.sort((a, b) => (a.region || '').localeCompare(b.region || '') || byDate(a, b));
  }
  if (sort.value === 'custom') {
    const ranks = new Map(customOrder.map((id, rank) => [id, rank]));
    return rows.sort((a, b) => (ranks.get(a.id) ?? ranks.size) - (ranks.get(b.id) ?? ranks.size));
  }
  const past = new Set(rows.filter(row => leadTimeLabel(row) === 'Past event').map(row => row.id));
  return rows.sort((a, b) => Number(past.has(a.id)) - Number(past.has(b.id)) || byDate(a, b));
}

function selectedEntries() {
  return entries.filter(event => !omitted.has(event.id));
}

function updateSelection() {
  const count = selectedEntries().length;
  const total = entries.length;
  selectAll.checked = count === total && total > 0;
  selectAll.indeterminate = count > 0 && count < total;
  status.textContent = count + ' of ' + total + ' selected';
  exportButton.querySelector('span').textContent = exporting ? 'Preparing…'
    : count ? 'Export ' + count + (count === 1 ? ' event' : ' events') : 'Export';
  exportButton.disabled = !count || exporting;
  for (const control of [$('#saved-copy-all'), $('#saved-download'), $('#copilot-saved'), emailForm.querySelector('button')]) {
    control.disabled = !count;
  }
}

function moveItem(index, change) {
  const position = index + change;
  if (position < 0 || position >= entries.length) return;
  const [moved] = entries.splice(index, 1);
  entries.splice(position, 0, moved);
  sort.value = 'custom';
  customOrder = entries.map(row => row.id);
  sort.querySelector('[value="custom"]').disabled = false;
  list.replaceChildren(...entries.map(renderCard));
  report('Moved ' + moved.title + ' to position ' + (position + 1) + ' of ' + entries.length + '.');
  saveOrder();
  const item = list.children[position];
  const preferred = item.querySelector(change < 0 ? '.saved-move-up' : '.saved-move-down');
  (preferred.disabled ? item.querySelector('.saved-reorder button:not(:disabled)') : preferred).focus();
}

function moveButton(event, index, change) {
  const direction = change < 0 ? 'up' : 'down';
  const button = action('', 'saved-move-' + direction, 'Move ' + event.title + ' ' + direction,
    () => moveItem(index, change));
  button.title = 'Move ' + direction;
  button.disabled = index + change < 0 || index + change >= entries.length;
  const icon = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  icon.setAttribute('viewBox', '0 0 24 24');
  icon.setAttribute('width', 18);
  icon.setAttribute('height', 18);
  icon.setAttribute('aria-hidden', 'true');
  const path = document.createElementNS(icon.namespaceURI, 'path');
  path.setAttribute('fill', 'none');
  path.setAttribute('stroke', 'currentColor');
  path.setAttribute('stroke-width', '1.8');
  path.setAttribute('stroke-linecap', 'round');
  path.setAttribute('stroke-linejoin', 'round');
  path.setAttribute('d', change < 0 ? 'M12 20V4m-7 7 7-7 7 7' : 'M12 4v16m-7-7 7 7 7-7');
  icon.append(path);
  button.append(icon);
  return button;
}

function renderCard(event, index) {
  const card = element('li', 'saved-item');
  const detail = element('div');
  card.dataset.eventId = event.id;
  const toggle = element('label', 'saved-toggle');
  const choice = element('input', 'saved-select');
  choice.type = 'checkbox';
  choice.checked = !omitted.has(event.id);
  const label = leadTimeLabel(event) || 'Include event';
  choice.setAttribute('aria-label', label + ' · Include ' + event.title);
  choice.addEventListener('change', () => {
    if (choice.checked) omitted.delete(event.id);
    else omitted.add(event.id);
    report('');
    updateSelection();
  });
  toggle.append(choice, element('span', 'saved-lead', label));
  detail.append(toggle);

  const heading = element('h3');
  const url = safeWebUrl(event.url);
  if (url) {
    const link = element('a', null, event.title);
    link.href = url;
    heading.append(link);
  } else heading.textContent = event.title;
  detail.append(heading, eventTypeBadge(event), element('p', null, scheduleLabel(event)), attendanceLine(event));

  if (event.campus && !event.venue?.includes(event.campus)) detail.append(element('p', null, `School · ${event.campus}`));
  const location = [...new Set([event.venue, event.municipality, event.region].filter(Boolean))].join(' · ');
  if (location) detail.append(element('p', null, location));
  if (!url) {
    const note = element('p', 'saved-listing-note', 'Event link unavailable.');
    const source = safeWebUrl(event.sourceUrl);
    if (source) {
      const link = element('a', null, 'Source website ↗');
      link.href = source;
      note.append(' ', link);
    }
    detail.append(note);
  }
  if (feedById && !feedById.has(event.id)) detail.append(element('p', 'saved-listing-note', 'Saved copy · No matching current listing'));

  const actions = element('div', 'saved-item-actions');
  if (entries.length > 1) {
    const controls = element('div', 'saved-reorder');
    controls.append(moveButton(event, index, -1), moveButton(event, index, 1));
    actions.append(controls);
  }
  actions.append(action('Copy brief', 'secondary-button saved-copy', `Copy brief for ${event.title}`, async () => {
    try {
      await copyEvent(event);
      report('Event brief copied.');
    } catch {
      report('The browser couldn’t copy this brief. You can download your saved briefs instead.', true);
    }
  }));
  actions.append(action('Remove', 'text-button saved-remove', `Remove ${event.title} from saved events`, () => {
    try {
      removeSaved(event.id);
      render();
      report('Event removed from the list.');
      saveOrder();
      const removeButtons = list.querySelectorAll('.saved-remove');
      (removeButtons[Math.min(index, removeButtons.length - 1)] || $('#saved-title')).focus();
    } catch {
      report('The browser couldn’t update your saved list.', true);
    }
  }));
  card.append(detail, actions);
  return card;
}

function render() {
  let saved;
  try { saved = loadSaved(); } catch {
    entries = [];
    empty.hidden = true;
    toolbar.hidden = true;
    $('#saved-selection').hidden = $('#saved-order-help').hidden = $('#saved-return').hidden = true;
    status.textContent = '';
    list.replaceChildren();
    report('Saved events are unavailable while browser storage is blocked.', true);
    return;
  }
  const ids = new Set(saved.map(event => event.id));
  customOrder = customOrder.filter(id => ids.has(id));
  for (const id of omitted) if (!ids.has(id)) omitted.delete(id);
  entries = sortEntries(saved.map(currentEvent));
  toolbar.hidden = entries.length === 0;
  $('#saved-selection').hidden = toolbar.hidden;
  $('#saved-order-help').hidden = entries.length < 2;
  $('#saved-return').hidden = entries.length < 3;
  empty.hidden = entries.length > 0;
  sort.querySelector('[value="custom"]').disabled = !customOrder.length;
  updateSelection();
  const focused = document.activeElement;
  const activeItem = focused.closest('.saved-item');
  const activeIndex = activeItem ? entries.findIndex(row => row.id === activeItem.dataset.eventId) : -1;
  list.replaceChildren(...entries.map(renderCard));
  if (activeIndex >= 0) {
    const actionClass = [...focused.classList].find(name => name.startsWith('saved-'));
    const target = list.children[activeIndex].querySelector(actionClass ? '.' + actionClass : 'h3 a');
    target?.focus({ preventScroll: true });
  }
}

async function refreshSavedEvents() {
  if (loadingFeed || feedById || !entries.length) return;
  loadingFeed = true;
  try {
    const response = await fetch('data/events.json');
    if (!response.ok) throw new Error('Event feed unavailable');
    const data = await response.json();
    if (!Array.isArray(data.events) || !Array.isArray(data.sources)) throw new Error('Invalid event feed');
    resolveLinks = savedLinkResolver(data.linkUpdates);
    const sources = new Map(data.sources.map((source) => [source.id, source]));
    feedById = new Map(data.events.map((event) => {
      const source = sources.get(event.sourceId || event.source);
      return [event.id, { ...event, sourceName: source?.name || event.source,
        sourceUrl: event.sourceUrl ?? source?.page ?? source?.url }];
    }));
    render();
    try {
      refreshSavedCopies(currentEvent);
    } catch {
      report('Current details are shown, but this browser couldn’t update your offline copies.');
    }
  } catch {
    report('Current listings are unavailable. Your saved copies are still here.');
  } finally {
    loadingFeed = false;
  }
}

const shareToggle = $('#saved-share-toggle');
shareToggle.addEventListener('click', () => {
  shareToggle.setAttribute('aria-expanded', String(shareToggle.getAttribute('aria-expanded') !== 'true'));
});

sort.addEventListener('change', () => {
  report('');
  render();
  saveOrder();
});

selectAll.addEventListener('change', () => {
  omitted.clear();
  if (!selectAll.checked) for (const event of entries) omitted.add(event.id);
  for (const input of list.querySelectorAll('.saved-select')) input.checked = selectAll.checked;
  report('');
  updateSelection();
});

format.addEventListener('change', () => {
  $('#saved-format-help').hidden = format.value !== 'pdf';
  report('');
});

$('#saved-copy-all').addEventListener('click', async () => {
  const selected = selectedEntries();
  if (!selected.length) return;
  try {
    await copyText(formatSavedBrief(selected));
    report('Selected briefs copied.');
  } catch {
    report('The browser couldn’t copy the list. Download the briefs as a text file instead.', true);
  }
});

$('#copilot-saved').addEventListener('click', async () => {
  const selected = selectedEntries();
  if (!selected.length) return;
  try {
    report(await copySelection(selected, download));
    const link = element('a', null, 'Open Copilot Chat ↗');
    link.href = 'https://copilot.cloud.microsoft/';
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    feedback.append(' ', link);
  } catch {
    report('Couldn’t prepare the selection. Export it as Excel and attach the file in Copilot Chat.', true);
  }
});

function download(file, extension) {
  const url = URL.createObjectURL(file);
  const link = document.createElement('a');
  link.href = url;
  link.download = 'gta-event-briefs.' + extension;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
}

async function exportSelection(type) {
  const selected = selectedEntries();
  if (exporting || !selected.length) return;
  exporting = true;
  updateSelection();
  report('');
  try {
    let file;
    if (type === 'txt') {
      file = new Blob([formatSavedBrief(selected) + '\n'], { type: 'text/plain;charset=utf-8' });
    } else if (type === 'docx' || type === 'xlsx') {
      const { excelFile, wordFile } = await import('./office-export.js');
      file = await (type === 'xlsx' ? excelFile(selected) : wordFile(selected));
    } else {
      const { csvFile, calendarFile, jsonFile, printPdf } = await import('./saved-export.js');
      if (type === 'pdf') {
        printPdf(selected);
        return;
      }
      const build = { csv: csvFile, ics: calendarFile, json: jsonFile }[type];
      file = await build(selected);
    }
    download(file, type);
    report(type.toUpperCase() + ' file prepared for ' + selected.length + (selected.length === 1 ? ' event.' : ' events.'));
  } catch {
    report('Couldn’t prepare this export. Try another format or download the text file.', true);
  } finally {
    exporting = false;
    updateSelection();
  }
}

exportButton.addEventListener('click', () => exportSelection(format.value));
$('#saved-download').addEventListener('click', () => exportSelection('txt'));

function draftUrl(recipient, subject, body) {
  const address = encodeURIComponent(recipient).replace('%40', '@');
  return `mailto:${address}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body.replace(/\n/g, '\r\n'))}`;
}

emailForm.addEventListener('submit', async (event) => {
  event.preventDefault();
  const selected = selectedEntries();
  if (!selected.length) return;
  const recipient = recipientInput.value.trim();
  if (!validEmail(recipient)) {
    report('Enter one valid recipient address.', true);
    recipientInput.focus();
    return;
  }
  const submit = emailForm.querySelector('button');
  submit.disabled = true;
  try {
    const subject = 'GTA event briefs for follow-up';
    const text = formatSavedBrief(selected);
    const fullDraft = draftUrl(recipient, subject, text);
    if (fullDraft.length <= 1800) {
      report('An email draft is ready to open in your mail app.');
      window.location.href = fullDraft;
      return;
    }
    try {
      await copyText(text);
      report('Full briefs copied. Paste them into the draft before you send.');
    } catch {
      report('Download the full briefs and attach the text file to the draft.', true);
    }
    window.location.href = draftUrl(recipient, subject, 'Add the GTA event briefs here before sending.');
  } finally {
    submit.disabled = !selectedEntries().length;
  }
});

window.addEventListener('storage', (event) => {
  if (event.key === orderKey || event.key === null) loadOrder();
  else if (event.key !== savedStorageKey) return;
  render();
  refreshSavedEvents();
});

loadOrder();
render();
refreshSavedEvents();
