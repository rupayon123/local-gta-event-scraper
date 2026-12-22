import assert from 'node:assert/strict';
import test from 'node:test';
import {simcoeRows} from '../hosting/regional/simcoe.js';

const start = '2026-12-22', end = '2027-12-22';
const barrie = 'https://www.barrie.ca/community-recreation-environment/community-events';
const path = '/community-recreation-environment/community-events/';
const drupal = entries => '<script type="application/json" data-drupal-selector="drupal-settings-json">' +
  JSON.stringify({fullCalendarView:[{calendar_options:JSON.stringify({timeZone:'America/Toronto',events:entries}),
    token:'private-setting'}]}) + '</script>';
const market = {title:'Friday Harbour Holiday Market', eid:'16548-D-0', url:path+'friday-harbour-holiday-market',
  start:'2026-11-20', end:'2026-12-28', allDay:true, des:'Unused body'};

test('Barrie reads only public fields and handles exclusive all-day dates and bounded URLs', async () => {
  const seen = [];
  const rows = await simcoeRows('barrie-community',start,end,async url => {
    seen.push(url);
    if (url === barrie) return drupal([market, {...market, end:start}, {...market,start:end},
      {...market,url:'https://example.org/'}, {...market,url:path+'../private'}, {...market,title:'Cancelled event'}]);
    return [['Contact','Emma Hamilton'],['Location','Friday Harbour'],['Organization','Friday Harbour'],
      ['Cost','Complimentary admission and parking']].map(([label,value]) =>
        '<div class="field__label">'+label+'</div><div class="field__item">'+value+'</div>').join('');
  });
  assert.deepEqual(seen,[barrie,barrie+'/friday-harbour-holiday-market']);
  assert.equal(rows.length,1);
  assert.equal(rows[0].municipality,'Innisfil');
  assert.equal(rows[0].contacts[0].name,'Emma Hamilton');
  assert.equal(rows[0].price,'free');
  assert.equal(rows[0].externalId,market.eid);
  assert.doesNotMatch(JSON.stringify(rows),/Unused body|private-setting|<div/);
});

test('Innisfil calendar uses each occurrence time and does not follow off-site links', async () => {
  const card = '<div data-calendar-list-result><a href="/community-recreation/events/2027-02-13-free-public-skating-irc">Free Public Skating - IRC</a>'
    + '<time datetime="2027-02-13T12:30:00-05:00"></time><time datetime="2027-02-13T13:50:00-05:00"></time></div>';
  const repeat = card.replaceAll('datetime="2027-02-13', 'datetime="2027-02-27');
  const rows = await simcoeRows('innisfil-community',start,end,async url => {
    assert.equal(url,'https://www.innisfil.ca/community-recreation/events');
    return card + repeat + card + card.replace('/community-recreation/','https://example.org/');
  });
  assert.equal(rows.length,2);
  assert.equal(rows[0].url,rows[1].url);
  assert.equal(rows[1].start,'2027-02-27T12:30:00-05:00');
  assert.equal(rows[1].end,'2027-02-27T13:50:00-05:00');
});

test('Unknown, empty and oversized calendars fail but optional detail failure preserves the calendar', async () => {
  await assert.rejects(simcoeRows('invalid',start,end,assert.fail),/Unknown/);
  await assert.rejects(simcoeRows('innisfil-community',start,end,async () => '<html/>'),/Invalid/);
  await assert.rejects(simcoeRows('barrie-community',start,end,async () => drupal(Array(901).fill(market))),/Invalid/);
  let calls = 0;
  const rows = await simcoeRows('barrie-community',start,end,async () => {
    if (++calls === 1) return drupal([market]);
    throw new Error('Unavailable');
  });
  assert.equal(calls,2);
  assert.equal(rows[0].title,market.title);
});
