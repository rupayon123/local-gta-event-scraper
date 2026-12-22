// Count inclusive Toronto calendar dates. UTC arithmetic on day keys keeps
// daylight saving changes from adding or losing a day.
export const durations = [
  {key: 'short', label: '2–3 days', through: 3},
  {key: 'medium', label: '4–7 days', through: 7},
  {key: 'long', label: '8+ days', through: Infinity},
];

export function eventDuration(first, last) {
  const days = (Date.parse(last) - Date.parse(first)) / 86400000 + 1;
  if (!Number.isInteger(days) || days < 2) return null;
  return {days, key: durations.find((range) => days <= range.through).key};
}
