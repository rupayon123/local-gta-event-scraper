import test from 'node:test';
import assert from 'node:assert/strict';
import { FOCUS_LABELS, eventFocusLabels, focusChoice, matchesFocus } from '../site/event-focus.js';

test('combined interest renders once and handles existing links, saved records, and mixed selections', () => {
  assert.equal(FOCUS_LABELS.get('healthcare'), 'Doctors & nurses');
  assert.equal(FOCUS_LABELS.get('finance'), 'Finance & money');
  assert.equal(FOCUS_LABELS.has('doctors') || FOCUS_LABELS.has('nurses'), false);
  const fromLink = new URLSearchParams('focus=nurses&focus=doctors&focus=healthcare&focus=finance');
  assert.deepEqual([...new Set(fromLink.getAll('focus').map(focusChoice))], ['healthcare', 'finance']);
  for (const audiences of [['doctors'], ['nurses'], ['doctors', 'nurses'], ['healthcare']]) {
    assert.deepEqual(eventFocusLabels({audiences}), ['Doctors & nurses']);
    assert.equal(matchesFocus({audiences}, ['healthcare', 'finance']), true);
    assert.equal(matchesFocus({audiences}, ['finance']), false);
  }
  assert.deepEqual(eventFocusLabels({interests: ['finance']}), ['Finance & money']);
  assert.equal(matchesFocus({interests: ['finance']}, ['healthcare', 'finance']), true);
  assert.equal(matchesFocus({interests: ['markets']}, ['finance']), false);
});
