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
