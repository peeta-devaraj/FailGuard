import { useState } from 'react';
import PlacementMap, { outsideMap } from './placement-map.jsx';
import { RunResults, ScenePlayback, replayEvents, replayStatus, useRunPlayback } from './placement-replay.jsx';
import { strategies } from './strategies.mjs';

const centimetres = value => (value * 100).toFixed(2).replace('-', '−');

export default function ArchiveReplay({ result, onClose }) {
  const [surfaceId, setSurfaceId] = useState((result.surfaces.find(item => item.surface.id === 'original') ?? result.surfaces[0]).surface.id);
  const [method, setMethod] = useState('carry_and_place');
  const lastControl = Math.max(...result.surfaces.flatMap(item => item.runs.map(run => run.controls)));
  const playback = useRunPlayback(lastControl, result.control_hz);
  const active = result.surfaces.find(item => item.surface.id === surfaceId);
  const branch = active.runs.find(run => run.method === method);
  const sample = branch.frames[Math.min(playback.control, branch.controls)];
  const status = replayStatus(branch, playback.control, result.push, result.control_hz);

  function toStage() {
    document.getElementById('replay-stage').scrollIntoView({ block: 'nearest' });
  }

  return <>
    <figure className="replay-stage dark" id="replay-stage">
      <PlacementMap sample={sample} />
      <div className="replay-side">
        <p>Recorded replay</p>
        <p className="replay-status" data-kind={status.kind}>{status.label}</p>
        <ScenePlayback active={active} surfaces={result.surfaces} method={method} onMethod={setMethod} onSurface={setSurfaceId}
          playback={playback} onEdit={onClose} editLabel="Close replay" events={replayEvents(result, branch)} archived />
        <figcaption>
          <p>{strategies[method]} · {active.surface.label} · {result.push_enabled ? 'push on' : 'push off'}</p>
          <p>Red cube {sample.source.map(centimetres).join(', ')} cm · gripper height {centimetres(sample.tcp[2])} cm</p>
          <p>Seen from above. Red: source cube. Teal: target cube. Ring: gripper.</p>
          {outsideMap(sample.source.map(value => value * 100)) && <p role="status"><strong>The recorded red cube is outside the displayed map.</strong></p>}
        </figcaption>
      </div>
    </figure>
    <RunResults result={result} active={active} playback={playback} onSurface={id => { setSurfaceId(id); toStage(); }}
      onEvent={(strategy, step) => { setMethod(strategy); toStage(); playback.seek(step); }} />
  </>;
}
