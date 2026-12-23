import { useEffect, useRef, useState } from 'react';
import { Icon } from './controls.jsx';
import { formatTime } from './playback.mjs';
import { strategies } from './strategies.mjs';

const recoveryLabels = { ...strategies, realign_after_push: 'Realign before grasp' };

function outcomeText(run) {
  if (run.success) return 'Stacked';
  if (run.first_lift_frame != null) return 'Lifted, no stack';
  return run.task_states?.some(state => state.grasped) ? 'Grasped, no stack' : 'No grasp';
}

function SurfaceResults({ surfaces, selected, onSelect, pushEnabled }) {
  return <table className="surface-results">
    {pushEnabled && <caption>Cube displacement 0.25 s after the push, with no recovery.</caption>}
    <thead><tr><th scope="col">Table surface</th>
      {surfaces[0].runs.map(({ method }) => <th key={method} scope="col">{strategies[method]}</th>)}
    </tr></thead>
    <tbody>{surfaces.map(({ surface, baseline_motion_after_push: motion, runs }) =>
      <tr key={surface.id} data-selected={selected === surface.id}>
        <th scope="row">
          <button className="surface-replay" type="button" aria-pressed={selected === surface.id}
            aria-label={`${surface.label} replay`} onClick={() => onSelect(surface.id)}>
            <strong>{surface.label}</strong>
            {pushEnabled && <small>{motion ? `${(motion.horizontal_metres * 1000).toFixed(1)} mm` : 'No measurement'}</small>}
          </button>
        </th>
        {runs.map(run => <td key={run.method} data-success={run.success}>{outcomeText(run)}</td>)}
      </tr>)}
    </tbody>
  </table>;
}

export function useRunPlayback(lastControl, hz) {
  const [control, setControl] = useState(0);
  const [playing, setPlaying] = useState(false);
  const cursor = useRef(0);

  function seek(next) {
    setPlaying(false);
    cursor.current = next;
    setControl(next);
  }

  function toggle() {
    if (playing) return setPlaying(false);
    if (cursor.current === lastControl) seek(0);
    setPlaying(true);
  }

  useEffect(() => {
    if (!playing) return;
    const first = cursor.current;
    let startTime;
    let request;
    function tick(now) {
      startTime ??= now;
      const elapsed = Math.max(0, now - startTime);
      const next = Math.min(lastControl, first + Math.floor(elapsed * hz / 1000));
      if (next !== cursor.current) {
        cursor.current = next;
        setControl(next);
      }
      if (next < lastControl) request = requestAnimationFrame(tick);
      else setPlaying(false);
    }
    request = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(request);
  }, [playing, lastControl, hz]);

  return { control, playing, seek, toggle, pause: () => setPlaying(false), lastControl, at: step => formatTime(step / hz) };
}

export function ScenePlayback({ active, surfaces, method, onMethod, onSurface, playback, onEdit, editLabel = 'Edit setup', events, archived }) {
  const { playing, toggle, control, lastControl, seek, at } = playback;
  return <div className="panda-playback">
    <div className="panda-replay-options">
      <label><span>Surface</span><select aria-label="Surface" value={active.surface.id} onChange={event => onSurface(event.target.value)}>
        {surfaces.map(({ surface }) => <option key={surface.id} value={surface.id}>{surface.label}</option>)}
      </select></label>
      <label><span>Recovery</span><select aria-label="Recovery" value={method} onChange={event => onMethod(event.target.value)}>
        {active.runs.map(run => <option key={run.method} value={run.method}>{strategies[run.method]}</option>)}
      </select></label>
      <button className="btn" type="button" onClick={onEdit}>{editLabel}</button>
    </div>
    <div className="placement-transport">
      <button className="btn main" type="button" onClick={toggle}>
        <Icon name={playing ? 'pause' : 'play'} />{archived ? (playing ? 'Pause archive' : 'Play archive') : (playing ? 'Pause simulation' : 'Play simulation')}
      </button>
      <label className="placement-scrub"><span className="sr-only">{archived ? "Archive playback time" : "Simulation playback time"}</span>
        <input type="range" min="0" max={lastControl} value={control} aria-valuetext={at(control)}
          onChange={event => seek(Number(event.target.value))} />
      </label><output>{at(control)} <small>/ {at(lastControl)}</small></output>
    </div>
    <div className="panda-jumps">{events.map(({ label, step }) => <button key={`${label}-${step}`} className="btn" type="button"
      onClick={() => seek(step)}>{label} <span>{at(step)}</span></button>)}</div>
  </div>;
}

export function RunResults({ result, active, playback, onSurface, onEvent }) {
  const { at, control } = playback;
  return <section className="placement-result" id="placement-results" aria-labelledby="placement-result-title">
    <header className="placement-result-head">
      <div><h3 id="placement-result-title">{result.archiveFile ? "Archived comparison" : "Your simulation"}</h3>
        <p>Source at X {result.source_cm[0]} cm, Y {result.source_cm[1]} cm <span>·</span> {result.push_enabled ? 'Push on' : 'Push off'} <span>·</span> Seed {result.seed}</p></div>
      {result.archiveFile
        ? <a className="btn archive-download" href={result.archiveFile} download>Download original archive response</a>
        : <button className="btn" type="button" onClick={() => downloadRun(result)}>Download run data</button>}
    </header>
    {result.archiveFile && <p className="archive-result-source">{result.archiveLabel} · Saved run {result.run_id} · {result.demo_implementation_sha256 ? 'Implementation recorded' : 'No implementation identity was recorded'}</p>}
    <SurfaceResults surfaces={result.surfaces} selected={active.surface.id} onSelect={onSurface} pushEnabled={result.push_enabled} />
    <p className="surface-playing"><strong>{active.surface.label}</strong> <span>·</span>
      {' '}{active.surface.static_friction.toFixed(2)} static / {active.surface.dynamic_friction.toFixed(2)} dynamic</p>
    <div className="placement-pair">
      {active.runs.map(run => {
        const current = Math.min(control, run.controls);
        const alert = run.alerts[0];
        return <article className="placement-run" key={run.method}>
          <header><span>{strategies[run.method]}</span>
            <span>{current} / {run.controls} controls</span></header>
          <div className="placement-run-outcome">
            <strong data-success={run.success}><Icon name={run.success ? 'check' : 'close'} />
              Final outcome · {run.success ? 'Stack completed' : outcomeText(run)}</strong>
            <span>{run.physical_completed}/{run.interventions} physical actions completed</span>
          </div>
          <div className="placement-markers">
            {alert == null ? <span>No detector alert</span> : <button className="btn" type="button"
              onClick={() => onEvent(run.method, alert)}>Alert {at(alert)}</button>}
            {run.recovery.map(({ action, step }) => {
              const tilt = run.tilted_regrasp?.find(attempt => attempt.start_step === step);
              const label = tilt ? `Tilted regrasp (${tilt.tilt_degrees}°)` : recoveryLabels[action] ?? action;
              return <button key={step} className="btn" type="button" onClick={() => onEvent(run.method, step)}>
                <span className="placement-action">{label}</span> {at(step)}
              </button>;
            })}
          </div>
        </article>;
      })}
    </div>
    <div className="placement-run-note">
      <p>Carry and place takes over if the gripper holds the lifted cube but stops making progress toward the stack.</p>
      {result.push_enabled && <p>With the push on, this recovery can also realign the open gripper with the displaced cube before grasping.</p>}
      {result.surface_change_step == null && <p>The robot did not reach the point where the surface presets take effect.</p>}
    </div>
  </section>;
}

export function replayStatus(branch, control, push, hz) {
  const state = branch.task_states?.[Math.min(control, branch.controls)];
  if (state?.success) return { label: 'Stack complete', kind: 'stack' };
  if (control >= branch.controls) return { label: outcomeText(branch), kind: 'failed' };
  if (state?.grasped) return { label: branch.first_lift_frame != null && control >= branch.first_lift_frame
    ? 'Cube lifted' : 'Cube in gripper', kind: 'grasp' };
  if (state?.on_target) return { label: 'Cube on target', kind: 'grasp' };
  const tilt = branch.tilted_regrasp?.find(attempt => control >= attempt.start_step && control < attempt.end_step);
  if (tilt) {
    const closing = tilt.close_step != null && control >= tilt.close_step;
    return { label: closing ? 'Closing after wrist tilt' : `Regrasping with ${tilt.tilt_degrees}° wrist tilt`, kind: 'idle' };
  }
  const alignment = branch.pregrasp_alignment;
  if (alignment && control >= alignment.start_step && control < alignment.end_step) {
    const closing = alignment.close_step != null && control >= alignment.close_step;
    return { label: closing ? 'Closing on aligned cube' : 'Realigning open gripper', kind: 'idle' };
  }
  if (push && control >= push.step_index && control < push.step_index + Math.ceil(hz / 2)) {
    return { label: control === push.step_index ? 'Test push starts' : 'Test push applied', kind: 'push' };
  }
  return { label: 'Cube not grasped', kind: 'idle' };
}

export function replayEvents(result, branch) {
  const tiltEvents = branch?.tilted_regrasp?.flatMap(attempt => [
    { label: `Jump to ${attempt.tilt_degrees}° wrist tilt`, step: attempt.start_step },
    { label: 'Jump to close after wrist tilt', step: attempt.close_step ?? -1 },
  ]) ?? [];
  return [
    { label: 'Jump to simulation push', step: result?.push?.step_index ?? -1 },
    { label: 'Jump to realignment', step: branch?.pregrasp_alignment?.start_step ?? -1 },
    { label: 'Jump to aligned close', step: branch?.pregrasp_alignment?.close_step ?? -1 },
    ...tiltEvents,
    { label: 'Jump to grasp', step: branch?.task_states?.findIndex(state => state.grasped) ?? -1 },
    { label: 'Jump to lift', step: branch?.first_lift_frame ?? -1 },
    { label: 'Jump to carry recovery', step: branch?.carry_attempt?.start_step ?? -1 },
    { label: 'Jump to completed stack', step: branch?.task_states?.findIndex(state => state.success) ?? -1 },
  ].filter(event => event.step >= 0).sort((left, right) => left.step - right.step);
}
