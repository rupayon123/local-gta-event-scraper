// A small, uncompressed OOXML package. All filenames and relation types are
// supplied by the exporters. Event text never determines a part name.
import { safeWebUrl } from './event-tools.js';

const office = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships';
const packageNS = 'http://schemas.openxmlformats.org/package/2006';
const declaration = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>';
const encoder = new TextEncoder();

export function xml(value) {
  return String(value ?? '').replace(/[^\t\n\r\u0020-\ud7ff\ue000-\ufffd\u{10000}-\u{10ffff}]/gu, '')
    .replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;').replaceAll("'", '&apos;');
}

export function relationships(entries) {
  const items = entries.map(({type, target}, i) =>
    `<Relationship Id="rId${i + 1}" Type="${office}/${type}" Target="${xml(target)}"${type === 'hyperlink' ? ' TargetMode="External"' : ''}/>`);
  return `<Relationships xmlns="${packageNS}/relationships">${items.join('')}</Relationships>`;
}

export function externalLink(entries, url) {
  const target = safeWebUrl(url);
  return target ? 'rId' + entries.push({type: 'hyperlink', target}) : '';
}

const crcTable = Uint32Array.from({ length: 256 }, (_, byte) => {
  let n = byte;
  for (let i = 0; i < 8; i++) n = n & 1 ? (n >>> 1) ^ 0xedb88320 : n >>> 1;
  return n;
});

function crc32(bytes) {
  let crc = 0xffffffff;
  for (const b of bytes) crc = (crc >>> 8) ^ crcTable[(crc ^ b) & 255];
  return (crc ^ 0xffffffff) >>> 0;
}

function zip(mime, parts) {
  const files = [], directory = [];
  let offset = 0, size = 0;
  for (const [path, xmlPart] of Object.entries(parts)) {
    const name = encoder.encode(path);
    const data = encoder.encode(declaration + xmlPart);
    // Local header. STORE needs no compressor or third-party script.
    const header = new DataView(new ArrayBuffer(30));
    header.setUint32(0, 0x04034b50, true);
    header.setUint16(4, 20, true);
    header.setUint16(6, 0x0800, true); // UTF-8
    header.setUint16(12, 33, true); // ZIP epoch, January 1 1980
    header.setUint32(14, crc32(data), true);
    header.setUint32(18, data.length, true);
    header.setUint32(22, data.length, true);
    header.setUint16(26, name.length, true);
    files.push(header, name, data);

    // The central-directory header shares the local file metadata.
    const record = new DataView(new ArrayBuffer(46));
    record.setUint32(0, 0x02014b50, true);
    record.setUint16(4, 20, true);
    new Uint8Array(record.buffer).set(new Uint8Array(header.buffer, 4, 26), 6);
    record.setUint32(42, offset, true);
    directory.push(record, name);
    offset += header.byteLength + name.length + data.length;
    size += record.byteLength + name.length;
  }
  const end = new DataView(new ArrayBuffer(22));
  end.setUint32(0, 0x06054b50, true);
  end.setUint16(8, directory.length / 2, true);
  end.setUint16(10, directory.length / 2, true);
  end.setUint32(12, size, true);
  end.setUint32(16, offset, true);
  return new Blob([...files, ...directory, end], {type: mime});
}

export function officeFile(mime, parts, contentTypes, main) {
  const overrides = Object.entries(contentTypes).map(([name, type]) =>
    `<Override PartName="/${name}" ContentType="${type}"/>`);
  return zip(mime, {
    '[Content_Types].xml': `<Types xmlns="${packageNS}/content-types">
      <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
      <Default Extension="xml" ContentType="application/xml"/>${overrides.join('')}</Types>`,
    '_rels/.rels': relationships([{type: 'officeDocument', target: main}]),
    ...parts,
  });
}
