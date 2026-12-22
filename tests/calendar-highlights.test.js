import assert from 'node:assert/strict';
import test from 'node:test';
import {dailyHighlights, previewFirst} from '../site/calendar-highlights.js';

const item = (title, last = '2027-01-10', opportunity = false) =>
  ({first:'2027-01-10', last, event:{title, opportunity}});

test('daily previews leave multi-day events to the bars and use distinct names', () => {
  const events = [item('Festival', '2027-01-13'), item('Workshop'), item('workshop  '), item('Open house'),
    item('Fair', undefined, true), item('Talk')];
  const highlights = dailyHighlights(events);
  assert.deepEqual(highlights.map(row => row.event.title), ['Fair', 'Workshop', 'Open house']);
  assert.deepEqual(previewFirst(events, highlights), [events[4], events[1], events[3], events[0], events[2], events[5]]);
  assert.equal(events[0].event.title, 'Festival');
});

test('preview titles adapt to the filtered set and rotate repeated listings without removing them', () => {
  const events = [item('Repeated'), item('New'), item('Featured', undefined, true)];
  assert.deepEqual(dailyHighlights(events, new Set(['Repeated','Featured']), 2), [events[2], events[1]]);
  assert.deepEqual(dailyHighlights(events.slice(0,1)), [events[0]]);
  assert.deepEqual(dailyHighlights([item('Extended', '2027-02-01')]), []);
  assert.deepEqual(dailyHighlights([]), []);
});
