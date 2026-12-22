import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { CAMPUSES, matchesCampus, validCampus } from '../site/campus.js';
import { matchesFocus } from '../site/event-focus.js';

test('every campus feed and reviewed school can be selected for alerts', () => {
  const registry = name => JSON.parse(readFileSync(new URL('../config/' + name + '.json', import.meta.url), 'utf8'));
  const curated = registry('opportunities');
  const rows = [...registry('sources'), ...curated.sources, ...curated.events];
  const schools = new Set(rows.map(row => row.campus).filter(Boolean));
  assert.deepEqual([...schools].sort(), [...CAMPUSES].sort());
  for (const name of schools) assert.ok(validCampus(name));
  assert.ok(validCampus('all') && validCampus(''));
});

test('campus affiliation, student audiences and Frosh filter independently', () => {
  const student = {audiences: ['post-secondary students']};
  const orientation = {...student, campus: 'Seneca Polytechnic', interests: ['orientation']};
  assert.equal(matchesCampus(student, 'all'), false);
  assert.ok(matchesFocus(student, ['students']));
  assert.ok(matchesCampus(orientation, 'all'));
  assert.ok(matchesCampus(orientation, 'Seneca Polytechnic'));
  assert.ok(matchesFocus(orientation, ['orientation']));
  assert.equal(matchesFocus(student, ['orientation']), false);
  assert.equal(matchesCampus(orientation, 'York University'), false);
});

test('exclude campuses hides only institutional events and GTA only excludes nearby cities', async () => {
  const {matchesRegion, campusLabel} = await import('../site/campus.js');
  const campus = {campus:'University of Waterloo',region:'Waterloo'};
  assert.ok(validCampus('exclude'));
  assert.equal(campusLabel('exclude'), 'Exclude campuses');
  assert.ok(matchesCampus({audiences:['post-secondary students']}, 'exclude'));
  assert.equal(matchesCampus(campus,'exclude'),false);
  assert.equal(matchesRegion(campus,'GTA'),false);
  assert.ok(matchesRegion(campus, 'Waterloo'));
  assert.ok(matchesRegion({region:'York'}, 'GTA'));
});
