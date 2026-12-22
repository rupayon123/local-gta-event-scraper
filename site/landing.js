const previousFilters = ['mode', 'q', 'region', 'date', 'category', 'price', 'accessibility', 'seasonal', 'type', 'lead', 'unit'];
const previousSections = ['#explore', '#event-results', '#email-alerts', '#sources'];
const requested = new URL(window.location.href);

if (previousSections.includes(requested.hash) || previousFilters.some((name) => requested.searchParams.has(name))) {
  const explorer = new URL('explore.html', requested);
  explorer.search = requested.search;
  explorer.hash = requested.hash;
  window.location.replace(explorer);
}
