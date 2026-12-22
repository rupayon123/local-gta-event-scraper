import assert from 'node:assert/strict';
import test from 'node:test';
import { excelFile, wordFile } from '../site/office-export.js';

const rows = [
  {
    title: '=2+3 <Arts> & science 👋', start: '2027-02-02', end: '2027-02-05',
    campus: 'Collège Boréal', region: 'Toronto', venue: 'Hall A', price: 'free',
    description: 'Text\u0000 and multiple interests', url: 'https://example.org/event?a=1&b=2',
    discoveryPlatform: 'Luma', discoveryUrl: 'https://example.org/post',
    interests: ['orientation'], source: 'Organizer', sourceUrl: 'javascript:alert(1)',
    opportunity: { type: 'public-expos', status: 'review', actions: ['exhibit'],
      label: 'Ask about a booth', detail: 'Check the deadline', actionUrl: 'https://example.org/booth' },
    contacts: [
      {name: 'Events desk', phone: '+1 416 555 0183', url: 'https://example.org/contact'},
      {role: 'General inquiries', email: 'office@example.org', url: 'file:///private'},
    ],
  },
  {title: 'Second event', start: '2027-01-01T14:00Z', url: 'https://user:secret@example.org/'},
];

// Inspect the ZIP's stored local entries without a filesystem or an Office install.
async function readParts(file) {
  const data = new DataView(await file.arrayBuffer());
  const read = (offset, size) => new TextDecoder().decode(new Uint8Array(data.buffer, offset, size));
  let offset = 0;
  const parts = {};
  while (data.getUint32(offset, true) === 0x04034b50) {
    assert.equal(data.getUint16(offset + 8, true), 0);
    const length = data.getUint32(offset + 18, true);
    const nameLength = data.getUint16(offset + 26, true);
    const name = read(offset + 30, nameLength);
    offset += 30 + nameLength + data.getUint16(offset + 28, true);
    parts[name] = read(offset, length);
    offset += length;
  }
  const end = data.byteLength - 22;
  assert.equal(data.getUint32(end, true), 0x06054b50);
  assert.equal(data.getUint32(end + 16, true), offset);
  assert.equal(data.getUint16(end + 10, true), Object.keys(parts).length);
  const content = Object.values(parts).join('');
  assert.doesNotMatch(content, /javascript:|file:\/\/|secret|\u0000/);
  assert.match(content, /https:\/\/example.org\/event\?a=1&amp;b=2/);
  assert.match(content, /https:\/\/example.org\/booth/);
  assert.match(content, /https:\/\/example.org\/post/);
  return parts;
}

test('Excel preserves manual event order, typed inclusive dates, contacts and safe clickable links', async () => {
  const file = excelFile(rows);
  assert.equal(file.type, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet');
  const parts = await readParts(file);
  assert.match(parts['xl/workbook.xml'], /name="Events".*name="Contacts"/);
  const events = parts['xl/worksheets/sheet1.xml'];
  assert.match(events, /state="frozen"/);
  assert.match(events, /<autoFilter /);
  assert.doesNotMatch(events, /<f[ >]/);
  assert.match(events, /r="B2"[^>]*t="inlineStr"[^>]*><is><t[^>]*>=2\+3 &lt;Arts&gt; &amp; science 👋/);
  assert.match(events, /r="B3".*Second event/);
  const serial = day => Date.parse(day) / 86400000 + 25569;
  assert.ok(events.includes('<v>' + serial('2027-02-02') + '</v>'));
  assert.ok(events.includes('<v>' + serial('2027-02-04') + '</v>'));
  assert.match(events, /Collège Boréal/);
  assert.match(events, /Frosh &amp; orientation/);
  assert.match(events, /Exhibit or book a booth/);
  const contacts = parts['xl/worksheets/sheet2.xml'];
  assert.match(contacts, /Events desk.*\+1 416 555 0183.*General inquiries.*office@example.org/);
  assert.match(parts['xl/worksheets/_rels/sheet2.xml.rels'], /https:\/\/example.org\/contact/);
});

test('Word contains editable event headings in display order and public contact details', async () => {
  const file = wordFile(rows);
  assert.equal(file.type, 'application/vnd.openxmlformats-officedocument.wordprocessingml.document');
  const parts = await readParts(file);
  const word = parts['word/document.xml'];
  assert.match(word, /=2\+3 &lt;Arts&gt; &amp; science 👋[\s\S]*Second event/);
  assert.match(word, /Collège Boréal/);
  assert.match(word, /\+1 416 555 0183/);
  assert.match(word, /office@example.org/);
  assert.match(word, /9:00/);
  assert.match(word, /Check the deadline/);
  assert.match(parts['word/_rels/document.xml.rels'], /https:\/\/example.org\/contact/);
});
