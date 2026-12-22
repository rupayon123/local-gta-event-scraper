import test from 'node:test';
import assert from 'node:assert/strict';
import { pageSizes, defaultSize, readPaging, writePaging, pageBounds, pageLinks } from '../site/pagination.js';

test('deep links preserve independent size and page, clearing defaults without touching filters', () => {
  const params = new URLSearchParams('mode=calendar&campus=all&focus=teachers&focus=students');
  const untouched = params.toString();
  for (const size of pageSizes) {
    writePaging(params, 2, size);
    assert.deepEqual(readPaging(params), {page: 2, size});
  }
  writePaging(params, 1, defaultSize);
  assert.equal(params.toString(), untouched);
  for (const invalid of ['-9', '0', '1.5', '72000x', 'Infinity', '9007199254740992']) {
    assert.deepEqual(readPaging(new URLSearchParams({page: invalid, perPage: invalid})), {page: 1, size: defaultSize});
  }
});

test('pagination clamps to a valid final page and never drops or repeats a result', () => {
  for (const count of [0, 5, 6, 18, 19, 36, 163, 13889]) {
    for (const size of pageSizes) {
      const last = pageBounds(count, 99999, size);
      assert.equal(last.page, last.pages);
      assert.equal(last.end, count);
      let previousEnd = 0;
      for (let n = 1; n <= last.pages; n++) {
        const {page, start, end} = pageBounds(count, n, size);
        assert.equal(n, page);
        assert.equal(start, previousEnd);
        assert.ok(end - start <= size);
        assert.ok(!count || end > start);
        previousEnd = end;
      }
      assert.equal(previousEnd, count);
    }
  }
});

test('desktop keeps first and last pages, mobile keeps current and neighbours', () => {
  for (const compact of [true, false]) {
    for (const total of [2, 3, 7, 8, 130, 2315]) {
      for (let current = 1; current <= total; current++) {
        const links = pageLinks(current, total, compact);
        const targets = links.filter(Boolean);
        assert.ok(links.length <= (compact ? 3 : 7));
        assert.ok(targets.includes(current));
        if (current > 1) assert.ok(targets.includes(current - 1));
        if (current < total) assert.ok(targets.includes(current + 1));
        if (!compact) {
          assert.equal(targets[0], 1);
          assert.equal(targets.at(-1), total);
        }
        assert.equal(new Set(targets).size, targets.length);
      }
    }
  }
});
