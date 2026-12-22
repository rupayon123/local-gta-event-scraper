const svgNamespace = 'http://www.w3.org/2000/svg';

const eventTypes = new Map([
  ['tech-accessibility', ['Tech & accessibility summits', 'violet', 'M8 6h8v12H8zM5 8h3m-3 4h3m-3 4h3m8-8h3m-3 4h3m-3 4h3M10 3v3m4-3v3m-4 12v3m4-3v3m-3-9h2']],
  ['public-expos', ['Expos & conventions', 'blue', 'M3 20h18M5 20V8l7-4 7 4v12M9 20v-5h6v5M8 10h1m3 0h1m3 0h1']],
  ['cultural-festivals', ['Cultural & religious festivals', 'rose', 'M3 5c5 4 13 4 18 0M5 7l3 7 3-5m2 0 3 5 3-7M5 19h.01M19 18h.01']],
  ['holiday-markets', ['Holiday markets', 'amber', 'M5 11h14l1 9H4l1-9ZM8 11V8a4 4 0 0 1 8 0v3m-4 2v5m-2.5-2.5h5']],
  ['pet-shows', ['Pet shows & conventions', 'teal', 'M9 14c1-1 1-3 3-3s2 2 3 3 3 1 3 4-3 3-6 2-6 1-6-2 2-3 3-4ZM6.5 10h.01M10 6h.01M14 6h.01M17.5 10h.01']],
  ['drive-through', ['Drive-through experiences', 'blue', 'm4 13 2-6h12l2 6M4 13h16v5H4zm1 5v2m14-2v2M7 15.5h.01m10 0h.01']],
  ['halloween', ['Halloween events', 'orange', 'M12 7V4l3-1M8 8c-3 0-5 3-5 6s2 6 5 6h8c3 0 5-3 5-6s-2-6-5-6c-2 0-2 1-4 1S10 8 8 8Zm0 5h.01m8 0h.01m-6 3c1 1 3 1 4 0']],
  ['arts', ['Arts & culture', 'violet', 'M12 4a8 8 0 1 0 0 16h1a2 2 0 0 0 1.2-3.6 1 1 0 0 1 .6-1.8H17a3 3 0 0 0 3-3c0-4.2-3.6-7.6-8-7.6ZM8 9h.01m4-2h.01m4 3h.01M7 13h.01']],
  ['community', ['Community', 'teal', 'M14 9a2 2 0 1 1-4 0 2 2 0 0 1 4 0ZM3 11h3m12 0h3m-3 8v-1a4 4 0 0 0-4-4h-4a4 4 0 0 0-4 4v1']],
  ['family', ['Family', 'pink', 'M9 7a2 2 0 1 0 0 .01Zm10 4a2 2 0 1 0 0 .01ZM3 20v-3a4 4 0 0 1 4-4h3a4 4 0 0 1 4 4v3m1-4h3a3 3 0 0 1 3 3v1']],
  ['food', ['Food & markets', 'orange', 'M5 4v5a3 3 0 0 0 6 0V4M8 4v16m10-16c-2 1-3 4-3 7h4m0-7v16']],
  ['learning', ['Learning', 'blue', 'M12 6c-3-2-6-2-9-1v13c3-1 6-1 9 1 3-2 6-2 9-1V5c-3-1-6-1-9 1Zm0 0v13']],
  ['music', ['Music', 'pink', 'M10 17V7l10-2v10m-10 2c0 1.5-1.5 2.5-3.3 2.5S4 18.6 4 17.4s1.3-2.4 3.4-2.4c1.4 0 2.6.8 2.6 2Zm10-2c0 1.5-1.5 2.5-3.3 2.5S14 16.6 14 15.4s1.3-2.4 3.4-2.4c1.4 0 2.6.8 2.6 2Z']],
  ['outdoors', ['Outdoors', 'green', 'm3 19 6-10 3 5 3-7 6 12H3ZM7 13l2 2 1-2M4 6h.01']],
  ['sports', ['Sports & recreation', 'green', 'M5 9H3V5h4m12 4h2V5h-4M7 4h10v4a5 5 0 0 1-10 0V4Zm5 9v5m-4 2h8']],
  ['seasonal', ['Seasonal', 'amber', 'M12 3v18M4 7l16 10M4 17 20 7m-8-1 2-2m-2 2-2-2m2 14 2 2m-2-2-2 2']],
  ['other', ['Other events', 'slate', 'M5 6h14a1 1 0 0 1 1 1v12H4V7a1 1 0 0 1 1-1Zm3-3v5m8-5v5M4 10h16m-11 4h.01m3 0h.01m3 0h.01']],
]);

export function eventTypeBadge(event) {
  const category = String(event?.category || '').trim().toLowerCase() || 'other';
  const details = eventTypes.get(event?.opportunity?.type) || eventTypes.get(category);
  const [fallbackLabel, tone, shape] = details || eventTypes.get('other');
  const label = details ? fallbackLabel : category.replaceAll('-', ' ');

  const badge = document.createElement('span');
  badge.className = 'event-type-badge';
  badge.dataset.tone = tone;

  const icon = document.createElementNS(svgNamespace, 'svg');
  icon.setAttribute('viewBox', '0 0 24 24');
  icon.setAttribute('aria-hidden', 'true');
  icon.setAttribute('focusable', 'false');

  const path = document.createElementNS(svgNamespace, 'path');
  path.setAttribute('d', shape);
  icon.append(path);

  const labelElement = document.createElement('span');
  labelElement.textContent = label;
  badge.append(icon, labelElement);
  return badge;
}
