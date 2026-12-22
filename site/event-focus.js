// Canonical labels from the collector stay separate from the stable URL values.
const audiences = new Map([
  ['teachers', 'teachers'],
  ['students', 'post-secondary students'],
  ['first-responders', 'first responders'],
  ['doctors', 'doctors'],
  ['nurses', 'nurses'],
]);

export const FOCUS_LABELS = new Map([
  ['teachers', 'Teachers'],
  ['students', 'Post-secondary students'],
  ['first-responders', 'First responders'],
  ['doctors', 'Doctors'],
  ['nurses', 'Nurses'],
  ['winter-holidays', 'Winter holidays'],
  ['halloween', 'Halloween'],
  ['religion', 'Religious events'],
  ['technology', 'Tech events & conferences'],
  ['accessibility', 'Accessibility'],
  ['orientation', 'Frosh & orientation'],
  ['pets', 'Pet events'],
  ['culture', 'Cultural events'],
  ['light-shows', 'Light shows'],
  ['markets', 'Markets'],
  ['conventions', 'Conventions'],
  ['seasonal', 'Seasonal'],
]);

export function matchesFocus(event, focus = []) {
  return !focus.length || focus.some((key) => key === 'winter-holidays'
    ? event.winterHoliday === true
    : audiences.has(key) ? Array.isArray(event.audiences) && event.audiences.includes(audiences.get(key))
    : FOCUS_LABELS.has(key) && Array.isArray(event.interests) && event.interests.includes(key));
}

export function eventFocusLabels(event) {
  return [...FOCUS_LABELS].filter(([key]) => matchesFocus(event, [key])).map(([, label]) => label);
}

// Extend the regular text search to discovery channels and participation details.
export function extraKeywords(event) {
  const platform = event.discoveryPlatform;
  return [
    event.campus, platform ? 'social ' + platform : '', event.opportunity?.detail,
    ...(event.opportunity?.actions || []).map((slug) => ACTIONS.get(slug)),
    ...(Array.isArray(event.interests) ? event.interests.map((slug) => FOCUS_LABELS.get(slug)) : []),
    event.winterHoliday && 'Winter holidays',
  ].filter(Boolean).join(' ');
}

// Keep legacy event formats readable for saved links and existing subscriptions.
export const EVENT_FORMATS = new Map([
  ['cultural-festivals', 'Cultural & religious festivals'],
  ['pet-shows', 'Pet shows & conventions'],
  ['drive-through', 'Drive-through experiences'],
  ['halloween', 'Halloween events'],
  ['tech-accessibility', 'Tech & accessibility summits'],
  ['holiday-markets', 'Holiday markets'],
  ['public-expos', 'Expos & conventions'],
  ['community-events', 'Community events'],
]);

export const ACTIONS = new Map([
  ['exhibit', 'Exhibit or book a booth'],
  ['sponsor', 'Sponsor an event'],
  ['vendor', 'Sell as a vendor'],
  ['partner', 'Partner with organizers'],
  ['recruit', 'Recruit or hire'],
  ['volunteer', 'Volunteer or judge'],
  ['present', 'Speak or host'],
  ['visit', 'Attend or drive through'],
  ['inquire', 'Ask about participation'],
]);

export function matchesOpportunity(opportunity, types) {
  if (!opportunity) return false;
  return !types.length || types.some((type) => type === opportunity.type
    || (Array.isArray(opportunity.actions) && opportunity.actions.includes(type)));
}
