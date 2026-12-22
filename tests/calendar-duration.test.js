import assert from 'node:assert/strict';
import test from 'node:test';
import {eventDuration} from '../site/calendar-duration.js';

test('multi-day calendar colours use full inclusive dates across month and year boundaries', () => {
  for (const [end, days, key] of [
    ['2026-12-31', 2, 'short'], ['2027-01-01', 3, 'short'], ['2027-01-02', 4, 'medium'],
    ['2027-01-05', 7, 'medium'], ['2027-01-06', 8, 'long'], ['2027-02-28', 61, 'long'],
  ]) assert.deepEqual(eventDuration('2026-12-30', end), {days, key});
});

test('single-day events stay neutral, and daylight saving time does not affect duration', () => {
  assert.equal(eventDuration('2027-01-02', '2027-01-02'), null);
  assert.equal(eventDuration('2027-01-02', '2027-01-01'), null);
  assert.deepEqual(eventDuration('2027-03-13', '2027-03-15'), {days: 3, key: 'short'});
  assert.deepEqual(eventDuration('2027-11-06', '2027-11-09'), {days: 4, key: 'medium'});
});
