import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { REGIONS, GTA_REGIONS, matchesRegion } from '../site/campus.js';
import { normalizeFilters } from '../worker/subscriptions.js';

test('all active calendar regions are selectable across views and accepted by the alert worker', () => {
  const read = file => readFileSync(new URL('../' + file, import.meta.url), 'utf8');
  const areas = [...new Set(JSON.parse(read('config/sources.json')).map(r => r.region))].sort();
  assert.deepEqual(areas, [...REGIONS].sort());
  for (const area of areas) {
    assert.deepEqual(normalizeFilters({regions: [area]}).regions, [area]);
    assert.equal(matchesRegion({region:area}, 'GTA'), GTA_REGIONS.includes(area));
    for (const page of ['explore', 'calendar', 'alerts']) {
      const select = read('site/' + page + '.html').match(/<select[^>]+name="region"[^>]*>([\s\S]+?)<\/select>/)[1];
      assert.ok(select.includes('value="' + area + '"'), page + ' lacks ' + area);
    }
  }
});
