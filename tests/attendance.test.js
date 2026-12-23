import assert from 'node:assert/strict';
import test from 'node:test';
import {attendanceData, attendanceLabel, attendanceShort} from '../site/attendance.js';
import {formatEventBrief} from '../site/event-tools.js';
import {csvFile} from '../site/saved-export.js';
import {eventColumns,eventRow} from '../site/office-export.js';

const event = {id:'sample',title:'Community fair',start:'2027-02-15',url:'https://example.org',
  attendance:{kind:'expected',count:7000,upper:8000,wholeEvent:true,sourceUrl:'https://example.org/source'}};

test('unknown, hidden or invalid figures cannot read as zero participants',()=>{
  for(const attendance of [undefined,{}, {kind:'rsvp',count:0},{kind:'registered',count:-1},
      {kind:'historical',count:999},{kind:'wrong',count:3,label:'3 attendees'}]){
    assert.equal(attendanceLabel({attendance}),'Attendance not published');
    assert.equal(attendanceShort({attendance}),'—');
  }
});
test('short and full text identify the range, scope and kind of evidence',()=>{
  assert.equal(attendanceLabel(event),'7,000–8,000 expected · full event');
  assert.equal(attendanceShort(event),'7,000–8,000 exp. total');
  assert.equal(attendanceLabel({attendance:{kind:'capacity',count:15}}),'Capacity · 15');
  assert.equal(attendanceLabel({attendance:{kind:'rsvp',count:1}}),'1 RSVP');
  assert.equal(attendanceLabel({attendance:{kind:'average',year:2025,count:20}}),'2025 library avg. · 20 per session');
  assert.equal(attendanceLabel({attendance:{kind:'historical',count:9876,year:2026,visits:true}}),'9,876 visits in 2026');
});
test('snapshots keep only safe public aggregate fields',()=>{
  assert.deepEqual(attendanceData({attendance:{count:7,kind:'registered',names:['guest'],sourceUrl:'javascript:void(0)'}}),{count:7,kind:'registered'});
});
test('attendance and its source travel with copied briefs and spreadsheets', async()=>{
  const text = formatEventBrief(event);
  const csv = await csvFile([event]).text();
  for(const output of [csv, text]){
    assert.ok(output.includes(attendanceLabel(event)));
    assert.ok(output.includes(event.attendance.sourceUrl));
  }
  const cells = eventRow(event,1,[]);
  assert.equal(cells.length,eventColumns([]).length);
  assert.deepEqual(cells.slice(-2),[attendanceLabel(event),event.attendance.sourceUrl]);
});
