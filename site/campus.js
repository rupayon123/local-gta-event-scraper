// Only institution calendars and individually verified campus listings carry this field.
export const CAMPUSES = [
  'Centennial College', 'Durham College', 'George Brown College', 'Humber Polytechnic',
  'Northeastern University Toronto', 'OCAD University', 'Ontario Tech University', 'Seneca Polytechnic', 'Sheridan College',
  'Toronto Metropolitan University', 'Trent University Durham GTA', 'University of Toronto',
  'York University'
];

export function validCampus(value) {
  return value === '' || value === 'all' || CAMPUSES.includes(value);
}

export function matchesCampus(event, campus = '') {
  return !campus || (campus === 'all' ? Boolean(event.campus) : event.campus === campus);
}

export function populateCampuses(select) {
  select.replaceChildren(new Option('All listings', ''), new Option('All campuses', 'all'));
  // Use familiar short names where the native select has limited room.
  const labels = {
    'Northeastern University Toronto': 'Northeastern Toronto',
    'Toronto Metropolitan University': 'Toronto Metropolitan (TMU)',
    'Trent University Durham GTA': 'Trent Durham GTA',
  };
  for (const school of CAMPUSES) select.add(new Option(labels[school] || school, school));
}
