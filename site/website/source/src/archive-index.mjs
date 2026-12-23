// Selection, wording and draft matching for the 35 retained recordings.
import { placementCheck } from './experiment-geometry.mjs';
import { strategies } from './strategies.mjs';

export const kinds = {
  recovery_methods: 'Recovery methods', live_condition: 'Condition effect',
  fault_recovery: 'Earlier fault recovery', workspace: 'Workspace survey',
};
const conditions = { clean: 'clean', jaw_fault: 'jaw fault', source_push: 'source push', held_tug: 'held tug' };
const pushes = {
  off: 'no push', baseline: 'baseline push, 3 cm nominal slide', 'corner-1': 'push +X at 1×',
  'corner-15': 'push +X at 1.5×', 'corner-2': 'push +X at 2×',
};
// The Lab accepts these two comparisons. Everything else here can only be replayed.
const labModes = { recovery_methods: 'methods', live_condition: 'conditions' };
export const labBounds = { x_cm: [-16, 16], y_cm: [-23, 23] };

const pair = key => key.split('/');
export const isHistorical = row => row.group === 'demonstration';
export const setupKey = row => `${row.comparison}/${row.condition ?? row.mode}`;
export const isLearned = key => key.startsWith('learned_policy/');

export function setupName(key) {
  const [comparison, condition] = pair(key);
  return isLearned(key) ? `Learned policy · ${pushes[condition]}` : `${kinds[comparison]} · ${conditions[condition]}`;
}

export function setupGroups(rows) {
  const keys = [...new Set(rows.map(setupKey))];
  const inLab = key => pair(key)[0] in labModes;
  return [
    ['Later controller · the Lab can check these', keys.filter(inLab)],
    ['Later controller · recordings only', keys.filter(key => !inLab(key) && !isLearned(key))],
    ['Historical learned policy · recordings only', keys.filter(isLearned)],
  ];
}

export const number = value => String(value).replace('-', '−');
export const place = point => `(${point.map(number).join(', ')})`;
export const placeText = row => row.sources.length === 1 ? place(row.sources[0])
  : row.sources.map((point, lane) => `${'AB'[lane]} ${place(point)}`).join(' · ');

function laneNames(row) {
  if (row.comparison === 'workspace') return ['Standard', 'Standard'];
  if (row.comparison === 'live_condition') return ['Standard · clean', `Standard · ${conditions[row.condition]}`];
  return ['Standard', row.comparison === 'fault_recovery' ? 'Earlier regrasp variant' : 'Guarded regrasp'];
}

const laneOutcome = lane => lane.stacked === null
  ? `stopped F${lane.controls} · ${lane.reason === 'geometric_hold_lost' ? 'hold geometry' : lane.reason.replaceAll('_', ' ')}`
  : `stacked F${lane.stacked} · ${lane.held ? 'held' : 'retreat incomplete'}`;

function methodOutcome(results) {
  const controls = [...new Set(results.map(result => result.controls))];
  const scope = results.length > 1 && controls.length === 1 ? `, all ${results.length} surfaces` : '';
  if (results.every(result => result.success)) return `stacked at ${results.length > 1 && controls.length > 1
    ? results.map(result => result.controls).join(' / ') : controls[0]} controls${scope}`;
  if (results.every(result => !result.success) && controls.length === 1) return `no stack in ${controls[0]} controls${scope}`;
  return results.map(result => `${result.success ? 'stacked at' : 'no stack in'} ${result.controls}`).join(' / ') + ' controls';
}

// One line per lane, or per group of methods that ended the same way.
export function outcomes(row) {
  if (!isHistorical(row)) return row.lanes.map((lane, i) => ({ label: `Lane ${'AB'[i]}`, name: laneNames(row)[i], result: laneOutcome(lane) }));
  const lines = [];
  for (const method of Object.keys(strategies)) {
    const result = methodOutcome(row.outcomes.map(surface => surface.methods.find(item => item.method === method)));
    const last = lines.at(-1);
    if (last?.result === result) last.name += `, ${strategies[method].toLowerCase()}`;
    else lines.push({ label: lines.length ? '' : 'Methods', name: strategies[method], result });
  }
  return lines;
}

export const draftOf = row => ({ x: String(row.sources[0][0]), y: String(row.sources[0][1]), setup: setupKey(row), surfaces: row.surfaces ?? [] });
const isNumber = text => /^[-−]?(\d+\.?\d*|\.\d+)$/.test(text.trim());
export const pointOf = draft => [draft.x, draft.y].map(text => isNumber(text) ? Number(text.trim().replace('−', '-')) : NaN);
const at = (row, point) => row.sources.some(source => source.every((value, axis) => value === point[axis]));
const samePoint = (left, right) => left.every((value, axis) => value === right[axis]);

export function checkDraft(draft, setup) {
  const learned = isLearned(draft.setup);
  return placementCheck(learned ? setup.bounds : labBounds, pointOf(draft), setup.target_cm, setup.clearance_cm);
}

// A match needs every submitted value: position, comparison, disturbance and each chosen surface.
export function matchDraft(rows, draft) {
  const point = pointOf(draft);
  const here = rows.filter(row => at(row, point));
  return { here, matches: here.filter(row => setupKey(row) === draft.setup
    && (!isLearned(draft.setup) || (draft.surfaces.length > 0 && draft.surfaces.every(id => row.surfaces.includes(id))))) };
}

export function compareDraft(row, draft) {
  const point = pointOf(draft);
  const from = row.sources.find(source => samePoint(source, point)) ?? row.sources[0];
  const changes = ['X', 'Y'].flatMap((axis, i) => point[i] === from[i] ? [] : `${axis} ${number(from[i])} → ${number(point[i])}`);
  if (setupKey(row) !== draft.setup) changes.push('setup');
  else if (isHistorical(row) && row.surfaces.some(id => !draft.surfaces.includes(id))) changes.push('surfaces');
  else if (isHistorical(row) && draft.surfaces.some(id => !row.surfaces.includes(id))) changes.push('surfaces');
  return changes;
}

// The Lab restores this shape. Only its own comparisons carry over.
export function labDraft(draft) {
  const [comparison, condition] = pair(draft.setup);
  const [x, y] = pointOf(draft);
  return { x: String(x), y: String(y), mode: labModes[comparison] ?? 'methods', experiment: comparison in labModes ? condition : 'jaw_fault' };
}
export const inLab = draft => pair(draft.setup)[0] in labModes;

// Recordings that start at one position share a marker.
export function placements(rows, visible) {
  const found = new Map();
  for (const row of rows) for (const point of row.sources) {
    const key = point.join();
    if (!found.has(key)) found.set(key, { key, point, rows: [], visible: [] });
    found.get(key).rows.push(row);
    if (visible.includes(row)) found.get(key).visible.push(row);
  }
  return [...found.values()];
}
