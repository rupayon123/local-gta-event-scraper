import { FOCUS_LABELS, focusChoice } from './event-focus.js';

const icons = {
  'orientation': 'M5 21V4m0 1q4-3 8 0t7 0v10q-3 3-7 0t-8 0',
  'halloween': 'M12 6q0-3 3-4M12 6C-2 1-1 24 12 20 25 24 26 1 12 6ZM7 12l2-2 1 2H7Zm7 0 1-2 2 2h-3Zm-6 3q4 4 8 0',
  'religion': 'M12 3v3M4.2 6.2l2 2m13.6-2-2 2M2 14h20M6 14a6 6 0 1 1 12 0M5 18h14m-11 3h8',
  'technology': 'M6 6h12v12H6zM10 10h4v4h-4zM9 3v3m6-3v3M9 18v3m6-3v3M3 9h3m-3 6h3m12-6h3m-3 6h3',
  'accessibility': 'M14 4a2 2 0 1 1-4 0 2 2 0 1 1 4 0ZM3 8l9 2 9-2M12 10v4m-5 7 5-7 5 7',
  'pets': 'M10 12q2-3 4 0l4 5c2 4-2 5-6 3-4 2-8 1-6-3ZM5 10a1.5 2 0 1 1-3 0 1.5 2 0 0 1 3 0m17 0a1.5 2 0 1 1-3 0 1.5 2 0 0 1 3 0M10 5a1.5 2 0 1 1-3 0 1.5 2 0 0 1 3 0m7 0a1.5 2 0 1 1-3 0 1.5 2 0 0 1 3 0',
  'culture': 'M2 5q10 5 20 0M4 6l2 6 3-4m1 0 2 6 2-6m1 0 3 4 2-6M4 18q8 3 16 0',
  'light-shows': 'm10 4 2.5 6L19 13l-6.5 2.5L10 22l-2.5-6.5L1 13l6.5-3L10 4Zm9-3v6m-3-3h6',
  'markets': 'M5 4h14l3 6q-2 5-5 1-5 5-10 0-3 4-5-1l3-6Zm0 9v7h14v-7M9 20v-5h6v5',
  'conventions': 'M3 20h18M5 20V8l7-4 7 4v12M9 20v-5h6v5M8 10h1m3 0h1m3 0h1',
  'seasonal': 'M20 3Q18 5 11 5C0 5 2 22 13 19q9-2 7-16ZM3 22l12-12',
  'teachers': 'M4 14V4h16v12h-7M8 4V2m6 7h3m-3 3h3M2 21v-2c0-2 1.5-3 4-3h2c2 0 3-1 4-3M10 11a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
  'students': 'M2 9 12 4l10 5-10 5L2 9Zm4 2.2V17q6 5 12 0v-5.8M22 9v7',
  'first-responders': 'M12 2q4 3 9 4v5c0 5-4 9-9 11-5-2-9-6-9-11V6q5-1 9-4Zm0 6v7m-3.5-3.5h7',
  'healthcare': 'M6 3H4v5a5 5 0 0 0 10 0V3h-2M9 13v2.5a5 5 0 0 0 10 0V13m2.5-2.5a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0',
  'finance': 'M12 2v20M17 6h-7a3 3 0 0 0 0 6h4a3 3 0 0 1 0 6H7',
  'winter-holidays': 'M12 2v20M3.3 7l17.4 10M3.3 17 20.7 7M9 4l3 3 3-3M9 20l3-3 3 3M4 10.6l4-1-1-4m10 12.8-1-4 4-1M4 13.4l4 1-1 4M17 5.6l-1 4 4 1',
};

export function focusControls(root) {
  const group = document.createElement('div');
  group.className = 'focus-options';
  const more = document.createElement('details');
  more.className = 'focus-more';
  const summary = document.createElement('summary');
  const extras = document.createElement('div');
  extras.className = 'focus-options';
  more.append(summary, extras);
  const clear = root.querySelector('button');
  const choices = [...FOCUS_LABELS].map(([key, label]) => {
    const option = document.createElement('label');
    const input = document.createElement('input');
    input.type = 'checkbox';
    input.name = 'focus';
    input.value = key;
    const text = document.createElement('span');
    // All icon paths are local constants. Use a real checkbox for keyboard and screen reader support.
    text.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="' + icons[key] + '"/><path class="focus-check" d="M4 12.5 9 18 20 6"/></svg>';
    text.append(label);
    option.append(input, text);
    (choicesVisible(key) ? group : extras).append(option);
    return input;
  });
  function choicesVisible(key) {
    return !['orientation', 'pets', 'culture', 'light-shows', 'markets', 'conventions', 'seasonal'].includes(key);
  }
  function selected() { return choices.filter((choice) => choice.checked).map((choice) => choice.value); }
  function sync() {
    const active = selected();
    const extraCount = active.filter((key) => !choicesVisible(key)).length;
    clear.hidden = !active.length;
    summary.textContent = 'More interests' + (extraCount ? ' · ' + extraCount + ' selected' : '');
  }
  const tail = document.createElement('div');
  tail.className = 'focus-foot';
  tail.append(more);
  root.append(group, tail);
  root.addEventListener('change', sync);
  root.closest('form')?.addEventListener('reset', () => queueMicrotask(sync));
  clear.addEventListener('click', () => {
    for (const input of choices) input.checked = false;
    choices[0].focus({preventScroll: true});
    choices[0].dispatchEvent(new Event('change', {bubbles: true}));
  });
  return {
    selected,
    showCount(count, onJump) {
      let button = tail.querySelector('button');
      if (!button) {
        button = document.createElement('button');
        button.type = 'button';
        tail.append(button);
      }
      const amount = count.toLocaleString('en-CA');
      button.textContent = amount + (count === 1 ? ' match' : ' matches') + (count ? ' ↓' : '');
      button.disabled = count === 0;
      button.onclick = onJump;
    },
    restore(params) {
      const requested = new Set(params.getAll('focus').map(focusChoice));
      for (const input of choices) input.checked = requested.has(input.value);
      sync();
      more.open = selected().some((key) => !choicesVisible(key));
    },
    write(params) {
      params.delete('focus');
      for (const key of selected()) params.append('focus', key);
    },
  };
}
