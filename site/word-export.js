import { attendanceLabel } from './attendance.js';
import { officeFile, xml, relationships, externalLink } from './office-zip.js';
import { eventPlace, leadTimeLabel, publicContacts, safeWebUrl, scheduleLabel } from './event-tools.js';
import { ACTIONS, EVENT_FORMATS, eventFocusLabels } from './event-focus.js';

const docx = 'application/vnd.openxmlformats-officedocument.wordprocessingml';
const word = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main';
const rel = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships';
const types = { arts: 'Arts & culture', food: 'Food & markets', sports: 'Sports & recreation' };
const statusLabels = {
  'organizer-invites': 'The organizer invites participation. Confirm availability before applying.',
  'drive-through-visit': 'Drive-through visit',
  review: 'Confirm participation with the organizer.',
};

function paragraphStyle(id, name, size, before, after, heading = false) {
  const normal = id === 'Normal';
  return `<w:style w:type="paragraph" w:styleId="${id}" ${normal ? 'w:default="1"' : ''}>
    <w:name w:val="${name}"/>${normal ? '' : '<w:basedOn w:val="Normal"/>'}<w:next w:val="Normal"/><w:qFormat/>
    <w:pPr>${heading ? '<w:keepNext/>' : ''}<w:keepLines/><w:widowControl/>
      <w:spacing w:before="${before}" w:after="${after}" w:line="264" w:lineRule="auto"/>
      ${id === 'Heading1' ? '<w:outlineLvl w:val="0"/>' : ''}
    </w:pPr>
    <w:rPr><w:rFonts w:ascii="Arial" w:hAnsi="Arial"/>${heading ? '<w:b/>' : ''}
      <w:color w:val="${heading ? '111111' : normal ? '292929' : '505050'}"/><w:sz w:val="${size}"/>
    </w:rPr>
  </w:style>`;
}

const styles = `<w:styles xmlns:w="${word}">
  ${paragraphStyle('Normal', 'Normal', 22, 0, 55)}
  ${paragraphStyle('Title', 'Title', 40, 0, 100, true)}
  ${paragraphStyle('Heading1', 'heading 1', 30, 240, 85, true)}
  ${paragraphStyle('Metadata', 'Metadata', 20, 0, 55)}
</w:styles>`;

function run(value, format = '') {
  return `<w:r>${format ? '<w:rPr>' + format + '</w:rPr>' : ''}<w:t xml:space="preserve">${xml(value)}</w:t></w:r>`;
}

function paragraph(body, style = 'Normal', keep = false, asField = false) {
  const alignment = asField ? '<w:tabs><w:tab w:val="left" w:pos="2340"/></w:tabs><w:ind w:left="2340" w:hanging="2340"/>' : '';
  return `<w:p><w:pPr><w:pStyle w:val="${style}"/>${keep ? '<w:keepNext/>' : ''}${alignment}</w:pPr>${body}</w:p>`;
}

function feature(value, fallback) {
  if (value === true) return fallback;
  return Array.isArray(value) ? value.filter(Boolean).join(', ') : value || '';
}

function eventSection(event, links, now) {
  const rows = [];
  function field(label, body, style = 'Normal') {
    rows.push({ body: run(label, '<w:b/>') + '<w:r><w:tab/></w:r>' + body, style, asField: true });
  }
  function line(label, value) {
    if (value) field(label, run(value));
  }
  // Repeated event, contact and application URLs only need one clickable link per brief.
  const seen = new Set();
  function link(label, value) {
    const url = safeWebUrl(value);
    if (!url || seen.has(url)) return;
    const id = externalLink(links, url);
    if (!id) return;
    seen.add(url);
    field(label,
      `<w:hyperlink r:id="${id}">${run(url, '<w:u w:val="single"/>')}</w:hyperlink>`, 'Metadata');
  }

  rows.push({ body: run(event.title), style: 'Heading1' });
  rows.push({ body: run(scheduleLabel(event), '<w:b/>') });
  line('Location', eventPlace(event) || 'Venue unlisted');
  line('Attendance', attendanceLabel(event));
  line('Region', event.region && event.region !== event.municipality ? event.region : '');
  line('Planning time', leadTimeLabel(event, now));
  const category = String(event.category || 'other');
  line('Category', Object.hasOwn(types, category) ? types[category] : category[0].toUpperCase() + category.slice(1));
  line('Admission', event.price === 'free' ? 'Free' : event.price === 'paid' ? 'Paid' : 'Price unlisted');
  line('Accessibility', feature(event.accessibility, 'Organizer mentions accessibility') || 'Check with the organizer.');
  const topics = eventFocusLabels(event);
  const season = feature(event.seasonal, 'Seasonal');
  if (season && !topics.includes(season)) topics.push(season);
  line('Interests', topics.join(', '));
  line('Source', event.sourceName || event.source);
  if (event.description) rows.push({ body: run(event.description) });
  const opportunity = event.opportunity;
  if (opportunity) {
    line('Opportunity', EVENT_FORMATS.get(opportunity.type) || opportunity.label);
    line('Participation', (opportunity.actions || []).map(key => ACTIONS.get(key)).filter(Boolean).join(', '));
    if (opportunity.detail) rows.push({ body: run(opportunity.detail) });
    if (Object.hasOwn(statusLabels, opportunity.status)) {
      rows.push({ body: run(statusLabels[opportunity.status]), style: 'Metadata' });
    }
    line('Next step', opportunity.label);
    link('Action link', opportunity.actionUrl);
  }
  link('Event website', event.url);
  link('Source website', event.sourceUrl);
  link(event.discoveryPlatform || 'Announcement', event.discoveryUrl);

  const contacts = publicContacts(event);
  contacts.forEach((contact, index) => {
    const identifying = [contact.name, contact.role].filter(Boolean).join(', ');
    const details = [contact.email, contact.phone].filter(Boolean).join('     ');
    line(index === 0 ? 'Contact' : 'Additional contact', identifying || details);
    if (identifying && details) line('', details);
    link('Contact page', contact.url);
  });
  if (!contacts.length) line('Contact', 'Direct contact details are unlisted.');
  // Keep a brief together when it fits. Long briefs still flow onto the next page.
  return rows.map(({body, style, asField}, i) => paragraph(body, style, i + 1 < rows.length, asField)).join('');
}

export function wordFile(events) {
  const now = new Date();
  const date = new Intl.DateTimeFormat('en-CA', { dateStyle: 'long', timeZone: 'America/Toronto' }).format(now);
  const links = [{ type: 'styles', target: 'styles.xml' }, { type: 'footer', target: 'footer1.xml' }];
  const caption = `${events.length} saved ${events.length === 1 ? 'event' : 'events'} as of ${date}. All times are local to Toronto.`;
  const document = `<w:document xmlns:w="${word}" xmlns:r="${rel}"><w:body>
    ${paragraph(run('GTA event briefs'), 'Title')}
    ${paragraph(run(caption), 'Metadata', events.length > 0)}
    ${events.map(event => eventSection(event, links, now)).join('')}
    <w:sectPr><w:footerReference w:type="default" r:id="rId2"/>
      <w:pgSz w:w="12240" w:h="15840"/>
      <w:pgMar w:top="1170" w:right="1440" w:bottom="1170" w:left="1440" w:header="720" w:footer="720" w:gutter="0"/>
    </w:sectPr>
  </w:body></w:document>`;
  return officeFile(docx + '.document', {
    'word/document.xml': document,
    'word/styles.xml': styles,
    'word/footer1.xml': `<w:ftr xmlns:w="${word}"><w:p><w:pPr><w:pStyle w:val="Metadata"/>
      <w:tabs><w:tab w:val="right" w:pos="9360"/></w:tabs></w:pPr>
      ${run('Local GTA & Ontario Event Hunter')}<w:r><w:tab/></w:r><w:fldSimple w:instr="PAGE"/></w:p></w:ftr>`,
    'word/_rels/document.xml.rels': relationships(links),
  }, {
    'word/document.xml': docx + '.document.main+xml',
    'word/styles.xml': docx + '.styles+xml',
    'word/footer1.xml': docx + '.footer+xml',
  }, 'word/document.xml');
}
