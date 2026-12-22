import {
  copyEvent, copyText, dateKey, formatSavedBrief, leadTimeLabel, loadSaved, removeSaved, safeWebUrl, savedStorageKey,
  scheduleLabel, validEmail,
} from './event-tools.js';
import { eventTypeBadge } from './event-type-icons.js';

const $ = (selector) => document.querySelector(selector);
const list = $('#saved-events');
const empty = $('#saved-empty');
const toolbar = $('#saved-toolbar');
const feedback = $('#saved-feedback');
const status = $('#saved-status');
const emailForm = $('#saved-email');
const recipientInput = $('#saved-recipient');
let feedById;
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
  const current = feedById?.get(snapshot.id);
  return current ? { ...snapshot, ...current } : snapshot;
}

function renderCard(event, index) {
  const card = element('li', 'saved-item');
  const detail = element('div');
  const lead = leadTimeLabel(event);
  if (lead) detail.append(element('p', 'saved-lead', lead));

  const heading = element('h3');
  const url = safeWebUrl(event.url);
  if (url) {
    const link = element('a', null, event.title);
    link.href = url;
    heading.append(link);
  } else heading.textContent = event.title;
  detail.append(heading, eventTypeBadge(event), element('p', null, scheduleLabel(event)));

  if (event.campus) detail.append(element('p', null, `School · ${event.campus}`));
  const location = [...new Set([event.venue, event.municipality, event.region].filter(Boolean))].join(' · ');
  if (location) detail.append(element('p', null, location));
  if (feedById && !feedById.has(event.id)) detail.append(element('p', 'saved-listing-note', 'Saved copy · No matching current listing'));

  const actions = element('div', 'saved-item-actions');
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
    status.textContent = '';
    list.replaceChildren();
    report('Saved events are unavailable while browser storage is blocked.', true);
    return;
  }
  entries = saved.map(currentEvent).sort((a, b) => {
    const past = Number(leadTimeLabel(a) === 'Past event') - Number(leadTimeLabel(b) === 'Past event');
    const byDate = dateKey(a.start).localeCompare(dateKey(b.start));
    return past || byDate || a.title.localeCompare(b.title);
  });
  toolbar.hidden = entries.length === 0;
  empty.hidden = entries.length > 0;
  status.textContent = `${entries.length} ${entries.length === 1 ? 'event' : 'events'}`;
  list.replaceChildren(...entries.map(renderCard));
}

async function refreshSavedEvents() {
  if (loadingFeed || feedById || !entries.length) return;
  loadingFeed = true;
  try {
    const response = await fetch('data/events.json');
    if (!response.ok) throw new Error('Event feed unavailable');
    const data = await response.json();
    if (!Array.isArray(data.events) || !Array.isArray(data.sources)) throw new Error('Invalid event feed');
    const sources = new Map(data.sources.map((source) => [source.id, source]));
    feedById = new Map(data.events.map((event) => {
      const source = sources.get(event.sourceId || event.source);
      return [event.id, { ...event, sourceName: source?.name || event.source, sourceUrl: source?.page || source?.url }];
    }));
    render();
  } catch {
    report('Current listings are unavailable. Your saved copies are still here.');
  } finally {
    loadingFeed = false;
  }
}

$('#saved-copy-all').addEventListener('click', async () => {
  if (!entries.length) return;
  try {
    await copyText(formatSavedBrief(entries));
    report('Saved briefs copied.');
  } catch {
    report('The browser couldn’t copy the list. Download the briefs as a text file instead.', true);
  }
});

$('#saved-download').addEventListener('click', () => {
  if (!entries.length) return;
  const file = new Blob([formatSavedBrief(entries) + '\n'], { type: 'text/plain;charset=utf-8' });
  const url = URL.createObjectURL(file);
  const link = document.createElement('a');
  link.href = url;
  link.download = 'gta-event-briefs.txt';
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  report('Brief file prepared.');
});

function draftUrl(recipient, subject, body) {
  const address = encodeURIComponent(recipient).replace('%40', '@');
  return `mailto:${address}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body.replace(/\n/g, '\r\n'))}`;
}

emailForm.addEventListener('submit', async (event) => {
  event.preventDefault();
  if (!entries.length) return;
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
    const text = formatSavedBrief(entries);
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
    submit.disabled = false;
  }
});

window.addEventListener('storage', (event) => {
  if (event.key !== savedStorageKey && event.key !== null) return;
  render();
  refreshSavedEvents();
});

render();
refreshSavedEvents();
