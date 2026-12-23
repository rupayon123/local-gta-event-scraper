import { copyText, dateKey } from './event-tools.js';
import { copilotPrompt, upcomingOpportunities } from './copilot.js';

const download = document.querySelector('#copilot-download');
const copy = document.querySelector('#copilot-copy');
const field = document.querySelector('#copilot-prompt');
const status = document.querySelector('#copilot-status');
field.value = copilotPrompt();

copy.addEventListener('click', async () => {
  try {
    await copyText(field.value.trim() || copilotPrompt());
    status.textContent = 'Prompt copied. Attach your spreadsheet in Copilot Chat and paste the prompt.';
  } catch {
    field.closest('details').open = true;
    field.focus();
    field.select();
    status.textContent = 'Select Copy on your device to copy the highlighted prompt.';
  }
});

async function currentFeed() {
  // The static source checkout serves only the full feed. Pages also publishes a compact copy.
  const response = await fetch('data/opportunities.json', { cache: 'no-cache' });
  if (response.ok && response.headers.get('content-type')?.includes('application/json')) return response.json();
  const full = await fetch('data/events.json', { cache: 'no-cache' });
  if (!full.ok) throw new Error('No feed available');
  return full.json();
}

download.addEventListener('click', async () => {
  if (download.disabled) return;
  download.disabled = true;
  status.textContent = 'Preparing your spreadsheet…';
  try {
    const [feed, { copilotFile }] = await Promise.all([currentFeed(), import('./copilot-export.js')]);
    const events = upcomingOpportunities(feed);
    if (!events.length) {
      status.textContent = 'No upcoming opportunities found. You can still use events from your saved list.';
      return;
    }
    const url = URL.createObjectURL(copilotFile(events));
    const link = document.createElement('a');
    link.href = url;
    link.download = 'local-gta-opportunities-' + dateKey(feed.updatedAt || new Date()) + '.xlsx';
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 30000);
    status.textContent = 'Excel file ready with ' + events.length + (events.length === 1 ? ' opportunity.' : ' opportunities.')
      + ' Copy the prompt and attach the file in Copilot Chat.';
  } catch {
    status.textContent = 'The spreadsheet couldn’t be prepared. Try again or use Copy for Copilot in Saved.';
  } finally {
    download.disabled = false;
  }
});

document.querySelector('#copy-agent-prompt').addEventListener('click', async () => {
  const message = document.querySelector('#agent-prompt-status');
  try {
    await copyText(document.querySelector('.how-to-skill-example p').textContent);
    message.textContent = 'Example copied';
  } catch {
    message.textContent = 'Select and copy the text above.';
  }
});
