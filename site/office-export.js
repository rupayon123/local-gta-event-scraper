import { attendanceLabel } from './attendance.js';
import { ACTIONS, EVENT_FORMATS, eventFocusLabels } from './event-focus.js';
import { dateKey, publicContacts, safeWebUrl, scheduleLabel } from './event-tools.js';
import { officeFile, relationships, externalLink, xml } from './office-zip.js';

export { wordFile } from './word-export.js';

const mime = 'application/vnd.openxmlformats-officedocument.spreadsheetml';
const ns = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main';
const relationsNS = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships';

export const eventColumns = contactFields => [
  ['Order', 10, 'number'], ['Event', 41, 'title'], ['Start date', 18, 'date'], ['Last date', 18, 'date'],
  ['Schedule (Toronto time)', 36], ['Region', 16], ['Municipality', 21], ['Venue', 40], ['School', 33],
  ['Event website', 38, 'link'], ['Organizer or source', 32], ...contactFields,
  ['Participation', 29], ['Status', 32], ['Next step', 32], ['Participation details', 56],
  ['Application or inquiry', 38, 'link'], ['Category', 24], ['Event format', 28], ['Interests', 35],
  ['Admission', 19], ['Accessibility', 32], ['Season', 24], ['Description', 58], ['Source website', 38, 'link'],
  ['Platform', 18], ['Announcement', 38, 'link'], ['Attendance', 45], ['Attendance source', 42, 'link'],
];
const contactColumns = [
  ['Order', 10, 'number'], ['Event', 41, 'title'], ['Contact', 15], ['Name', 32], ['Role', 33],
  ['Email', 37], ['Phone', 23], ['Contact website', 42, 'link'], ['Event website', 42, 'link'],
];

const statusLabels = new Map([
  ['organizer-invites', 'Organizer invites participation'],
  ['review', 'Confirm with the organizer'],
  ['drive-through-visit', 'Verified drive-through visit'],
]);

function feature(value, label, fallback = '') {
  if (Array.isArray(value)) return value.join(', ') || fallback;
  return value === true ? label : value || fallback;
}

// Excel dates use a serial count. Date-only iCal end dates are exclusive.
function serial(day) {
  return day ? (Date.parse(day + 'T00:00:00Z') - Date.UTC(1899, 11, 30)) / 86400000 : null;
}

export function eventRow(event, order, contactFields) {
  const start = serial(dateKey(event.localStartDay || event.start));
  let end = serial(dateKey(event.localEndDay || event.end));
  if (!event.localEndDay && end && /^\d{4}-\d{2}-\d{2}$/.test(event.end)) end--;
  const opportunity = event.opportunity;
  const actions = opportunity?.actions?.map(key => ACTIONS.get(key)).filter(Boolean).join(', ');
  return [
    order, event.title, start, end && end >= start ? end : start, scheduleLabel(event),
    event.region, event.municipality, event.venue, event.campus, safeWebUrl(event.url),
    event.sourceName || event.source, ...contactFields,
    actions, statusLabels.get(opportunity?.status), opportunity?.label, opportunity?.detail,
    safeWebUrl(opportunity?.actionUrl), event.category, EVENT_FORMATS.get(opportunity?.type),
    eventFocusLabels(event).join(', '), event.price === 'free' ? 'Free' : event.price === 'paid' ? 'Paid' : 'Unlisted',
    feature(event.accessibility, 'Access details listed', 'Unlisted'),
    event.winterHoliday ? 'Winter holidays' : feature(event.seasonal, 'Seasonal'),
    event.description, safeWebUrl(event.sourceUrl), event.discoveryPlatform, safeWebUrl(event.discoveryUrl),
    attendanceLabel(event), safeWebUrl(event.attendance?.sourceUrl),
  ];
}

function columnName(number) {
  let name = '';
  for (let i = number; i > 0; i = Math.floor((i - 1) / 26)) name = String.fromCharCode(65 + (i - 1) % 26) + name;
  return name;
}

// Style indices 2–5 are the regular, title, date and link cells. Indices
// 6–9 repeat them on the alternate row background.
function styles() {
  const formats = [];
  for (const fill of [0, 3]) {
    for (const [font, format] of [[0, 0], [2, 0], [0, 164], [3, 0]]) {
      formats.push(`<xf numFmtId="${format}" fontId="${font}" fillId="${fill}" borderId="0" xfId="0"
        applyNumberFormat="1" applyFont="1" applyFill="1" applyAlignment="1"><alignment vertical="center" wrapText="1"/></xf>`);
    }
  }
  return `<styleSheet xmlns="${ns}">
    <numFmts count="1"><numFmt numFmtId="164" formatCode="mmm d, yyyy"/></numFmts>
    <fonts count="4">
      <font><sz val="11"/><color rgb="FF202124"/><name val="Calibri"/></font>
      <font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font>
      <font><b/><sz val="11"/><color rgb="FF121212"/><name val="Calibri"/></font>
      <font><u/><sz val="11"/><color rgb="FF164D79"/><name val="Calibri"/></font>
    </fonts>
    <fills count="4">
      <fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>
      <fill><patternFill patternType="solid"><fgColor rgb="FF1D1D1F"/></patternFill></fill>
      <fill><patternFill patternType="solid"><fgColor rgb="FFF2F3F5"/></patternFill></fill>
    </fills>
    <borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>
    <cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
    <cellXfs count="10">
      <xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>
      <xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1" applyAlignment="1">
        <alignment horizontal="left" vertical="center" wrapText="1"/>
      </xf>${formats.join('')}
    </cellXfs>
    <cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>
  </styleSheet>`;
}

function worksheet({columns, entries, tableName}, sheetId) {
  const rels = [], links = [];
  const range = 'A1:' + columnName(columns.length) + (entries.length + 1);
  const widths = columns.map(([, width], i) => `<col min="${i + 1}" max="${i + 1}" width="${width}" customWidth="1"/>`);
  function row(values, n) {
    let lines = 2;
    const cells = columns.map(([, width, kind], i) => {
      const value = values[i];
      const cell = columnName(i + 1) + n;
      const base = n % 2 ? 6 : 2;
      const style = n === 1 ? 1 : base + (kind === 'date' ? 2 : kind === 'title' ? 1 : kind === 'link' ? 3 : 0);
      const attrs = `r="${cell}" s="${style}"`;
      if (value == null || value === '') return `<c ${attrs}/>`;
      if (n > 1 && (kind === 'number' || kind === 'date') && Number.isFinite(value)) {
        return `<c ${attrs}><v>${value}</v></c>`;
      }
      if (n > 1 && kind === 'link') {
        const id = externalLink(rels, value);
        if (id) links.push(`<hyperlink ref="${cell}" r:id="${id}"/>`);
      }
      // Use inline strings even for values starting with =, +, - or @. No
      // publisher-provided value can become an executable Excel formula.
      const text = String(value);
      lines = Math.max(lines, Math.ceil(text.length / (width * 0.84)));
      return `<c ${attrs} t="inlineStr"><is><t xml:space="preserve">${xml(text.replace(/_x[0-9a-f]{4}_/gi, m => '_x005F' + m))}</t></is></c>`;
    });
    const height = n === 1 ? 31 : Math.min(405, lines * 16 + 6);
    return `<row r="${n}" ht="${height}" customHeight="1">${cells.join('')}</row>`;
  }
  const header = row(columns.map(([title]) => title), 1);
  const rows = entries.map((values, i) => row(values, i + 2));
  const filter = `<autoFilter ref="${range}"/>`;
  let table = '', tableParts = '';
  if (tableName) {
    const id = rels.push({type: 'table', target: `../tables/table${sheetId}.xml`});
    const fields = columns.map(([name], i) => `<tableColumn id="${i + 1}" name="${xml(name)}"/>`);
    table = `<table xmlns="${ns}" id="${sheetId}" name="${xml(tableName)}" displayName="${xml(tableName)}" ref="${range}" totalsRowShown="0">
      ${filter}<tableColumns count="${fields.length}">${fields.join('')}</tableColumns>
      <tableStyleInfo name="TableStyleMedium1" showRowStripes="1" showColumnStripes="0"/>
    </table>`;
    tableParts = `<tableParts count="1"><tablePart r:id="rId${id}"/></tableParts>`;
  }
  const body = `<worksheet xmlns="${ns}" xmlns:r="${relationsNS}">
    <dimension ref="${range}"/>
    <sheetViews><sheetView workbookViewId="0" showGridLines="0">
      <pane xSplit="2" ySplit="1" topLeftCell="C2" activePane="bottomRight" state="frozen"/>
      <selection pane="bottomRight" activeCell="C2" sqref="C2"/>
    </sheetView></sheetViews>
    <cols>${widths.join('')}</cols><sheetData>${header}${rows.join('')}</sheetData>
    ${table ? '' : filter}${links.length ? '<hyperlinks>' + links.join('') + '</hyperlinks>' : ''}${tableParts}
  </worksheet>`;
  return {body, rels, table};
}

export function excelFile(events) {
  const entries = [], contacts = [];
  events.forEach((event, index) => {
    const people = publicContacts(event);
    const first = people[0];
    entries.push(eventRow(event, index + 1, [first?.name || first?.role, first?.email, first?.phone, people.length]));
    people.forEach((person, i) => contacts.push([
      index + 1, event.title, i ? 'Alternate ' + i : 'Primary', person.name,
      person.role, person.email, person.phone, person.url, safeWebUrl(event.url),
    ]));
  });
  const columns = eventColumns([['Primary contact', 30], ['Email', 36], ['Phone', 23], ['Contacts', 13, 'number']]);
  return excelWorkbook([{name: 'Events', columns, entries}, {name: 'Contacts', columns: contactColumns, entries: contacts}]);
}

export function excelWorkbook(sheets) {
  const tabs = sheets.map(({name}, i) => `<sheet name="${xml(name)}" sheetId="${i + 1}" r:id="rId${i + 1}"/>`);
  const parts = {
    'xl/workbook.xml': `<workbook xmlns="${ns}" xmlns:r="${relationsNS}">
      <bookViews><workbookView activeTab="0"/></bookViews>
      <sheets>${tabs.join('')}</sheets>
    </workbook>`,
    'xl/styles.xml': styles(),
    'xl/_rels/workbook.xml.rels': relationships([
      ...sheets.map((_, i) => ({type: 'worksheet', target: `worksheets/sheet${i + 1}.xml`})),
      {type: 'styles', target: 'styles.xml'},
    ]),
  };
  const types = {'xl/workbook.xml': mime + '.sheet.main+xml', 'xl/styles.xml': mime + '.styles+xml'};
  sheets.forEach((sheet, i) => {
    const {body, rels, table} = worksheet(sheet, i + 1);
    const name = 'sheet' + (i + 1) + '.xml';
    parts['xl/worksheets/' + name] = body;
    types['xl/worksheets/' + name] = mime + '.worksheet+xml';
    if (rels.length) parts['xl/worksheets/_rels/' + name + '.rels'] = relationships(rels);
    if (table) {
      const path = `xl/tables/table${i + 1}.xml`;
      parts[path] = table;
      types[path] = mime + '.table+xml';
    }
  });
  return officeFile(mime + '.sheet', parts, types, 'xl/workbook.xml');
}
