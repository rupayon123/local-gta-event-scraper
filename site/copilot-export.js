import { publicContacts } from './event-tools.js';
import { eventColumns, eventRow, excelWorkbook } from './office-export.js';

// One row per event keeps every contact attached to the correct date and venue
// when the user sorts the table or attaches it to a Microsoft 365 Copilot chat.
function contactColumns(label) {
  return [
    [label + ' name', 32], [label + ' role', 32], [label + ' email', 37],
    [label + ' phone', 24], [label + ' URL', 42, 'link'],
  ];
}

function contactValues(person) {
  return [person?.name, person?.role, person?.email, person?.phone, person?.url];
}

export function copilotFile(events) {
  if (!events.length) throw new Error('Choose at least one event for the spreadsheet.');
  const contacts = events.map(publicContacts);
  const count = contacts.reduce((max, row) => Math.max(max, row.length), 2);
  const columns = eventColumns([...contactColumns('Primary'), ...contactColumns('Backup')]);
  // Keep the core fields in the same place even if a publisher lists more contacts.
  for (let i = 2; i < count; i++) columns.push(...contactColumns('Backup ' + i));
  const entries = events.map((event, index) => {
    const people = contacts[index];
    const row = eventRow(event, index + 1, [...contactValues(people[0]), ...contactValues(people[1])]);
    for (let i = 2; i < count; i++) row.push(...contactValues(people[i]));
    return row;
  });
  return excelWorkbook([{name: 'Events', tableName: 'GTAEvents', columns, entries}]);
}
