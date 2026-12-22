const previousFilters = ['mode', 'q', 'region', 'date', 'category', 'price', 'accessibility', 'seasonal', 'type', 'lead', 'unit'];
const previousSections = ['#explore', '#event-results', '#email-alerts', '#sources'];
const requested = new URL(window.location.href);

if (previousSections.includes(requested.hash) || previousFilters.some((name) => requested.searchParams.has(name))) {
  const wantsAlerts = requested.hash === '#email-alerts';
  const destination = new URL(wantsAlerts ? 'alerts.html' : 'explore.html', requested);
  destination.search = requested.search;
  if (!wantsAlerts) destination.hash = requested.hash;
  window.location.replace(destination);
}

const mangaPanel = document.querySelector('.welcome-art-button');
const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
let panelBounce;

mangaPanel?.addEventListener('click', () => {
  if (reducedMotion.matches || typeof mangaPanel.animate !== 'function') return;
  panelBounce?.cancel();
  panelBounce = mangaPanel.animate([
    { transform: 'scale(1)' },
    { transform: 'scale(.985)', offset: .27 },
    { transform: 'scale(1.012)', offset: .63 },
    { transform: 'scale(1)' },
  ], { duration: 320, easing: 'ease-out' });
});
