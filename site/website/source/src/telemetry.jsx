import { useState } from 'react';
import { SIGNALS, causalPath, frameAt, formatTime } from './playback.mjs';
import { asset, methodName, methods } from './session.jsx';
import { Icon, Segmented } from './controls.jsx';

export const eventLabels = {
  disturbance: 'Disturbance', failure: 'Evaluator onset', alert: 'Detector alert',
  recovery: 'Intervention', primitive: 'Physical action', outcome: 'Native task outcome',
};

// Teal means a completed stack, so an outcome gets it only when the task was completed.
export const eventClass = (event, clip) => event.kind === 'outcome' && !clip.outcome.task_success ? 'event-unfinished' : `event-${event.kind}`;

const axis = [0, 2, 4, 6, 8, 10];
const traceLabel = key => key === 'dqn_seed_1' ? 'Frozen DQN' : methodName(key);

export function Inspector({ lab, side, setSide, manifest, scenario }) {
  const clip = lab.clips[side];
  return <aside className="inspector" id="detector-panel" aria-labelledby="detector-title">
    <header className="inspector-heading">
      <h3 id="detector-title"><Icon name="waveform" /> Detector signals</h3>
      <span className="measurement">Before each control</span>
    </header>
    <Segmented label="Detector trace method" className="trace-segment" value={side} onChange={setSide}
      items={lab.pair.map((key, index) => ({ value: index, label: traceLabel(key), mark: index ? 'lane-b' : 'lane-a' }))} />
    <SignalTrace key={lab.pair[side]} clip={clip} time={lab.time} hz={manifest.control_hz} />
    {!scenario.baseline_detection.advance_alert && <p className="onset-note">On the unprotected baseline, the first combined alert follows failure onset. A later alert can still trigger recovery.</p>}
    <details className="trace-notes"><summary>Thresholds and timing <Icon name="chevron" /></summary>
      <p>Each signal is divided by its calibrated threshold. The dashed combined score uses the frozen fusion threshold and drives alerts. Scores express risk rather than probability.</p>
      <p>Scores are available before their control. The video shows the observation after that control. Evaluator onset is retrospective, separate from selector inputs, and aligns to frame <var>f</var> at (<var>f</var>−1)/20 seconds.</p>
      <p>Hover or tap the plot, or focus it and use the arrow keys, to inspect a recorded sample.</p>
      <dl>{SIGNALS.map(signal => <div key={signal.key}>
        <dt>{signal.label}</dt><dd>{manifest.thresholds[signal.key].toPrecision(4)}</dd>
      </div>)}</dl>
    </details>
  </aside>;
}

function SignalTrace({ clip, time, hz }) {
  const [muted, setMuted] = useState([]);
  const [inspected, setInspected] = useState(null);
  const latest = frameAt(time, clip.points.length, hz);
  const index = inspected === null ? latest : Math.min(inspected, latest);
  const point = clip.points[index];
  const position = seconds => seconds * 90;
  const formatRatio = value => value === null ? 'Not ready' : `${value.toFixed(2)}×`;

  function toggleSignal(key) {
    setMuted(previous => previous.includes(key) ? previous.filter(item => item !== key) : [...previous, key]);
  }

  function inspectPointer(event) {
    const rect = event.currentTarget.getBoundingClientRect();
    const seconds = Math.max(0, Math.min(1, (event.clientX - rect.left) / rect.width)) * 10;
    setInspected(Math.min(latest, frameAt(seconds, clip.points.length, hz)));
  }

  return <>
    <p className="sample-caption">{inspected === null ? 'At playback time' : 'Inspecting recorded sample'}
      <time dateTime={`PT${point.video_s}S`}>{formatTime(point.video_s)}</time></p>
    <div className="metrics" aria-label="Show or hide signals">
      {SIGNALS.map((signal, index) => {
        const ratio = point.ratios[signal.key];
        return <button className={`metric signal-${index}`} key={signal.key} type="button"
          aria-label={signal.label} aria-pressed={!muted.includes(signal.key)} onClick={() => toggleSignal(signal.key)}>
          <span><i />{index === 3 ? 'Combined' : signal.label}</span>
          <strong className={ratio === null ? 'not-ready' : undefined}>{formatRatio(ratio)}</strong>
        </button>;
      })}
    </div>
    <figure className="trace-figure">
      <div className="trace-grid">
        <div className="trace-y" aria-hidden="true"><span>≥4×</span><span>1×</span><span>0</span></div>
        <div className="plot-surface"
          onPointerMove={event => { if (event.pointerType !== 'touch') inspectPointer(event); }}
          onPointerDown={inspectPointer}
          onPointerLeave={event => {
            if (event.pointerType !== 'touch' && !event.currentTarget.contains(document.activeElement)) setInspected(null);
          }}>
        <svg className="trace-chart" viewBox="0 0 900 131" preserveAspectRatio="none" role="img"
          aria-label={`Past detector scores relative to calibrated thresholds for ${clip.label} through ${formatTime(time)}`}>
          {[0, 30, 60, 120].map(y => <line className="fine-grid" x1="0" x2="900" y1={y} y2={y} key={y} />)}
          {axis.map(second => <line className="fine-grid" x1={second * 90} x2={second * 90} y1="0" y2="120" key={second} />)}
          <line className="threshold-line" x1="0" x2="900" y1="90" y2="90" />
          {SIGNALS.map((signal, index) => !muted.includes(signal.key) &&
            <path className={`trace-path signal-${index}`} d={causalPath(clip.points, signal.key, time)} key={signal.key} />)}
          {clip.events.map((event, index) => <line className={`trace-marker ${eventClass(event, clip)}`} key={index}
            x1={event.at_s * 90} x2={event.at_s * 90} y1={122 + index % 2 * 4} y2={125 + index % 2 * 4} />)}
          <line className="trace-cursor" x1={position(time)} x2={position(time)} y1="0" y2="129" />
          {inspected !== null && <line className="inspection-cursor" x1={position(point.video_s)}
            x2={position(point.video_s)} y1="0" y2="120" />}
        </svg>
        <label className="sample-slider"><span className="sr-only">Inspect revealed detector samples</span>
          <input type="range" min="0" max={latest} value={index} step="1"
            aria-valuetext={[`Time ${formatTime(point.video_s)}`, ...SIGNALS.map(signal =>
              `${signal.label} ${formatRatio(point.ratios[signal.key])}`)].join(', ')}
            onFocus={() => setInspected(index)} onBlur={() => setInspected(null)}
            onChange={event => setInspected(Number(event.target.value))} />
        </label>
        </div>
        <div className="trace-x" aria-hidden="true">{axis.map(tick => <span key={tick}>{tick}s</span>)}</div>
      </div>
      <figcaption><span><i /> 1× calibrated threshold</span><span>Past scores · Capped at 4×</span></figcaption>
    </figure>
  </>;
}

const resultLabel = key => key === 'dqn_seed_1' ? 'Selected DQN' : methodName(key);
const populations = [
  ['full/core/clean', 'Clean core'], ['full/nominal/clean', 'Nominal clean'], ['full/geometry/clean', 'Geometry clean'],
];
const signedPoints = new Intl.NumberFormat('en', { maximumFractionDigits: 1, signDisplay: 'exceptZero' });
const points = value => signedPoints.format(value * 100).replace('-', '−');

export function StudyResults({ study }) {
  const results = study.groups['full/core/disturbed'];
  const { physical_failure_episodes: episodes, missed_advance_alerts: missed, median_detected_lead_s: lead } = study;
  const warned = episodes - missed;
  return <section className="study wrap" id="results" aria-labelledby="study-title">
    <div className="study-lead">
      <h2 id="study-title">Fixed retry leads.</h2>
      <p className="lineage lineage-research">Held-out study · Frozen M9</p>
      <p>Native task success across 36 disturbed core scenarios. The recordings illustrate individual trials. Learning remains unproven.
        {' '}The calibrated combined detector warned before {warned} of {episodes} eligible core physical-event episodes. The other {missed} had no advance warning.
        {' '}Median predictive lead among the {warned} detected episodes was {Math.round(lead * 1000)} ms.</p>
      <p className="study-links"><a href="/study.html">Read the full study</a><a href={asset('manifest.json')} download>Download evidence</a></p>
    </div>
    <div className="study-data">
      <dl className="study-results" aria-label="Native task success in the disturbed core study">
        {methods.map(key => {
          const { successes, episodes } = results[key];
          return <div className={`study-result ${key}`} key={key}>
            <dt>{resultLabel(key)}</dt>
            <dd><span className="dots" aria-hidden="true">{Array.from({ length: episodes }, (_, index) =>
              <span key={index} className={index < successes ? 'on' : undefined} />)}</span>
              <span className="count">{successes}<span>/{episodes}</span></span>
            </dd>
          </div>;
        })}
      </dl>
      <details className="study-details"><summary>Study scope, intervals, and other populations <Icon name="chevron" /></summary>
        <p>DQN differences in native task success, in percentage points with paired 95% intervals.</p>
        <dl className="paired-results">
          {Object.entries(study.paired_dqn).map(([key, result]) => <div key={key}>
            <dt>Versus {methodName(key).toLowerCase()}</dt><dd>{points(result.difference)} ({result.ci95.map(points).join(' to ')})</dd>
          </div>)}
        </dl>
        <div className="study-table-wrap"><table><thead><tr><th scope="col">Population</th>
          {methods.map(key => <th scope="col" key={key}>{resultLabel(key)}</th>)}</tr></thead>
          <tbody>{populations.map(([path, name]) => <tr key={path}><th scope="row">{name}</th>
            {methods.map(key => {
              const result = study.groups[path][key];
              return <td key={key}>{result.successes}/{result.episodes}</td>;
            })}
          </tr>)}</tbody></table></div>
        <p>Physical action completion is a geometry proxy. The native task outcome uses evaluator feedback.</p>
        <p>The study uses {study.core_seed_groups} environment-seed groups, which produce coarse intervals. The geometry population is distinct. The observed results describe these trials.</p>
      </details>
    </div>
  </section>;
}
