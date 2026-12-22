import assert from 'node:assert/strict';
import test from 'node:test';
import { copilotFile } from '../site/copilot-export.js';

const events = [
  {
    title: '=2+3 & pets', start: '2027-02-01', end: '2027-02-04',
    venue: 'Pet Hall', region: 'York', municipality: 'Vaughan', url: 'https://example.org/pets',
    description: 'Indoor <expo>', source: 'Pet Club', sourceUrl: 'https://example.org/',
    opportunity: {type: 'pet-shows', actions: ['exhibit'], status: 'review',
      detail: 'Confirm before applying', actionUrl: 'https://example.org/booths'},
    contacts: [
      {name: 'Desk', role: 'Bookings', email: 'desk@example.org', phone: '+1 416 555 0150'},
      {name: 'Club', role: 'Office', phone: '416 555 0101', url: 'https://example.org/office'},
      {name: 'More', email: 'other@example.org', url: 'javascript:alert(1)'},
    ],
  },
  {title: 'Second event', start: '2027-01-01T02:00Z', contacts: [{email: 'invalid'}],
    url: 'https://person:secret@example.org/'},
];

test('Copilot workbook contains one filterable table with matching headers and data range', async () => {
  const file = copilotFile(events);
  assert.equal(file.type, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet');
  // The local OOXML writer uses stored (uncompressed) ZIP entries.
  const xml = await file.text();
  assert.equal(xml.match(/<sheet /g).length, 1);
  assert.equal(xml.match(/<table /g).length, 1);
  assert.match(xml, /PartName="\/xl\/tables\/table1.xml".*spreadsheetml\.table\+xml/);
  const sheet = xml.match(/<worksheet [\s\S]*?<\/worksheet>/)[0];
  const table = xml.match(/<table [\s\S]*?<\/table>/)[0];
  const relation = sheet.match(/<tablePart r:id="(rId\d+)"/)[1];
  assert.ok(xml.includes('Id="' + relation + '" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/table" Target="../tables/table1.xml"'));
  const range = sheet.match(/<dimension ref="(A1:[A-Z]+3)"/)[1];
  assert.match(sheet, /state="frozen"/);
  assert.doesNotMatch(sheet, /<autoFilter/);
  assert.ok(table.includes('displayName="GTAEvents" ref="' + range + '"'));
  assert.ok(table.includes('<autoFilter ref="' + range + '"/>'));
  const fields = [...table.matchAll(/<tableColumn id="\d+" name="([^"]+)"/g)].map(match => match[1]);
  assert.equal(new Set(fields).size, fields.length);
  const rows = [...sheet.matchAll(/<row [\s\S]*?<\/row>/g)].map(match => match[0]);
  assert.equal(rows.length, 3);
  for (const row of rows) assert.equal(row.match(/<c /g).length, fields.length);
  assert.deepEqual([...rows[0].matchAll(/<t [^>]*>([^<]+)<\/t>/g)].map(match => match[1]), fields);
});

test('Copilot preserves dates, order, participation and all public contacts without executing publisher text', async () => {
  const xml = await copilotFile(events).text();
  const rows = [...xml.matchAll(/<row [\s\S]*?<\/row>/g)].map(match => match[0]);
  assert.match(rows[1], /t="inlineStr"><is><t[^>]*>=2\+3 &amp; pets/);
  assert.match(rows[1], /Desk.*Bookings.*desk@example.org.*\+1 416 555 0150.*Club.*Office.*416 555 0101.*other@example.org/);
  assert.match(rows[1], /Exhibit or book a booth.*Confirm before applying.*Indoor &lt;expo&gt;/);
  assert.match(rows[2], /Second event/);
  assert.doesNotMatch(rows[2], /desk@example.org|Club|invalid/);
  const serial = day => '<v>' + (Date.parse(day) / 86400000 + 25569) + '</v>';
  assert.ok(rows[1].includes(serial('2027-02-01')) && rows[1].includes(serial('2027-02-03')));
  assert.ok(rows[2].includes(serial('2026-12-31')));
  for (const path of ['pets', 'booths', 'office']) assert.ok(xml.includes('Target="https://example.org/' + path + '"'));
  assert.doesNotMatch(xml, /<f[ >]|javascript:|secret/);
  assert.throws(() => copilotFile([]), /Choose at least one event/);
});
