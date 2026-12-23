// Only institution calendars and individually verified campus listings carry this field.
export const CAMPUSES = [
  "Canadian College of Naturopathic Medicine",
  "Canadian Memorial Chiropractic College",
  "Centennial College",
  "Collège Boréal",
  "Conestoga College",
  "Conrad Grebel University College",
  "Durham College",
  "Fanshawe College",
  "George Brown College",
  "Humber Polytechnic",
  "McMaster University",
  "Mohawk College",
  "Northeastern University Toronto",
  "OCAD University",
  "Ontario Tech University",
  "Queen's University",
  "Redeemer University",
  "Renison University College",
  "Royal Conservatory of Music",
  "Seneca Polytechnic",
  "Sheridan College",
  "St. Jerome's University",
  "Toronto Metropolitan University",
  "Trent University Durham GTA",
  "Tyndale University",
  "United College",
  "University of Guelph",
  "University of Guelph-Humber",
  "University of Toronto",
  "University of Waterloo",
  "Western University",
  "Wilfrid Laurier University",
  "York University"
];

export function validCampus(value) {
  return value === '' || value === 'all' || value === 'exclude' || CAMPUSES.includes(value);
}

export function matchesCampus(event, campus = '') {
  if (campus === 'exclude') return !event.campus;
  return !campus || (campus === 'all' ? Boolean(event.campus) : event.campus === campus);
}

export function populateCampuses(select) {
  select.replaceChildren(new Option('All listings', ''), new Option('Exclude campuses', 'exclude'), new Option('Campuses only', 'all'));
  // Use familiar short names where the native select has limited room.
  const labels = {
    'Conrad Grebel University College': 'Conrad Grebel',
    'Renison University College': 'Renison College',
    'Canadian Memorial Chiropractic College': 'CMCC',
    'Canadian College of Naturopathic Medicine': 'CCNM Toronto',
    'Royal Conservatory of Music': 'Royal Conservatory',
    'University of Guelph-Humber': 'Guelph-Humber',
    'Northeastern University Toronto': 'Northeastern Toronto',
    'Toronto Metropolitan University': 'Toronto Metropolitan (TMU)',
    'Trent University Durham GTA': 'Trent Durham GTA',
  };
  for (const school of CAMPUSES) select.add(new Option(labels[school] || school, school));
}

export const GTA_REGIONS = ['Toronto', 'Durham', 'York', 'Peel', 'Halton'];
export const REGIONS = [...GTA_REGIONS, 'Guelph', 'Hamilton', 'Huron', 'Kingston', 'London', 'Muskoka', 'Niagara', 'Ottawa', 'Simcoe', 'Sudbury', 'Waterloo'];
// Selectors also include geographic subsets of the source regions.
export const REGION_FILTERS = [...REGIONS, 'GTA', 'Kitchener'];
export function matchesRegion(event, region) {
  if (region === 'Kitchener') {
    return event.region === 'Waterloo' && typeof event.municipality === 'string'
      && event.municipality.trim().toLowerCase() === 'kitchener';
  }
  return !region || (region === 'GTA' ? GTA_REGIONS.includes(event.region) : event.region === region);
}
export function campusLabel(campus) {
  if (campus === 'all') return 'All campuses';
  if (campus === 'exclude') return 'Exclude campuses';
  return campus || '';
}
