import {test} from 'node:test';
import assert from 'node:assert/strict';
import {regionalCalendar} from '../hosting/pages/proxy.js';
const req = suffix => new Request('https://example.org/api/calendars/'+suffix);
test('municipal calendars accept only fixed sources and dates', async () => {
  for (const id of ['other', 'halton-region?url=https://example.com']) {
    const reply = await regionalCalendar(req(id), () => assert.fail('unexpected external request'));
    assert.equal(reply.status,404);
  }
  const reply = await regionalCalendar(req('halton-region'), url => {
    assert.equal(url.hostname, 'www.halton.ca');
    return Response.json([{nodeID:42,title:'Community open house',startDate:'2027-01-01',unlisted:'hidden'}]);
  });
  assert.equal(reply.status,200);
  const data=await reply.json();
  assert.ok(data.start.match(/^\d{4}-\d\d-\d\d$/));
  assert.equal(Date.parse(data.end)-Date.parse(data.start),90*86400000);
  assert.deepEqual(data.events,[{nodeID:42,title:'Community open house',startDate:'2027-01-01'}]);
});
test('missing, malformed and incomplete calendars are not a successful refresh', async () => {
  for (const fake of [new Response('',{status:403}),Response.json({events:[{}]}),Response.json({events:[],total_pages:3})]) {
    const reply=await regionalCalendar(req('credit-valley-terra-cotta'),()=>fake);
    assert.equal(reply.status,503);
  }
});
