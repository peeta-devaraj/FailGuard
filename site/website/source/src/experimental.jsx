import { useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import catalog from './experiment-catalog.json';
import recordings from './recording-index.json';
import { validateArchivedRun } from './placement-contract.mjs';
import { planningPoint } from './experiment-geometry.mjs';
import { checkDraft, compareDraft, draftOf, inLab, isHistorical, isLearned, kinds, labDraft, matchDraft, outcomes,
  place, placements, placeText, pointOf, setupGroups, setupKey, setupName } from './archive-index.mjs';
import ArchiveMap, { offMap, viewText } from './archive-map.jsx';
import ArchiveReplay from './archive-replay.jsx';
import './experimental.css';

const { setup } = catalog;
const base = import.meta.env.BASE_URL;
const groups = [['all', 'All recordings'], ['comparison', 'State-feedback comparisons'], ['demonstration', 'Historical learned-policy demos']];
const count = (field, value) => recordings.filter(row => row[field] === value).length;
const surfaceName = id => setup.surfaces.find(item => item.id === id).label.toLowerCase();
const surfacesText = row => row.surfaces.length === setup.surfaces.length ? 'all three surfaces' : `${row.surfaces.map(surfaceName).join(', ')} surface`;

async function readArchive(row, surfaces) {
  const url = base + row.file;
  const response = await fetch(url);
  if (!response.ok) throw new Error('This recording could not load. Try again.');
  const content = await response.arrayBuffer();
  const hash = await crypto.subtle.digest('SHA-256', content);
  const actual = [...new Uint8Array(hash)].map(value => value.toString(16).padStart(2, '0')).join('');
  if (actual !== row.sha256 || content.byteLength !== row.bytes) throw new Error('Archived comparison integrity check failed.');
  const raw = JSON.parse(new TextDecoder().decode(content));
  if (raw.run_id !== row.id || raw.scope !== 'interactive demonstration') throw new Error('Wrong archive member.');
  validateArchivedRun(raw, { setup, request: {
    x_cm: row.sources[0][0], y_cm: row.sources[0][1], surface_ids: row.surfaces, push_enabled: row.mode !== 'off',
  } });
  return { ...raw, archiveFile: url, archiveLabel: row.label,
    surfaces: raw.surfaces.filter(item => surfaces.includes(item.surface.id)) };
}

function Lineage({ row, short }) {
  return <span className={`lineage ${isHistorical(row) ? 'lineage-research' : 'lineage-controller'}`}>
    {isHistorical(row) ? (short ? 'Historical' : 'Historical learned-policy demonstration') : (short ? 'State feedback' : 'State-feedback comparison')}
  </span>;
}

function Checks({ row }) {
  if (isHistorical(row)) return 'file hash checked when opened';
  if (row.valid) return 'technical check passed';
  return <span className="check-failed">technical check failed{row.delivered ? '' : ' · fault not delivered'}</span>;
}

function SelectedCard({ row, replay, pending, error, onOpen }) {
  const impulse = row.impulse && Math.hypot(...row.impulse);
  return <article className="card card-selected" id="selected" tabIndex="-1" aria-labelledby="selected-id">
    <header><h2 id="selected-id">{row.id}</h2><Lineage row={row} /></header>
    <p className="note">Selected recording · read-only</p>
    <dl>
      <dt>Source</dt><dd className="mono">{placeText(row)} cm</dd>
      <dt>Setup</dt><dd>{setupName(setupKey(row))}
        {isHistorical(row) && ` · ${surfacesText(row)}`}
        {impulse ? ` · impulse ${impulse.toFixed(4)} N·s` : ''}</dd>
      {outcomes(row).map(({ label, name, result }) => <div className="pair" key={name + label}>
        <dt>{label}</dt><dd>{name}: {result}</dd>
      </div>)}
      <dt>Stored in</dt><dd className="mono small">{row.stored} · seed {row.seed} · <Checks row={row} /></dd>
      {row.repeat && <><dt>Repeat</dt><dd>Frame-for-frame repeat of <span className="mono">{row.repeat}</span>. It is not a new result.</dd></>}
    </dl>
    <div className="actions">
      {isHistorical(row)
        ? <button className="btn main" type="button" disabled={pending} onClick={() => onOpen(row, row.surfaces)}>
          {pending ? 'Checking the file…' : replay ? 'View selected recording' : 'Open recording'}</button>
        : <a className="btn main" href={`/live?run=${row.id}`}>Open recording in the Lab</a>}
      {row.stored === 'recordings/legacy' && <a className="btn" href="/legacy/">Open the original bench</a>}
    </div>
    <p className="note">{isHistorical(row) ? 'Replays below, exactly as recorded.' : 'Opens exactly as recorded.'} Your draft is never applied to it.</p>
    {error && <p className="note problem" role="alert">{error}</p>}
  </article>;
}

function DraftCard({ open, onOpen, row, draft, onDraft, onReset, onLoad, showPlanning, onPlanning }) {
  const asked = useRef(false);
  const learned = isLearned(draft.setup);
  const point = pointOf(draft);
  const check = checkDraft(draft, setup);
  const { here, matches } = matchDraft(recordings, draft);
  const changes = compareDraft(row, draft);
  const unchanged = check.code !== 'missing' && !changes.length;
  const covered = matches.includes(row);
  const missing = check.code === 'missing';
  const others = here.length - matches.length;
  const update = change => onDraft({ ...draft, ...change });
  let head;
  let body;
  if (missing) [head, body] = ['Not a valid position.', 'Enter X and Y in decimal centimetres.'];
  else if (check.code !== 'valid') {
    head = check.code === 'bounds' && learned && planningPoint(...point, setup.target_cm)
      ? 'Outside the approved workspace. This point passes the planning screen only.' : check.message;
    body = 'The selected recording is unchanged.';
  } else if (learned && !draft.surfaces.length) [head, body] = ['Select at least one surface.', ''];
  else if (unchanged) [head, body] = ['This is the selected recording’s own setup.', 'Change a value or drag on the map to explore a different start.'];
  else if (matches.length) {
    head = `${matches.length} archived recording${matches.length > 1 ? 's have' : ' has'} exactly this setup.`;
    body = covered ? 'It is the selected recording, limited to the surfaces you chose.' : 'Loading it replaces your selection.';
  } else {
    head = 'No archived comparison exists for this exact setup.';
    body = others ? `${others} recording${others > 1 ? 's start' : ' starts'} at this position with a different setup.`
      : 'The selected recording is unchanged.';
  }
  const canLoad = check.code === 'valid' && matches.length > 0 && !unchanged;

  return <details className="card card-draft" open={open} onToggle={event => {
    const card = event.currentTarget;
    onOpen(card.open);
    // Show the fields when someone opens the draft. A drag on the map also opens it, and must not scroll.
    if (card.open && asked.current) card.scrollIntoView({ block: 'nearest' });
    asked.current = false;
  }}>
    <summary onClick={() => { asked.current = true; }}><h2 id="draft-title">Edited draft · not a recording</h2>
      <span className="badge">{missing ? 'Enter numbers' : unchanged ? 'Same as selection' : 'Edited · not run'}</span></summary>
    <div className="draft-fields">
      {['x', 'y'].map(axis => <label key={axis}>Source {axis.toUpperCase()} (cm)
        <input inputMode="text" autoComplete="off" spellCheck="false" value={draft[axis]} aria-describedby="draft-match"
          aria-invalid={check.code !== 'valid'} onChange={event => update({ [axis]: event.target.value })} />
      </label>)}
      <label className="draft-setup">Setup
        <select value={draft.setup} onChange={event => {
          const next = event.target.value;
          update({ setup: next, surfaces: !isLearned(next) ? [] : draft.surfaces.length ? draft.surfaces
            : recordings.find(item => setupKey(item) === next).surfaces });
        }}>
          {setupGroups(recordings).map(([label, keys]) => <optgroup key={label} label={label}>
            {keys.map(key => <option key={key} value={key}>{setupName(key)}</option>)}
          </optgroup>)}
        </select>
      </label>
    </div>
    {learned && <fieldset className="draft-surfaces">
      <legend>Table surfaces <small>static / dynamic friction</small></legend>
      {setup.surfaces.map(surface => <label key={surface.id}>
        <input type="checkbox" checked={draft.surfaces.includes(surface.id)} onChange={event => update({ surfaces: event.target.checked
          ? [...draft.surfaces, surface.id] : draft.surfaces.filter(id => id !== surface.id) })} />
        <span>{surface.label} <small>{surface.static_friction.toFixed(2)} / {surface.dynamic_friction.toFixed(2)}</small></span>
      </label>)}
      <label><input type="checkbox" checked={showPlanning} onChange={event => onPlanning(event.target.checked)} />
        <span>Show planning region <small>geometry screen only</small></span></label>
    </fieldset>}
    {!missing && changes.length > 0 && <p className="mono small">Changed from {row.id}: {changes.join(', ')}</p>}
    <p id="draft-match" aria-live="polite"><strong>{head}</strong> {body}
      {!missing && offMap(point) && ` The map shows ${viewText}, so the draft ring is not drawn.`}</p>
    <div className="actions">
      <button className="btn" type="button" disabled={!canLoad} onClick={() => onLoad(covered ? row : matches[0], draft.surfaces)}>Load archived comparison</button>
      <button className="btn" type="button" disabled={missing} onClick={() => {
        sessionStorage.setItem('failguard-lab-draft', JSON.stringify(labDraft(draft)));
        location.href = '/live?setup=1';
      }}>Check this draft in the Lab</button>
      <button className="btn" type="button" disabled={unchanged} onClick={onReset}>Reset draft</button>
    </div>
    {!inLab(draft) && <p className="note">The Lab cannot run this setup. It receives the position with its own recovery comparison.</p>}
  </details>;
}

function App() {
  const [asked] = useState(() => new URLSearchParams(location.search).get('run'));
  const [selectedId, setSelectedId] = useState(() => (recordings.find(row => row.id === asked) ?? recordings.find(isHistorical)).id);
  const row = recordings.find(item => item.id === selectedId);
  const [draft, setDraft] = useState(() => draftOf(row));
  const [group, setGroup] = useState('all');
  const [kind, setKind] = useState('all');
  const [showPlanning, setShowPlanning] = useState(false);
  const [draftOpen, setDraftOpen] = useState(false);
  const [replay, setReplay] = useState(null);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState(() => asked && asked !== selectedId
    ? `No recording has the ID ${asked.slice(0, 40)}. This is ${selectedId} instead.` : '');
  const request = useRef(0);
  const replaySection = useRef(null);
  const visible = recordings.filter(item => (group === 'all' || item.group === group) && (kind === 'all' || item.comparison === kind));
  const places = placements(recordings, visible);
  const point = pointOf(draft);
  const edited = point.every(Number.isFinite) && !row.sources.some(source => source.every((value, axis) => value === point[axis]));

  function select(next, keepDraft) {
    if (next.id !== selectedId) {
      request.current += 1;
      setReplay(null);
      setPending(false);
      setSelectedId(next.id);
      history.replaceState(null, '', `?run=${next.id}`);
    }
    setError('');
    if (!keepDraft) setDraft(draftOf(next));
  }

  async function open(target, surfaces) {
    if (replay?.id === target.id && replay.surfaces === surfaces.join()) return replaySection.current?.focus();
    const turn = request.current += 1;
    setError('');
    setPending(true);
    try {
      const result = await readArchive(target, surfaces);
      if (turn === request.current) setReplay({ id: target.id, surfaces: surfaces.join(), result });
    } catch (problem) {
      if (turn === request.current) setError(problem.message);
    } finally {
      if (turn === request.current) setPending(false);
    }
  }

  useEffect(() => { if (replay) replaySection.current?.focus(); }, [replay]);

  // Repeated clicks step through the recordings that share one marker.
  function pick(key) {
    const here = places.find(item => item.key === key).visible;
    select(here[(here.indexOf(row) + 1) % here.length]);
  }

  return <>
    <section className="wrap archive-intro">
      <h1 className="title">Every retained recording, by where the red cube started.</h1>
      <ul aria-label="Kinds of recording">
        <li className="lineage lineage-controller"><b>{count('group', 'comparison')}</b> state-feedback comparisons</li>
        <li className="lineage lineage-research"><b>{count('group', 'demonstration')}</b> historical learned-policy demonstrations</li>
      </ul>
    </section>
    <div className="wrap archive-grid">
      <div className="archive-place">
      <figure>
        <ArchiveMap setup={setup} places={places} selected={row} draft={point} edited={edited} learned={isLearned(draft.setup)}
          showPlanning={showPlanning} onPick={pick} onPlace={([x, y]) => {
            setDraft(current => ({ ...current, x, y }));
            setDraftOpen(true);
          }} />
        <figcaption>Blue ring: state-feedback comparison. Brown square: historical demonstration. A number counts the recordings at one start.
          Black ring: your selection. Dashed ring: your draft. Select a marker to choose its recording, and again for the next one there. Drag or tap elsewhere to move the draft.</figcaption>
      </figure>
        <DraftCard open={draftOpen} onOpen={setDraftOpen} row={row} draft={draft} onDraft={setDraft} onReset={() => setDraft(draftOf(row))}
          showPlanning={showPlanning} onPlanning={setShowPlanning}
          onLoad={(match, surfaces) => {
            select(match, true);
            if (isHistorical(match)) void open(match, surfaces);
            else document.getElementById('selected').focus();
          }} />
      </div>
      <div className="archive-main">
      <SelectedCard row={row} replay={replay} pending={pending} error={error} onOpen={open} />
    {replay && <section className="archive-replay" ref={replaySection} tabIndex="-1" aria-label={`Replay of ${replay.id}`}>
      <ArchiveReplay key={replay.id + replay.surfaces} result={replay.result} onClose={() => {
        setReplay(null);
        document.getElementById('selected').focus();
      }} />
    </section>}
    <section className="archive-list" aria-label="Recordings">
      <div className="chips">
        <div role="group" aria-label="Recording type">{groups.map(([id, label]) => <button key={id} type="button" aria-pressed={group === id}
          onClick={() => { setGroup(id); setKind('all'); }}>{label} <span className="mono">{id === 'all' ? recordings.length : count('group', id)}</span></button>)}</div>
        {group !== 'demonstration' && <div role="group" aria-label="Comparison type" className="chips-kind">{Object.entries(kinds).map(([id, label]) =>
          <button key={id} type="button" aria-pressed={kind === id} onClick={() => setKind(kind === id ? 'all' : id)}>{label} <span className="mono">{count('comparison', id)}</span></button>)}</div>}
      </div>
      <p className="showing" aria-live="polite">Showing {visible.length} of {recordings.length} recordings</p>
      <table aria-label="Recordings">
        <thead><tr><th scope="col">Recording</th><th scope="col">Setup</th><th scope="col">Source (cm)</th>
          <th scope="col">Recorded outcomes</th><th scope="col"><span className="visually-hidden">Select</span></th></tr></thead>
        <tbody>{visible.map(item => {
          const chosen = item.id === row.id;
          return <tr key={item.id} data-selected={chosen}>
            <th scope="row"><span className="recording-id">{item.id}</span>
              <span className="kind"><Lineage row={item} short /><small>{item.stored}</small></span></th>
            <td data-label="Setup">{setupName(setupKey(item))}
              {isHistorical(item) && <small>{surfacesText(item)}</small>}
              {item.repeat && <small>exact repeat of {item.repeat}</small>}
              {item.valid === false && <small><Checks row={item} /></small>}</td>
            <td data-label="Source (cm)" className="mono">{item.sources.map((source, lane) => <span className="line" key={lane}>{item.sources.length > 1 && `${'AB'[lane]} `}{place(source)}</span>)}</td>
            <td data-label="Outcomes">{outcomes(item).map(({ name, result }, i) => <span className="line" key={i}>{name}: {result}</span>)}</td>
            <td><button className="btn" type="button" aria-pressed={chosen} aria-label={`${chosen ? 'Selected' : 'Select'} ${item.id}`}
              onClick={() => select(item)}>{chosen ? 'Selected' : 'Select'}</button>
              {chosen && <a className="to-selected" href="#selected">View details</a>}</td>
          </tr>;
        })}</tbody>
      </table>
    </section>
      </div>
    </div>
  </>;
}

createRoot(document.getElementById('main')).render(<App />);
