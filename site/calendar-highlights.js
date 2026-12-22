// Events spanning days have their own bars. Give individual dates distinct titles,
// favouring opportunities and events that are new to this day's preview.
export function dailyHighlights(entries, previousTitles = new Set(), limit = 3) {
  const candidates = new Map();
  for (const entry of entries) {
    if (entry.first !== entry.last) continue;
    const key = entry.event.title.trim().replace(/\s+/g, ' ').toLowerCase();
    if (!key || candidates.has(key)) continue;
    candidates.set(key, {
      entry, score: (entry.event.opportunity ? 2 : 0) + Number(!previousTitles.has(entry.event.title)),
    });
  }
  return Array.from(candidates.values()).sort((a, b) => b.score - a.score)
    .slice(0, limit).map(({entry}) => entry);
}

export function previewFirst(entries, preview) {
  const shown = new Set(preview);
  return preview.concat(entries.filter(entry => !shown.has(entry)));
}
