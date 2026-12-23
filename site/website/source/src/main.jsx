import { Component, lazy, Suspense, useEffect, useEffectEvent, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { METHODS, formatTime } from './playback.mjs';
import { asset, Demo, methodName, Recording, useCase, useEvidence, usePlayback } from './session.jsx';
import { Flyout, Icon, Option, Segmented } from './controls.jsx';
import { Inspector, StudyResults, eventClass, eventLabels } from './telemetry.jsx';
import { ProjectHeader } from './ProjectHeader.jsx';
import './style.css';

const source = 'https://github.com/peeta-devaraj/FailGuard';
const placementEnabled = import.meta.env.VITE_CUBE_PLACEMENT === '1';
const CubePlacement = placementEnabled ? lazy(() => import('./cube-placement.jsx')) : null;

class PlacementBoundary extends Component {
  state = { failed: false };

  static getDerivedStateFromError() { return { failed: true }; }

  render() {
    if (!this.state.failed) return this.props.children;
    return <section className="workspace dark placement-unavailable" id="cube-placement" role="alert">
      <p>The interactive scene stopped. The recorded comparison is still available above.</p>
      <button className="btn" type="button" onClick={() => this.setState({ failed: false })}>Reopen scene</button>
    </section>;
  }
}
const families = { source_impulse: 'Source impulse', grasp_disruption: 'Grasp disruption' };
const speeds = [0.5, 1, 2];
const laneNames = ['lane-a', 'lane-b'];
const views = [
  { value: 'comparison', label: 'Comparison', icon: 'video' },
  { value: 'detector', label: 'Detector', icon: 'waveform' },
];

function CasePicker({ data }) {
  return <Flyout kind="case" className="case-button" label="Change recorded case"
    trigger={<><Icon name="layers" /><span>Change case</span><Icon name="chevron" /></>}>
    {close => <>
      <div className="flyout-heading"><strong>Recorded cases</strong><span>StackCube</span></div>
      <div className="case-options">
        {data.matches.map(item => <Option key={item.id} current={item.id === data.selected}
          onClick={() => { close(); data.setSelected(item.id); }}>
          <span><strong>{item.title}</strong><small>Seed {item.seed} · {families[item.family]} · {item.severity}</small></span>
        </Option>)}
        {!data.matches.length && <p className="case-empty">No filmed case matches both filters.</p>}
      </div>
      <div className="case-filters">
        <div className="case-filter"><label htmlFor="case-family">Disturbance</label><span className="styled-select">
          <select id="case-family" value={data.family} onChange={event => data.setFamily(event.target.value)}>
            <option value="all">Both families</option><option value="source_impulse">Source impulse</option>
            <option value="grasp_disruption">Grasp disruption</option>
          </select><Icon name="chevron" />
        </span></div>
        <div className="case-filter"><label htmlFor="case-severity">Severity</label><span className="styled-select">
          <select id="case-severity" value={data.severity} onChange={event => data.setSeverity(event.target.value)}>
            <option value="all">All recorded</option><option value="medium">Medium</option>
            <option value="high">High</option><option value="low" disabled>Low · no recordings</option>
          </select><Icon name="chevron" />
        </span></div>
      </div>
    </>}
  </Flyout>;
}

function Monitor({ lab, side }) {
  const key = lab.pair[side];
  const clip = lab.clips[side];
  const outcome = clip.outcome;
  const position = side === 0 ? 'Left' : 'Right';
  const name = key === 'dqn_seed_1' ? 'Frozen DQN' : methodName(key);

  return <article className={`monitor ${laneNames[side]}`}>
    <header>
      <Flyout className="method-button" align="left" label={`${position} comparison method, ${methodName(key)}`}
        trigger={<><i className="lane-mark" /><span>{name}</span>
          {key === 'dqn_seed_1' && <small>Seed 1</small>}<Icon name="chevron" /></>}>
        {close => <div className="method-options">{METHODS.map(method => <Option
          current={method === key} key={method} onClick={() => { close(); lab.setMethod(side, method); }}>
          <span>{methodName(method)}</span>
        </Option>)}</div>}
      </Flyout>
    </header>
    <Recording lab={lab} side={side} />
    <div className="monitor-outcome">
      <div className={`outcome-primary ${outcome.task_success ? 'completed' : 'incomplete'}`}>
        <span className="verdict-icon"><Icon name={outcome.task_success ? 'check' : 'close'} /></span>
        <div><strong>{outcome.task_success ? 'Task completed' : 'Task not completed'}</strong>
          <small title="Native task outcome">Recorded outcome · {outcome.controls} controls</small></div>
      </div>
      <div className="outcome-actions">
        <strong>{outcome.physical_primitives_completed}/{outcome.physical_primitives_attempted}</strong>
        <small>Physical actions completed</small>
      </div>
    </div>
  </article>;
}

// Both recordings on one clock, drawn like the Experimental Lab. A bar stops where its recording stops.
function LaneClock({ lab }) {
  const at = seconds => `${seconds / lab.duration * 100}%`;
  const ticks = [0, 2, 4, 6, 8, 10].filter(value => value < lab.duration - 0.5);
  ticks.push(lab.duration);
  return <div aria-hidden="true">
    <div className="clock-lanes">
      {lab.clips.map((clip, side) => {
        const end = clip.outcome.duration_s;
        return <div className={`clock-lane ${laneNames[side]}`} data-name={methodName(lab.pair[side])} key={side}>
          <span className="clock-bar" style={{ width: at(end) }}>{methodName(lab.pair[side])}</span>
          {clip.events.map((event, index) => <i key={index} className={eventClass(event, clip)} style={{ left: at(event.at_s) }} />)}
          {end < lab.duration && <span className="clock-end" style={{ left: at(end) }}>Ends {formatTime(end)}</span>}
        </div>;
      })}
      <span className="playhead" style={{ left: at(lab.time), '--at': lab.time / lab.duration * 100 }} />
    </div>
    <div className="clock-ticks">{ticks.map((value, index) => <span key={value}
      className={index > 0 && index < ticks.length - 1 ? 'intermediate-tick' : undefined}
      style={{ left: at(value) }}>{Number.isInteger(value) ? `${value}s` : formatTime(value)}</span>)}</div>
  </div>;
}

function Transport({ lab, events, showComparison }) {
  const disturbance = events.find(event => event.kind === 'disturbance');
  return <section className="transport" aria-label="Synchronized playback">
      <div className="transport-actions">
        <button className="btn main play-button" type="button" onClick={() => { showComparison(); lab.toggle(); }} disabled={!lab.ready}
          aria-label={lab.playing ? 'Pause paired recordings' : 'Play comparison'}>
          <Icon name={lab.playing ? 'pause' : 'play'} /><span>{lab.playing ? 'Pause' : lab.ready ? 'Play comparison' : 'Loading…'}</span>
        </button>
        <button className="btn icon-button" type="button" title="Restart paired recordings" aria-label="Restart paired recordings"
          onClick={() => lab.seek(0)}><Icon name="restart" /></button>
        {disturbance && <button className="btn jump-button" type="button"
          onClick={() => { showComparison(); lab.seek(disturbance.at_s); }}>Jump to disturbance</button>}
      </div>
      <div className="transport-meta">
        <output aria-live="off">{lab.time.toFixed(2)} <span>/ {formatTime(lab.duration)}</span></output>
        <Flyout kind="speed" className="speed-button" label={`Playback speed, ${lab.speed} times`}
          trigger={<>{lab.speed}× <Icon name="chevron" /></>}>
          {close => <>{speeds.map(speed => <Option key={speed} current={speed === lab.speed}
            onClick={() => { close(); lab.setSpeed(speed); }}>{speed}×</Option>)}</>}
        </Flyout>
      </div>
    </section>;
}

function Timeline({ lab }) {
  return <div className="timeline">
    <label><span className="sr-only">Shared playback time</span>
      <input type="range" min="0" max={lab.duration} step="0.05" value={lab.time}
        aria-valuetext={formatTime(lab.time)} onChange={event => lab.seek(Number(event.target.value))} />
    </label>
    <LaneClock lab={lab} />
  </div>;
}

function RecordedEvents({ lab, clip }) {
  const { events } = clip;
  const [expanded, setExpanded] = useState(false);
  return <section className="playback" aria-label="Recorded event controls">
    <div className="events" data-expanded={expanded}>
      <div className="events-title"><Icon name="timeline" /><strong>Recorded events</strong>
        <button className="btn all-events" type="button" aria-expanded={expanded} aria-controls="recorded-events"
          onClick={() => setExpanded(!expanded)}>{expanded ? 'Collapse events' : 'All events'}<Icon name="chevron" /></button>
      </div>
      <ol id="recorded-events" aria-label="Recorded events">
        {events.map((event, index) => <li key={index}>
          <button type="button" className={`event-button ${eventClass(event, clip)}`}
            aria-label={`${formatTime(event.at_s)} ${event.label} · ${eventLabels[event.kind]}`}
            aria-current={Math.abs(lab.time - event.at_s) < 0.025 ? 'time' : undefined}
            title={[eventLabels[event.kind], event.timing].join(' · ')} onClick={() => lab.seek(event.at_s)}>
            <span><i />{formatTime(event.at_s)}</span><strong>{event.label}</strong>
            <small>{eventLabels[event.kind]}</small>
          </button>
        </li>)}
      </ol>
    </div>
    {lab.error && <p role="alert" className="playback-error">{lab.error}</p>}
  </section>;
}

function Experiment({ scenario, manifest, demoOpen, entryEvent }) {
  const [view, setView] = useState('comparison');
  const [traceSide, setTraceSide] = useState(entryEvent ? 1 : 0);
  const lab = usePlayback(scenario, manifest.control_hz, entryEvent?.at_s);
  const events = lab.clips[traceSide].events;
  const pauseForDemo = useEffectEvent(() => lab.pause());
  useEffect(() => { if (demoOpen) pauseForDemo(); }, [demoOpen]);
  const interceptSpace = useEffectEvent(event => {
    if (event.code !== 'Space' || event.repeat || !lab.ready || demoOpen ||
      document.querySelector(':popover-open') ||
      event.target.closest?.('input, select, button, textarea, summary, a, [contenteditable]')) return;
    event.preventDefault();
    lab.toggle();
  });
  useEffect(() => {
    function onKey(event) { interceptSpace(event); }
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  return <>
    <Segmented label="Workspace view" className="mobile-view" items={views} value={view} onChange={setView}
      controls={{ comparison: 'comparison-panel', detector: 'detector-panel' }} />
    <div className="bench" data-view={view}>
      <section className="comparison" id="comparison-panel" aria-label="Paired robot recordings" tabIndex="-1">
        <div className="monitor-pair"><Monitor lab={lab} side={0} /><Monitor lab={lab} side={1} /></div>
        <div className="comparison-note">
        <p className="comparison-caption" data-playing={lab.playing}>
          <Icon name="link" /> {lab.playing ? 'Playing on a shared clock' : lab.ready ? 'Matched start · Shared clock' : 'Loading paired recordings'}
          <b>·</b> {manifest.control_hz} Hz
        </p>
        <p className="drawn-from">Drawn from the saved poses in the Experimental Lab’s scene. Not the original benchmark video.</p>
        </div>
      </section>
      <Transport lab={lab} events={events} showComparison={() => setView('comparison')} />
      <Inspector lab={lab} side={traceSide} setSide={setTraceSide} manifest={manifest} scenario={scenario} />
    </div>
    <Timeline lab={lab} />
    <RecordedEvents lab={lab} clip={lab.clips[traceSide]} />
    {view === 'detector' && <button className="btn comparison-return" type="button" onClick={() => {
      setView('comparison');
      requestAnimationFrame(() => document.getElementById('comparison-panel')?.focus());
    }}>Show the matched clips</button>}
  </>;
}

function Studio({ record }) {
  const data = useCase(record);
  const { scenario, manifest } = data;
  const [demoOpen, setDemoOpen] = useState(false);
  const dialog = useRef(null);
  const available = !data.pending && data.matches.length > 0;
  const entryEvent = scenario.id === record.scenario.id ? record.entryEvent : undefined;
  const workspace = useRef(null);

  useEffect(() => {
    if (record.entryEvent && location.hash === '#recordings') workspace.current?.focus();
  }, [record]);

  function watchDemo() {
    setDemoOpen(true);
    dialog.current.showModal();
  }

  return <>
    <a className="skip-link" href="#recordings">Skip to the experiment</a>
    <div className="dark"><ProjectHeader /></div>
    <main>
      <section className="intro dark" aria-labelledby="studio-title">
        <div>
          <h1 id="studio-title">Rescue Lab</h1>
          <p className="lineage lineage-research">Lineage I · Frozen M9 recordings</p>
          <p className="intro-copy">Compare matched trials from the frozen study. Both recordings follow the same clock.</p>
        </div>
        <div className="intro-actions">
          <a className="btn" href="/film.html">Watch the recovery film</a>
          {placementEnabled && <a className="btn placement-link" href="#cube-placement">Try cube placement</a>}
          <button className="btn demo-button" type="button" onClick={watchDemo}><Icon name="play" /> Original lab film</button>
        </div>
      </section>
      <section className="workspace dark" id="recordings" aria-labelledby="workspace-title" tabIndex="-1" ref={workspace}>
        <header className="workspace-heading">
          <div className="case-summary">
            <p className="case-context">StackCube <span /> Trial {scenario.seed}</p>
            <h2 id="workspace-title">{scenario.title}</h2>
          </div>
          <div className="workspace-actions">
            <p className="case-condition">{families[scenario.family]} <span>·</span> <strong>{scenario.severity}</strong></p>
            <CasePicker data={data} />
          </div>
        </header>
        {record.unknownCase && scenario.id === record.scenario.id && <p className="entry-event" role="status">
          No recorded case is named “{record.unknownCase.slice(0, 60)}”. This is trial {scenario.id.slice(5, 10)} instead.</p>}
        {entryEvent && available && <p className="entry-event">Opened at {formatTime(entryEvent.at_s)} · {entryEvent.label} · Fixed retry
          {' '}<a href="/study.html#case">Back to this case in the study</a></p>}
        {available ? <Experiment key={scenario.id} scenario={scenario} manifest={manifest} demoOpen={demoOpen} entryEvent={entryEvent} />
          : <div className="empty-state" role="status">
          {data.loadError ? <p>This recorded case could not load. Reload the page to retry.</p> :
            data.pending ? <p>Loading recorded case…</p> : <>
              <p>No filmed case matches both filters.</p>
              <button className="btn" type="button" onClick={() => { data.setFamily('all'); data.setSeverity('all'); }}>Reset filters</button>
            </>}
        </div>}
      </section>
      <div className="run-note dark"><p>{scenario.description}</p><span>Shorter recordings hold their last frame.</span></div>
      {placementEnabled && <PlacementBoundary><Suspense fallback={<p id="cube-placement" role="status">Loading cube placement…</p>}>
        <CubePlacement />
      </Suspense></PlacementBoundary>}
      <p className="run-note dark"><a href="/research.html#method">Compare M9 detector alerts with the Experimental Lab hold-geometry guard</a></p>
      <StudyResults study={manifest.study} />
    </main>
    <footer className="site-footer">
        <p>StackCube recordings and frozen M9 evidence</p>
        <nav aria-label="Project links">
          <a href="/study.html">Study</a>
          <a href="/research.html">Methods</a>
          <a href={asset('manifest.json')} download="failguard-m10-evidence.json">Evidence manifest</a>
          <a href={source}>Source</a>
        </nav>
    </footer>
    <Demo dialog={dialog} onClose={() => setDemoOpen(false)} />
  </>;
}

function App() {
  const { record, error } = useEvidence();
  if (record) return <Studio record={record} />;
  if (error) return <div role="alert" className="loading"><p>The recorded experiment could not load.</p>
    <button type="button" className="btn" onClick={() => location.reload()}>Reload evidence</button></div>;
  return <p role="status" className="loading">Loading the recorded experiment…</p>;
}

createRoot(document.getElementById('root')).render(<App />);
