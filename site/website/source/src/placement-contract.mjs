const METHODS = ['no_recovery', 'fixed_retry', 'carry_and_place'];
const SURFACES = ['low', 'original', 'high'];
const POLICY_SHA256 = '8f4ae4910cb8e5e9fcd35483a58c3fb5777138496c845fb07be840261eb01b99';
const HASH = /^[0-9a-f]{64}$/;
const ASSET = /^panda-assets\/[\w.-]+\.glb$/;
const isObject = value => value !== null && typeof value === 'object' && !Array.isArray(value);
const finite = Number.isFinite;
const integer = (value, min, max) => Number.isInteger(value) && value >= min && value <= max;
const vector = (value, length, valid = finite) =>
  Array.isArray(value) && value.length === length && value.every(valid);
const position = value => vector(value, 3);
const quaternion = value => vector(value, 4) && Math.abs(Math.hypot(...value) - 1) < .002;
const bool = value => typeof value === 'boolean';
const hash = value => typeof value === 'string' && HASH.test(value);
const nullable = (value, valid) => value === null || valid(value);

function requireShape(condition, detail) {
  if (!condition) throw new Error(`The local simulator returned invalid ${detail}.`);
}

function validFrame(frame) {
  const q = frame?.orientation_wxyz;
  return isObject(frame) && position(frame.source) && position(frame.target) && position(frame.tcp)
    && vector(frame.arm, 9, position) && vector(frame.fingers, 2, position)
    && isObject(q) && quaternion(q.source) && quaternion(q.target)
    && vector(q.arm, 9, quaternion) && vector(q.fingers, 2, quaternion);
}

function validSurface(surface) {
  return isObject(surface) && SURFACES.includes(surface.id)
    && typeof surface.label === 'string' && surface.label.trim().length > 0
    && finite(surface.static_friction) && surface.static_friction >= 0
    && finite(surface.dynamic_friction) && surface.dynamic_friction >= 0;
}

function validVisualGroups(groups, length) {
  return vector(groups, length, group => Array.isArray(group) && group.length > 0
    && group.every(visual => isObject(visual) && typeof visual.asset === 'string'
      && ASSET.test(visual.asset) && position(visual.xyz) && position(visual.rpy) && position(visual.scale)));
}

export function validateSetup(data) {
  requireShape(isObject(data) && integer(data.seed, 0, 0xffffffff), 'setup identity');
  const {bounds, default_cm: point, clearance_cm: clearance, panda_rig: rig, surfaces} = data;
  const validBounds = range => vector(range, 2) && range[0] < range[1];
  requireShape(isObject(bounds) && validBounds(bounds.x_cm) && validBounds(bounds.y_cm)
    && vector(point, 2) && finite(clearance) && clearance > 0 && validFrame(data.initial_frame), 'setup geometry');
  requireShape(Array.isArray(surfaces) && surfaces.length > 0 && surfaces.every(validSurface)
    && new Set(surfaces.map(surface => surface.id)).size === surfaces.length, 'setup surfaces');
  const table = rig?.table;
  requireShape(isObject(rig) && validVisualGroups(rig.arm, 9) && validVisualGroups(rig.fingers, 2)
    && isObject(table) && typeof table.asset === 'string' && ASSET.test(table.asset)
    && position(table.position) && finite(table.yaw) && finite(table.scale) && table.scale > 0, 'Panda rig');
  return data;
}

function validAttempt(attempt, controls) {
  return isObject(attempt) && integer(attempt.start_step, 0, controls - 1)
    && integer(attempt.end_step, attempt.start_step + 1, controls)
    && (attempt.close_step === undefined || nullable(attempt.close_step,
      step => integer(step, attempt.start_step, attempt.end_step - 1)));
}

function validateBranch(run, limit, prefix) {
  requireShape(isObject(run) && METHODS.includes(run.method) && bool(run.success)
    && integer(run.controls, 1, limit) && run.controls >= prefix
    && integer(run.interventions, 0, 2) && integer(run.physical_completed, 0, run.interventions), 'branch controls');
  const {controls} = run;
  const validControl = step => integer(step, 0, controls - 1);
  requireShape(vector(run.frames, controls + 1, validFrame), 'replay poses or frame alignment');
  requireShape(vector(run.task_states, controls + 1, state => isObject(state)
    && bool(state.grasped) && bool(state.on_target) && bool(state.success))
    && run.task_states[controls].success === run.success
    && nullable(run.first_lift_frame,
      step => integer(step, 1, controls) && run.task_states[step].grasped), 'task-state alignment');
  requireShape(Array.isArray(run.alerts) && run.alerts.every(validControl)
    && Array.isArray(run.recovery) && run.recovery.every(event => isObject(event) && validControl(event.step)
      && ['realign', 'regrasp', 'abort', 'carry_and_place', 'realign_after_push'].includes(event.action))
    && (run.carry_attempt == null || validAttempt(run.carry_attempt, controls))
    && (run.pregrasp_alignment === undefined || validAttempt(run.pregrasp_alignment, controls))
    && (run.tilted_regrasp === undefined || (Array.isArray(run.tilted_regrasp)
      && run.tilted_regrasp.every(attempt => validAttempt(attempt, controls)
        && finite(attempt.tilt_degrees)))), 'replay event alignment');
}

function validateResponse(data, {setup, request, expectedImplementation}, archived) {
  requireShape(isObject(data) && data.schema_version === 6
    && typeof data.run_id === 'string' && /^[0-9a-f]{12}$/.test(data.run_id)
    && data.policy_sha256 === POLICY_SHA256
    && [data.initial_state_sha256, data.pre_push_state_sha256, data.detector_identity,
      data.recovery_identity, data.environment?.id].every(hash)
    && (hash(data.demo_implementation_sha256) || (archived && data.demo_implementation_sha256 === undefined))
    && (!expectedImplementation || data.demo_implementation_sha256 === expectedImplementation),
  'schema-6 identity');
  const {control_limit: limit, control_hz: hz, pre_push_controls: pre, push} = data;
  requireShape(data.seed === setup.seed && vector(data.source_cm, 2)
    && data.source_cm.every((coordinate, axis) => coordinate === [request.x_cm, request.y_cm][axis])
    && data.push_enabled === request.push_enabled && data.disturbance?.seed === data.seed
    && validFrame(data.initial_pose_m)
    && data.initial_pose_m.source.slice(0, 2).every((metres, axis) =>
      Math.abs(metres * 100 - data.source_cm[axis]) <= .001), 'request or start geometry');
  requireShape(limit === 200 && hz === 20 && data.environment.task === 'StackCube-v1'
    && data.environment.controller === 'pd_ee_delta_pos'
    && data.environment.episode_limit === limit && data.environment.control_frequency_hz === hz
    && integer(pre, 0, limit) && (data.surface_change_step === null
      || (pre < limit && data.surface_change_step === pre))
    && (push === null || (data.push_enabled && isObject(push) && integer(push.step_index, 0, limit - 1)
      && push.step_index === data.surface_change_step)), 'control or runtime identity');

  const expectedIds = new Set(request.surface_ids);
  requireShape(Array.isArray(data.surfaces) && data.surfaces.length === expectedIds.size
    && data.surfaces.length > 0, 'requested surface comparisons');
  const prefix = pre + Number(data.surface_change_step !== null);
  for (const branch of data.surfaces) {
    const surface = branch?.surface;
    const spec = setup.surfaces.find(item => item.id === surface?.id);
    requireShape(validSurface(surface) && spec && expectedIds.delete(surface.id)
      && surface.static_friction === spec.static_friction && surface.dynamic_friction === spec.dynamic_friction
      && branch.shared_prefix_controls === prefix
      && (branch.baseline_motion_after_push === null
        || (isObject(branch.baseline_motion_after_push) && finite(branch.baseline_motion_after_push.horizontal_metres))),
    'surface identity or shared prefix');
    requireShape(Array.isArray(branch.runs) && branch.runs.length === METHODS.length
      && new Set(branch.runs.map(run => run?.method)).size === METHODS.length, 'comparison methods');
    for (const run of branch.runs) {
      validateBranch(run, limit, prefix);
      requireShape(run.frames[0].source.every((coordinate, axis) => coordinate === data.initial_pose_m.source[axis])
        && run.frames[0].target.every((coordinate, axis) => coordinate === data.initial_pose_m.target[axis]),
      'shared starting pose');
    }
  }
  return data;
}

export function validateRun(data, context = {}) {
  return validateResponse(data, context, false);
}

// Historical files are integrity-pinned before this separate parser is called.
export function validateArchivedRun(data, context) {
  return validateResponse(data, context, true);
}

export async function requestPlacement(base, route, options, context, fetcher = fetch) {
  const response = await fetcher(base + route, options);
  if (response.status === 409) throw new Error('A comparison is running. Wait for it to finish and retry.');
  let data;
  try {
    data = await response.json();
  } catch (error) {
    if (error.name === 'TimeoutError' || error.name === 'AbortError') throw error;
    throw new Error('The local simulator is unavailable. Start the worker and retry.');
  }
  if (!response.ok) {
    throw new Error(typeof data?.error === 'string' && data.error || 'The simulator could not complete the request.');
  }
  return route === 'setup' ? validateSetup(data) : validateRun(data, context);
}
