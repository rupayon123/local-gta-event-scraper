import { contactPanel, copyEvent, savedIds, savedStorageKey, toggleSaved } from './event-tools.js';

const save = document.querySelector('#detail-save');
const copy = document.querySelector('#detail-copy');
const status = document.querySelector('#detail-status');
const id = save.dataset.eventId;

function update() {
  const saved = savedIds().has(id);
  save.setAttribute('aria-pressed', String(saved));
  save.textContent = saved ? 'Saved' : 'Save event';
}

async function start() {
  // Fetch just this record's bucket. Visitors can read the page even if the request fails.
  const response = await fetch('/data/by-id/' + id.slice(0, 2) + '.json');
  if (!response.ok) throw new Error('Missing data');
  const item = (await response.json()).events.find(row => row.id === id);
  if (!item) throw new Error('Expired event');
  save.hidden = copy.hidden = false;
  update();
  window.addEventListener('pageshow', update);
  window.addEventListener('storage', event => {
    if (!event.key || event.key === savedStorageKey) update();
  });
  save.addEventListener('click', () => {
    try {
      const added = toggleSaved(item);
      update();
      status.textContent = added ? 'Added to your saved events.' : 'Removed from your saved events.';
    } catch {
      status.textContent = 'Check that this browser allows local storage to save events.';
    }
  });
  copy.addEventListener('click', async () => {
    try {
      await copyEvent(item);
      status.textContent = 'Event details and published contacts copied.';
    } catch {
      status.textContent = 'Clipboard unavailable. Open the contacts below or save this event for export.';
    }
  });
  const contacts = document.querySelector('.detail-contacts');
  if (contacts && item.contacts?.length) {
    contacts.replaceChildren(contacts.querySelector('h2'), contactPanel(item));
  }
}

start().catch(() => {
  status.textContent = 'Saving and copying are temporarily unavailable. You can still open the organizer’s website.';
});
