import { useEffect, useRef, useState } from 'react';
import { LABELS, filterCases, frameAt, mediaTarget, replaceMethod } from './playback.mjs';

export const asset = name => `${import.meta.env.BASE_URL}lab/${name}`;
export const fieldAsset = name => `${import.meta.env.BASE_URL}field/${name}`;
export const methods = ['fixed_retry', 'dqn_seed_1', 'no_recovery'];
export const methodName = key => LABELS[key];

async function readEvidence(path, signal) {
  const response = await fetch(asset(path), { signal });
  if (!response.ok) throw new Error(`Could not load ${path}`);
  return response.json();
}

export function useEvidence() {
  const [record, setRecord] = useState(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    const request = new AbortController();
    async function load() {
      try {
        const manifest = await readEvidence('manifest.json', request.signal);
        const params = new URLSearchParams(location.search);
        const requested = manifest.scenarios.find(item => item.id === params.get('case'));
        const scenario = await readEvidence(`scenarios/${(requested ?? manifest.scenarios[0]).id}.json`, request.signal);
        const eventKind = params.get('event');
        const entryEvent = requested && ['failure', 'recovery', 'primitive', 'outcome'].includes(eventKind)
          ? scenario.recordings.fixed_retry.events.find(event => event.kind === eventKind)
          : undefined;
        const unknownCase = requested ? null : params.get('case');
        if (!request.signal.aborted) setRecord({ manifest, scenario, entryEvent, unknownCase });
      } catch (error) {
        if (error.name !== 'AbortError') setError(true);
      }
    }
    load();
    return () => request.abort();
  }, []);

  return { record, error };
}

export function useCase({ manifest, scenario: first }) {
  const [scenario, setScenario] = useState(first);
  const [requested, setSelected] = useState(first.id);
  const [family, setFamily] = useState('all');
  const [severity, setSeverity] = useState('all');
  const [failed, setFailed] = useState(null);
  const matches = filterCases(manifest.scenarios, family, severity);
  const selected = matches.find(item => item.id === requested)?.id ?? matches[0]?.id;

  useEffect(() => {
    if (!selected || selected === scenario.id) return;
    const request = new AbortController();
    setSelected(selected);
    setFailed(null);
    readEvidence(`scenarios/${selected}.json`, request.signal)
      .then(next => { if (!request.signal.aborted) setScenario(next); })
      .catch(error => { if (error.name !== 'AbortError') setFailed(selected); });
    return () => request.abort();
  }, [selected, scenario.id]);

  return {
    manifest, scenario, matches, selected, setSelected, family, setFamily, severity, setSeverity,
    pending: Boolean(selected && selected !== scenario.id), loadError: Boolean(selected && failed === selected),
  };
}

export function usePlayback(scenario, hz, startTime = 0) {
  const [pair, setPair] = useState(['no_recovery', 'fixed_retry']);
  const [time, setTime] = useState(startTime);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);
  const [ready, setReady] = useState([false, false]);
  const [error, setError] = useState('');
  const left = useRef(null);
  const right = useRef(null);
  const clock = useRef(startTime);
  const clips = pair.map(key => scenario.recordings[key]);
  const duration = Math.max(...clips.map(clip => clip.outcome.duration_s));
  const refs = [left, right];

  function pause() {
    refs.forEach(ref => ref.current?.pause());
    setPlaying(false);
  }

  function seek(value) {
    const target = Math.max(0, Math.min(duration, value));
    pause();
    refs.forEach((ref, side) => {
      if (ref.current?.readyState) ref.current.currentTime = mediaTarget(target, clips[side].outcome.duration_s, hz);
    });
    clock.current = target;
    setTime(target);
  }

  function toggle() {
    if (!ready.every(Boolean)) return;
    if (playing) return pause();
    if (clock.current >= duration - 1 / hz) seek(0);
    setError('');
    setPlaying(true);
  }

  function setMethod(side, key) {
    if (pair[side] === key) return;
    const next = replaceMethod(pair, side, key);
    pause();
    setError('');
    setReady(previous => previous.map((loaded, index) => loaded && next[index] === pair[index]));
    const nextDuration = Math.max(...next.map(method => scenario.recordings[method].outcome.duration_s));
    if (clock.current > nextDuration) seek(nextDuration);
    setPair(next);
  }

  function align(side, video) {
    video.currentTime = mediaTarget(clock.current, clips[side].outcome.duration_s, hz);
  }

  function markReady(side) {
    setReady(previous => previous[side] ? previous : previous.map((loaded, index) => loaded || index === side));
  }

  useEffect(() => {
    const videos = [left.current, right.current];
    if (!playing || videos.some(video => !video)) return;
    const lengths = pair.map(key => scenario.recordings[key].outcome.duration_s);
    const master = lengths[1] > lengths[0] ? 1 : 0;
    const follower = 1 - master;
    const interval = 1 / hz;
    let canceled = false;
    let frame;
    videos.forEach(video => { video.playbackRate = speed; });

    function tick() {
      if (canceled) return;
      const seconds = Math.min(duration, videos[master].currentTime);
      const target = mediaTarget(seconds, lengths[follower], hz);
      const other = videos[follower];
      if (seconds >= lengths[follower] - interval) other.pause();
      if (!other.seeking && Math.abs(other.currentTime - target) > (other.paused ? 0.025 : 0.075)) {
        other.currentTime = target;
      }
      const finished = videos[master].ended || seconds >= duration - 0.001;
      clock.current = finished ? duration : seconds;
      setTime(clock.current);
      if (finished) setPlaying(false);
      else frame = requestAnimationFrame(tick);
    }

    Promise.all(videos.map((video, side) => clock.current < lengths[side] - interval ? video.play() : undefined))
      .then(() => { if (!canceled) frame = requestAnimationFrame(tick); })
      .catch(() => {
        if (canceled) return;
        setPlaying(false);
        setError('Playback paused. Press Play to try again.');
      });
    return () => {
      canceled = true;
      cancelAnimationFrame(frame);
      videos.forEach(video => video.pause());
    };
  }, [duration, hz, pair, playing, scenario, speed]);

  return {
    pair, clips, time, duration, playing, speed, error, refs, seek, pause, toggle, setSpeed, setMethod, align,
    ready: ready.every(Boolean), markReady, hz,
    reportError: () => { pause(); setError('A recording could not load. Reload the page to retry.'); },
  };
}

export function Recording({ lab, side }) {
  const clip = lab.clips[side];
  const current = frameAt(lab.time, clip.points.length, lab.hz) + 1;
  const ended = lab.time >= clip.outcome.duration_s - 0.001;
  // As in the Experimental Lab, a run that has ended turns grey while the other carries on.
  return <div className="recording" data-playing={lab.playing} data-ended={ended && clip.outcome.duration_s < lab.duration}>
    <video key={clip.source.job_id} ref={lab.refs[side]} preload="auto" muted playsInline
      poster={fieldAsset(`m9/${clip.source.job_id}.jpg`)} src={fieldAsset(`m9/${clip.source.job_id}.mp4`)}
      aria-label={`${side === 0 ? 'Left' : 'Right'} recording: ${methodName(lab.pair[side])}`}
      onLoadedMetadata={event => lab.align(side, event.currentTarget)}
      onCanPlay={() => lab.markReady(side)} onError={lab.reportError} />
    {ended && <span className="frame-held">Last frame held</span>}
    <span className="frame-readout">Control {current} / {clip.outcome.controls}</span>
  </div>;
}

export function Demo({ dialog, onClose }) {
  const [loaded, setLoaded] = useState(false);
  return <dialog ref={dialog} className="demo-dialog" aria-labelledby="demo-title"
    onClose={event => {
      event.currentTarget.querySelector('video')?.pause();
      onClose();
    }}
    onToggle={event => { if (event.newState === 'open') setLoaded(true); }}>
    <header><h2 id="demo-title">Recovery under disturbance</h2>
      <form method="dialog"><button type="submit" aria-label="Close demo">×</button></form>
    </header>
    <video controls playsInline preload="metadata" aria-label="Recovery under disturbance, silent research film"
      poster={fieldAsset('film-poster.png')} src={loaded ? fieldAsset('flagship.mp4') : undefined}>
      <track kind="captions" src={fieldAsset('flagship.en.vtt')} srcLang="en" label="English" default />
    </video>
    <p>Silent film · Archived-pose reconstruction with labeled holds and a detail crop.
      {' '}<a href={fieldAsset('flagship-transcript.txt')}>Read the timed transcript</a></p>
  </dialog>;
}
