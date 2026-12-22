import {ACTIONS, EVENT_FORMATS} from './event-focus.js';

export function selectedOpportunityTypes(select) {
  return Array.from(select.selectedOptions, (option) => option.value).filter(Boolean);
}

export function enhanceOpportunityTypes(select) {
  // The picker is about how to participate. Older links used event formats.
  const previous = new URLSearchParams(location.search).getAll('type');
  const options = [...ACTIONS, ...[...EVENT_FORMATS].filter(([slug]) => previous.includes(slug))];
  select.replaceChildren(...options.map(([slug, label]) => new Option(label, slug)));
  const name = select.getAttribute('aria-label') || 'Opportunity types';
  const disclosure = document.createElement('details');
  disclosure.className = 'opportunity-picker';

  const summary = document.createElement('summary');
  const summaryText = document.createElement('span');
  summary.append(summaryText);

  const panel = document.createElement('div');
  panel.className = 'opportunity-picker-panel';
  panel.setAttribute('role', 'group');
  panel.setAttribute('aria-label', name);

  const clear = document.createElement('button');
  clear.type = 'button';
  clear.className = 'opportunity-clear';
  clear.textContent = 'Clear';
  clear.setAttribute('aria-label', 'Clear opportunity types');

  const choices = Array.from(select.options).filter((option) => option.value).map((option) => {
    const label = document.createElement('label');
    label.className = 'opportunity-choice';
    const checkbox = document.createElement('input');
    checkbox.type = 'checkbox';
    label.append(checkbox, option.label);
    panel.append(label);

    checkbox.addEventListener('change', () => {
      option.selected = checkbox.checked;
      publishSelection();
    });
    return { option, checkbox };
  });
  panel.append(clear);
  disclosure.append(summary, panel);
  select.hidden = true;
  select.after(disclosure);

  function sync() {
    const chosen = choices.filter(({ option }) => option.selected);
    summaryText.textContent = chosen.length === 1 ? chosen[0].option.label
      : chosen.length > 1 ? `${chosen.length} types selected` : 'All types';
    summary.setAttribute('aria-label', `${name}, ${summaryText.textContent}`);
    disclosure.hidden = select.disabled;
    if (select.disabled) disclosure.open = false;
    clear.disabled = select.disabled || !chosen.length;
    for (const { option, checkbox } of choices) {
      checkbox.checked = option.selected;
      checkbox.disabled = select.disabled || option.disabled;
    }
  }

  function publishSelection() {
    sync();
    select.dispatchEvent(new Event('change', { bubbles: true }));
  }

  clear.addEventListener('click', () => {
    const firstChoice = choices.find(({ checkbox }) => !checkbox.disabled);
    (firstChoice?.checkbox || summary).focus();
    for (const option of select.options) option.selected = false;
    publishSelection();
  });
  disclosure.addEventListener('keydown', (event) => {
    if (event.key !== 'Escape' || !disclosure.open) return;
    event.stopPropagation();
    disclosure.open = false;
    summary.focus();
  });
  disclosure.addEventListener('focusout', (event) => {
    if (event.relatedTarget && !disclosure.contains(event.relatedTarget)) disclosure.open = false;
  });
  document.addEventListener('pointerdown', (event) => {
    if (disclosure.open && !disclosure.contains(event.target)) disclosure.open = false;
  });
  select.addEventListener('change', sync);
  select.form?.addEventListener('reset', () => queueMicrotask(sync));
  sync();
  return sync;
}
