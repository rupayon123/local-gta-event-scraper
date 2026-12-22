// Run before the stylesheets so a saved appearance is available for first paint.
(() => {
  const key = 'local-gta-appearance';
  const system = matchMedia('(prefers-color-scheme: dark)');
  const tint = document.querySelector('meta[name="theme-color"]');
  const lightTint = tint?.content;
  let preference = 'system';

  function apply() {
    const dark = preference === 'dark' || (preference === 'system' && system.matches);
    document.documentElement.dataset.theme = dark ? 'dark' : 'light';
    if (tint) tint.content = dark ? '#101012' : lightTint;
  }

  function readPreference() {
    try {
      const saved = localStorage.getItem(key);
      preference = saved === 'dark' || saved === 'light' ? saved : 'system';
    } catch { /* Use the current tab if storage is restricted. */ }
    apply();
  }

  readPreference();
  system.addEventListener('change', apply);

  document.addEventListener('DOMContentLoaded', () => {
    const root = document.getElementById('theme-switch');
    if (!root) return;
    const modes = { system: 'System', light: 'Light', dark: 'Dark' };
    const icon = path => '<svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">' + path + '</svg>';
    const icons = {
      system: icon('<circle cx="12" cy="12" r="9"/><path d="M12 3a9 9 0 0 1 0 18Z" fill="currentColor"/>'),
      light: icon('<circle cx="12" cy="12" r="4.2"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.4 1.4m11.2 11.2L19 19M5 19l1.4-1.4M17.6 6.4L19 5"/>'),
      dark: icon('<path d="M20.8 14.1A9 9 0 0 1 9.9 3.2a9 9 0 1 0 10.9 10.9Z"/>'),
    };
    const check = icon('<path d="m5 12 5 5 9-10"/>');
    root.innerHTML = '<button type="button" id="theme-toggle" aria-expanded="false" aria-controls="theme-options"><span>Theme</span></button>' +
      '<div role="group" id="theme-options" aria-label="Theme" hidden>' +
      Object.entries(modes).map(([mode, label]) =>
        '<button type="button" data-mode="' + mode + '">' + icons[mode] + label + check + '</button>'
      ).join('') + '</div>';
    const toggle = root.querySelector('#theme-toggle');
    const options = root.querySelector('#theme-options');

    function sync() {
      toggle.querySelector('svg')?.remove();
      toggle.insertAdjacentHTML('afterbegin', icons[preference]);
      toggle.title = 'Theme · ' + modes[preference];
      toggle.setAttribute('aria-label', toggle.title);
      for (const button of options.children) {
        button.setAttribute('aria-pressed', String(button.dataset.mode === preference));
      }
    }

    function show(open) {
      options.hidden = !open;
      toggle.setAttribute('aria-expanded', String(open));
    }

    sync();
    toggle.addEventListener('click', () => show(options.hidden));
    options.addEventListener('click', event => {
      const button = event.target.closest('button[data-mode]');
      if (!button) return;
      preference = button.dataset.mode;
      try { localStorage.setItem(key, preference); } catch { /* Tab-only preference. */ }
      apply();
      sync();
      show(false);
      toggle.focus({preventScroll: true});
    });
    document.addEventListener('keydown', event => {
      if (event.key !== 'Escape' || options.hidden) return;
      show(false);
      toggle.focus({preventScroll: true});
    });
    const dismiss = event => {
      if (!options.hidden && !root.contains(event.target)) show(false);
    };
    document.addEventListener('pointerdown', dismiss);
    document.addEventListener('focusin', dismiss);
    window.addEventListener('storage', event => {
      if (event.key === key || event.key === null) {
        readPreference();
        sync();
      }
    });
    window.addEventListener('pageshow', event => {
      if (event.persisted) {
        readPreference();
        sync();
        show(false);
      }
    });
  });
})();
