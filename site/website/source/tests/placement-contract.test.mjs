import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import test from 'node:test';
import { requestPlacement, validateRun, validateSetup } from '../src/placement-contract.mjs';

const ID = 'a'.repeat(64);
const policy = '8f4ae4910cb8e5e9fcd35483a58c3fb5777138496c845fb07be840261eb01b99';
const pos = [0, 0, 0.02];
const quat = [1, 0, 0, 0];
const frame = { source: pos, target: [0.09, 0, 0.02], tcp: pos, arm: Array(9).fill(pos),
  fingers: Array(2).fill(pos), orientation_wxyz: {
    source: quat, target: quat, arm: Array(9).fill(quat), fingers: Array(2).fill(quat),
  } };
const visual = [{asset: 'panda-assets/panda.glb', xyz: pos, rpy: [0, 0, 0], scale: [1, 1, 1]}];
const surface = {id: 'original', label: 'Original', static_friction: .3, dynamic_friction: .3};
const task = {grasped: false, on_target: false, success: false};
const setup = {seed: 61023, bounds: {x_cm: [-12, 12], y_cm: [-20, 20]}, default_cm: [0, 0],
  clearance_cm: 6, initial_frame: frame, surfaces: [surface],
  panda_rig: {arm: Array(9).fill(visual), fingers: Array(2).fill(visual),
    table: {asset: 'panda-assets/table.glb', position: pos, yaw: 0, scale: 1}}};
const request = {x_cm: 0, y_cm: 0, surface_ids: ['original'], push_enabled: false};
const contract = {setup, request, expectedImplementation: ID};
const result = {schema_version: 6, run_id: 'a'.repeat(12), seed: 61023, policy_sha256: policy,
  initial_state_sha256: ID, pre_push_state_sha256: ID, detector_identity: ID, recovery_identity: ID,
  demo_implementation_sha256: ID, source_cm: [0, 0], initial_pose_m: frame,
  push_enabled: false, push: null, control_hz: 20, control_limit: 200, disturbance: {seed: 61023},
  environment: {id: ID, task: 'StackCube-v1', controller: 'pd_ee_delta_pos',
    control_frequency_hz: 20, episode_limit: 200},
  pre_push_controls: 0, surface_change_step: 0,
  surfaces: [{surface, shared_prefix_controls: 1, baseline_motion_after_push: null,
    runs: ['no_recovery', 'fixed_retry', 'carry_and_place'].map(method => ({
      method, success: false, controls: 1, interventions: 0, physical_completed: 0,
      first_lift_frame: null, alerts: [], recovery: [], frames: [frame, frame], task_states: [task, task],
    }))}]};

test('setup validates before exposing Panda asset URLs and pose data', () => {
  assert.equal(validateSetup(setup), setup);
  assert.throws(() => validateSetup({...setup, bounds: {x_cm: [1, 0], y_cm: [-20, 20]}}), /setup geometry/);
  const invalid = structuredClone(setup);
  invalid.panda_rig.table.asset = '../unlisted.glb';
  assert.throws(() => validateSetup(invalid), /Panda rig/);
});

test('a complete current schema-6 response preserves the validated replay and download object', () => {
  assert.equal(validateRun(result, contract), result);
});

test('reject missing and conflicting identities and request mismatches', () => {
  assert.throws(() => validateRun({...result, demo_implementation_sha256: undefined}, contract), /identity/);
  assert.throws(() => validateRun({...result, demo_implementation_sha256: 'b'.repeat(64)}, contract), /identity/);
  assert.throws(() => validateRun({...result, policy_sha256: ID}, contract), /identity/);
  assert.throws(() => validateRun({...result, seed: 61025}, contract), /geometry/);
  assert.throws(() => validateRun({...result, control_hz: 2}, contract), /runtime identity/);
});

test('reject frame and task length mismatches, nonfinite poses, invalid limits and event offsets', () => {
  for (const [corrupt, expected] of [
    [run => run.frames.pop(), /frame alignment/],
    [run => run.frames[1].orientation_wxyz.source = [0, 0, 0, 0], /replay poses/],
    [run => run.frames[1].tcp = [Infinity, 0, 0], /replay poses/],
    [run => run.task_states.pop(), /task-state alignment/],
    [run => run.controls = 201, /branch controls/],
    [run => run.alerts = [-1], /replay event alignment/],
  ]) {
    const payload = JSON.parse(JSON.stringify(result));
    corrupt(payload.surfaces[0].runs[0]);
    assert.throws(() => validateRun(payload, contract), expected);
  }
});

test('setup and run use the same validated fetch path and handle 409, errors and timeouts', async () => {
  const mock = (body, status = 200) => async () => Response.json(body, {status});
  assert.deepEqual(await requestPlacement('/api/', 'setup', {}, undefined, mock(setup)), setup);
  await assert.rejects(requestPlacement('/api/', 'setup', {}, undefined, mock({})), /setup identity/);
  assert.deepEqual(await requestPlacement('/api/', 'run', {}, contract, mock(result)), result);
  await assert.rejects(requestPlacement('/api/', 'run', {}, contract, mock({}, 409)), /comparison is running/);
  await assert.rejects(requestPlacement('/api/', 'run', {}, contract, mock({error: 'Worker failed'}, 500)), /Worker failed/);
  const timeout = new DOMException('request timed out', 'TimeoutError');
  await assert.rejects(requestPlacement('/api/', 'run', {}, contract, async () => { throw timeout; }),
    { name: 'TimeoutError' });
  await assert.rejects(requestPlacement('/api/', 'setup', {}, undefined, async () => new Response('not JSON')),
    /simulator is unavailable/);
});

const archive = process.env.FAILGUARD_REPLAY_ARCHIVE;
test('archived native poses and events pass with fixture-only current provenance',
  { skip: !archive }, () => {
  const readMember = [
    'import hashlib,json,sys,zipfile',
    'name="local-runs/tilted-regrasp-j2a_3ktc/level-1x.json"',
    'with zipfile.ZipFile(sys.argv[1]) as archive:',
    '    expected=json.loads(archive.read("manifest.json"))["entries"][name]["sha256"]',
    '    raw=archive.read(name)',
    '    if hashlib.sha256(raw).hexdigest()!=expected: raise ValueError("Replay witness digest changed")',
    '    sys.stdout.buffer.write(raw)',
  ].join('\n');
  const recorded = JSON.parse(execFileSync(process.env.FAILGUARD_PYTHON ?? 'python',
    ['-B', '-c', readMember, archive], { maxBuffer: 4 * 1024 * 1024 }));
  const request = {x_cm: recorded.source_cm[0], y_cm: recorded.source_cm[1],
    surface_ids: recorded.surfaces.map(branch => branch.surface.id), push_enabled: recorded.push_enabled};
  const context = {setup: {seed: recorded.seed, surfaces: recorded.surfaces.map(branch => branch.surface)},
    request, expectedImplementation: ID};
  assert.throws(() => validateRun(recorded, context), /schema-6 identity/);
  // The archive predates the implementation field. Inject the synthetic witness only in memory.
  const compatible = {...recorded, demo_implementation_sha256: ID};
  assert.equal(validateRun(compatible, context), compatible);
  assert.equal(compatible.surfaces[0].runs.find(run => run.method === 'carry_and_place').success, true);
});
