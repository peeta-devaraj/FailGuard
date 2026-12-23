import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { checkDraft, compareDraft, draftOf, isHistorical, labDraft, matchDraft, outcomes, placements, setupKey } from '../src/archive-index.mjs';
import { buildIndex } from '../recordings.mjs';

const read = name => JSON.parse(fs.readFileSync(new URL(name, import.meta.url), 'utf8'));
const rows = read('../src/recording-index.json');
const { setup } = read('../src/experiment-catalog.json');
const row = id => rows.find(item => item.id === id);
const lines = id => outcomes(row(id)).map(line => `${line.name}: ${line.result}`);

test('the published index equals one built from the 35 recording files', () => {
  assert.deepEqual(rows, buildIndex());
  assert.equal(rows.length, 35);
  assert.equal(rows.filter(isHistorical).length, 7);
  assert.equal(rows.filter(item => item.repeat).length, 5);
  assert.equal(new Set(rows.map(item => item.id)).size, 35);
});

test('every recording is on the map, and workspace pairs have two starts', () => {
  const places = placements(rows, rows);
  assert.equal(new Set(places.flatMap(item => item.rows.map(entry => entry.id))).size, 35);
  assert.equal(places.reduce((sum, item) => sum + item.rows.length, 0), 35 + 8);
});

test('an unedited draft always finds its own recording and passes its range check', () => {
  for (const item of rows) {
    const draft = draftOf(item);
    assert.ok(matchDraft(rows, draft).matches.includes(item), item.id);
    assert.deepEqual(compareDraft(item, draft), []);
    assert.equal(checkDraft(draft, setup).code, 'valid', item.id);
  }
});

test('a match needs position, comparison, disturbance and every chosen surface', () => {
  const draft = draftOf(row('103bbfd967f1'));
  const ids = change => matchDraft(rows, { ...draft, ...change }).matches.map(item => item.id);
  assert.deepEqual(ids({}), ['103bbfd967f1']);
  assert.deepEqual(ids({ surfaces: ['high'] }), ['103bbfd967f1']);
  assert.deepEqual(ids({ setup: 'learned_policy/baseline' }), ['1090d969e89e']);
  for (const change of [{ x: '8.5' }, { x: '9.0001' }, { x: '' }, { x: '9e0' }, { surfaces: [] }, { setup: 'recovery_methods/clean' }]) assert.deepEqual(ids(change), []);
  const corner = draftOf(row('f4423a04cbd0'));
  assert.deepEqual(matchDraft(rows, { ...corner, surfaces: ['original'] }).matches, []);
  assert.equal(matchDraft(rows, { ...corner, surfaces: ['original'] }).here.length, 3);
  assert.deepEqual(matchDraft(rows, draftOf(row('live-60c6dfc85cdf0529'))).matches.map(item => item.id), ['live-a945169e54dbdb9c', 'live-60c6dfc85cdf0529']);
});

test('an edited draft names its changes and never alters the recording', () => {
  const recording = structuredClone(row('103bbfd967f1'));
  assert.deepEqual(compareDraft(recording, { ...draftOf(recording), x: '8.5', y: '−14' }), ['X 9 → 8.5']);
  assert.deepEqual(compareDraft(recording, { ...draftOf(recording), surfaces: ['low'] }), ['surfaces']);
  assert.deepEqual(recording, row('103bbfd967f1'));
});

test('outcomes state the recorded result only', () => {
  assert.deepEqual(lines('live-a945169e54dbdb9c'), ['Standard: stopped F48 · hold geometry', 'Guarded regrasp: stacked F137 · held']);
  assert.deepEqual(lines('live-4cb2f6dbe0bbccb0'), ['Standard · clean: stacked F102 · held', 'Standard · jaw fault: stopped F54 · hold geometry']);
  assert.deepEqual(lines('fault-a1')[1], 'Earlier regrasp variant: stopped F47 · hold geometry');
  assert.deepEqual(lines('1090d969e89e'), ['No recovery, fixed retry: no stack in 200 controls, all 3 surfaces', 'Carry and place: stacked at 135 / 135 / 102 controls']);
  assert.deepEqual(lines('becc5ae96dba'), ['No recovery: no stack in 200 controls', 'Fixed retry: stacked at 150 controls', 'Carry and place: stacked at 122 controls']);
  assert.equal(row('live-636705caab9e9193').valid, false);
  assert.equal(row('live-636705caab9e9193').delivered, false);
});

test('the Lab receives its own comparison, or only the position', () => {
  assert.deepEqual(labDraft({ ...draftOf(row('source-a1')), x: '8.5' }), { x: '8.5', y: '-7.802', mode: 'conditions', experiment: 'source_push' });
  assert.deepEqual(labDraft(draftOf(row('103bbfd967f1'))), { x: '9', y: '-14', mode: 'methods', experiment: 'jaw_fault' });
  assert.equal(setupKey(row('workspace-01')), 'workspace/clean');
});
