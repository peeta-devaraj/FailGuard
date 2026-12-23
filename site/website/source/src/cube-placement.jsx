import { lazy, Suspense, useEffect, useRef, useState } from 'react';
import { Icon } from './controls.jsx';
import { requestPlacement } from './placement-contract.mjs';
import { placementCheck } from './experiment-geometry.mjs';
import { ScenePlayback, RunResults, replayEvents, replayStatus, useRunPlayback } from './placement-replay.jsx';
import { strategies } from './strategies.mjs';
import './cube-placement.css';

const endpoint = `${import.meta.env.BASE_URL}api/cube-placement/`;
const PandaScene = lazy(() => import('./panda-scene.jsx'));

function downloadRun(result) {
  const blob = new Blob([JSON.stringify(result, null, 2)], { type: 'application/json' });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = `failguard-placement-${result.run_id}.json`;
  anchor.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export default function CubePlacement() {
  const [setup, setSetup] = useState(null);
  const [coordinates, setCoordinates] = useState([]);
  const [surfaceIds, setSurfaceIds] = useState([]);
  const [pushEnabled, setPushEnabled] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [connectionError, setConnectionError] = useState('');
  const [simulationError, setSimulationError] = useState('');
  const [pending, setPending] = useState(false);
  const [result, setResult] = useState(null);
  const [surfaceId, setSurfaceId] = useState('original');
  const [method, setMethod] = useState('no_recovery');
  const [replaying, setReplaying] = useState(false);
  const [sceneRequested, setSceneRequested] = useState(false);
  const stage = useRef(null);
  const active = result?.surfaces.find(item => item.surface.id === surfaceId);
  const lastControl = result ? Math.max(...result.surfaces.flatMap(item => item.runs.map(run => run.controls))) : 0;
  const playback = useRunPlayback(lastControl, result?.control_hz ?? 20);
  const branch = active?.runs.find(run => run.method === method);
  const sample = replaying && branch ? branch.frames[Math.min(playback.control, branch.controls)] : undefined;
  const status = replaying && branch ? replayStatus(branch, playback.control, result.push, result.control_hz) : null;
  const events = replayEvents(result, branch);

  useEffect(() => {
    const request = new AbortController();
    const signal = AbortSignal.any([request.signal, AbortSignal.timeout(8000)]);
    requestPlacement(endpoint, 'setup', { signal }).then(data => {
      if (request.signal.aborted) return;
      setSetup(data);
      setCoordinates(data.default_cm.map(String));
      setSurfaceIds(data.surfaces.map(surface => surface.id));
    }).catch(() => {
      if (!request.signal.aborted) setConnectionError('The local simulator is unavailable. You can still play the recorded comparison.');
    });
    return () => request.abort();
  }, [attempt]);

  useEffect(() => {
    function openFromLink() {
      if (window.location.hash !== '#cube-placement') return;
      setSceneRequested(true);
      document.getElementById('cube-placement')?.scrollIntoView({ block: 'start' });
    }
    openFromLink();
    window.addEventListener('hashchange', openFromLink);
    return () => window.removeEventListener('hashchange', openFromLink);
  }, []);

  useEffect(() => {
    if (!setup || sceneRequested) return;
    const observer = new IntersectionObserver(entries => {
      if (entries.some(entry => entry.isIntersecting)) setSceneRequested(true);
    }, { rootMargin: '240px' });
    observer.observe(stage.current);
    return () => observer.disconnect();
  }, [setup, sceneRequested]);

  const target = setup?.target_cm ?? setup?.initial_frame.target.slice(0, 2).map(value => value * 100);
  const validation = setup ? placementCheck(setup.bounds, coordinates, target, setup.clearance_cm) : {};
  const validationError = validation.message ?? '';
  const point = setup ? coordinates.map((value, index) => value !== '' && Number.isFinite(Number(value))
    ? Number(value) : setup.default_cm[index]) : [];

  function edit() {
    playback.pause();
    setReplaying(false);
  }

  function inspectSurface(id) {
    setSurfaceId(id);
    setReplaying(true);
    stage.current?.scrollIntoView({ block: 'start' });
  }

  function place(point) {
    if (pending) return;
    setCoordinates(point.map(String));
    setSimulationError('');
  }

  async function run(event) {
    event.preventDefault();
    if (pending || validationError || !surfaceIds.length) return;
    setPending(true);
    setSimulationError('');
    try {
      const [x_cm, y_cm] = coordinates.map(Number);
      const request = { x_cm, y_cm, surface_ids: surfaceIds, push_enabled: pushEnabled };
      const next = await requestPlacement(endpoint, 'run', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(request), signal: AbortSignal.timeout(60_000),
      }, { setup, request, expectedImplementation: import.meta.env.VITE_FAILGUARD_DEMO_IMPLEMENTATION_SHA256 });
      setSurfaceId(current => next.surfaces.some(item => item.surface.id === current) ? current : next.surfaces[0].surface.id);
      const runs = next.surfaces[0].runs;
      const defaultMethod = runs.some(run => run.method === 'carry_and_place') ? 'carry_and_place' : 'no_recovery';
      setMethod(current => result && runs.some(run => run.method === current)
        ? current : defaultMethod);
      setResult(next);
      setSceneRequested(true);
      playback.seek(0);
      setReplaying(true);
    } catch (error) {
      setSimulationError(error.name === 'TimeoutError' ? 'This run timed out. Try again.' : error.message);
    } finally {
      setPending(false);
    }
  }

  return <section className="cube-placement" id="cube-placement" aria-labelledby="placement-title" tabIndex="-1">
    <header className="placement-heading">
      <div><p className="kicker"><span /> Local simulation</p><h2 id="placement-title">Place the source cube</h2></div>
      <p>Watch the frozen policy pick and place the red cube. Turn on the test push to try the same setup with a disturbance.</p>
    </header>
    {setup ? <div className="placement-layout">
      <figure className="placement-table" id="placement-stage" ref={stage}>
        {sceneRequested ? <Suspense fallback={<p className="panda-placeholder" role="status">Loading the Panda scene…</p>}>
          <PandaScene setup={setup} point={point} invalid={Boolean(validationError)} sample={sample} replaying={replaying} runStatus={status}
            onPlace={pending || replaying ? undefined : place} />
        </Suspense> : <div className="panda-placeholder" aria-hidden="true" />}
        <figcaption><span><i />Source cube</span><span><i />Target cube</span>
          <span>{replaying && active ? `${strategies[method]} · ${active.surface.label} · ${result.push_enabled ? 'Push on' : 'Push off'}`
            : 'Drag the cube · Drag the background to orbit'}</span>
        </figcaption>
        {replaying && active && <ScenePlayback active={active} surfaces={result.surfaces} method={method} onMethod={setMethod}
          onSurface={setSurfaceId} playback={playback} onEdit={edit} events={events} />}
        {!replaying && result && <div className="panda-playback">
          <button className="btn" type="button" onClick={() => inspectSurface(surfaceId)}>View latest simulation</button>
        </div>}
      </figure>
      <form className="placement-form" onSubmit={run} noValidate>
        <fieldset disabled={pending}>
          <legend>Starting position</legend>
          <p>Drag inside the marked area or enter coordinates.</p>
          <div className="placement-coordinates">
            {['x_cm', 'y_cm'].map((axis, index) => {
              const [low, high] = setup.bounds[axis];
              return <label key={axis} htmlFor={`placement-${axis}`}>
                <span>{axis[0].toUpperCase()} <small>cm</small></span>
                <input id={`placement-${axis}`} name={axis} type="number" inputMode="decimal" step="any" min={low} max={high}
                  value={coordinates[index] ?? ''} aria-describedby="placement-validation"
                  aria-invalid={Boolean(validationError)} onChange={event => {
                    edit();
                    setCoordinates(values => values.map((value, position) => position === index ? event.target.value : value));
                    setSimulationError('');
                  }} />
                <small>{low} to {high} cm</small>
              </label>;
            })}
          </div>
          <fieldset className="surface-options">
            <legend>Table surfaces</legend>
            <p>Surface friction changes at the same point in the approach with the push on or off.</p>
            <div>{setup.surfaces.map(surface => <label key={surface.id}>
              <input type="checkbox" checked={surfaceIds.includes(surface.id)} onChange={event => {
                const checked = event.target.checked;
                setSurfaceIds(selected => checked ? [...selected, surface.id] : selected.filter(key => key !== surface.id));
                setSimulationError('');
              }} />
              <span>{surface.label}<small>{surface.static_friction.toFixed(2)} / {surface.dynamic_friction.toFixed(2)}</small></span>
            </label>)}</div>
            <small>Static / dynamic friction</small>
          </fieldset>
          <label className="placement-push">
            <input type="checkbox" role="switch" aria-label="Push before grasp" checked={pushEnabled} onChange={event => {
              setPushEnabled(event.target.checked);
              setSimulationError('');
            }} />
            <span>Push before grasp<small>{pushEnabled ? 'The test pushes the cube when the gripper gets close.'
              : 'Pick and place without a test push.'}</small></span>
          </label>
          <div className="placement-submit">
            <button className="btn main" type="submit" disabled={Boolean(validationError) || !surfaceIds.length}>
              <Icon name="play" />{pending ? 'Simulating…' : 'Run comparison'}
            </button>
            <button className="btn" type="button" onClick={() => { edit(); place(setup.default_cm); }}>Reset position</button>
          </div>
        </fieldset>
        <p id="placement-validation" className="placement-feedback" data-error={Boolean(validationError)} aria-live="polite">
          {validationError || (!surfaceIds.length ? 'Select at least one surface.' : pending ? 'Running the selected surfaces in ManiSkill…' : result
            ? <a href="#placement-stage" onClick={() => setReplaying(true)}>Watch the latest simulation</a> : '')}
        </p>
        {simulationError && <p className="placement-feedback" data-error="true" role="alert">{simulationError}</p>}
      </form>
    </div> : <div className="placement-connection">
      <p role="status">{connectionError || 'Connecting to the local simulator…'}</p>
      {connectionError && <button className="btn" type="button" onClick={() => {
        setConnectionError('');
        setAttempt(value => value + 1);
      }}>Retry connection</button>}
    </div>}
    {result && <RunResults result={result} active={active} playback={playback} onSurface={inspectSurface}
      onEvent={(strategy, step) => { setMethod(strategy); inspectSurface(surfaceId); playback.seek(step); }} />}
  </section>;
}
