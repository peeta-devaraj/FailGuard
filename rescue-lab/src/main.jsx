import React,{useEffect,useMemo,useRef,useState} from 'react';
import {createRoot} from 'react-dom/client';
import {METHODS,LABELS,SIGNALS,frameAt,mediaTarget,replaceMethod,filterCases,causalPath,formatTime} from './playback.mjs';
import './style.css';

const asset=path=>`${import.meta.env.BASE_URL}lab/${path}`;
const friendly=value=>value.replaceAll('_',' ');
const EVENT_NAMES={disturbance:'Disturbance',alert:'Alert',recovery:'Recovery',primitive:'Physical action',failure:'Evaluator event',outcome:'Task outcome'};
const EVENT_GLYPHS={disturbance:'D',alert:'A',recovery:'R',primitive:'P',failure:'E',outcome:'T'};
const Icon=({name,...props})=><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" aria-hidden="true" {...props}>{name==='play'?<path d="m9 5 11 7-11 7Z" fill="currentColor" stroke="none"/>:name==='pause'?<><path d="M8 5v14M16 5v14" strokeWidth="3"/></>:name==='reset'?<><path d="M4 10a8 8 0 1 1 1 8M4 4v6h6"/></>:name==='arrow'?<path d="M5 12h14m-6-6 6 6-6 6"/>:<><path d="m12 3 8 4v6c0 4-8 8-8 8s-8-4-8-8V7Z"/><path d="m8 12 3 3 5-6"/></>}</svg>;

function Study({study}) {
  const primary=study.groups['full/core/disturbed'];
  return <aside className="study" aria-label="Held-out study results">
    <div className="eyebrow">THE WHOLE STUDY</div><h2>Fixed retry leads.</h2>
    <p className="subtle">Task success on 36 disturbed core scenarios.</p>
    {['fixed_retry','dqn_seed_1','no_recovery'].map((method,i)=><div key={method} className={`result-row ${method} ${i===0?'best':''}`}><span><i className={`method-dot ${method}`}/>{method==='dqn_seed_1'?'Frozen DQN':LABELS[method]}</span><strong>{primary[method].successes}<small>/{primary[method].episodes}</small></strong><div className="result-track"><i style={{width:`${primary[method].successes/primary[method].episodes*100}%`}}/></div></div>)}
    <div className="study-note"><strong>Learning remains unproven.</strong><p>DQN lift over no recovery: +8.3 percentage points. Paired 95% interval: 0 to +19.4.</p><p>Versus fixed retry: −47.2 points, interval −55.6 to −38.9.</p></div>
    <span className="scope">6 environment-seed groups · frozen M9</span>
    <details className="study-details"><summary>Other populations & limitations</summary><p>Clean core: 6/6 for all three. Nominal clean: DQN and no recovery 28/30; fixed retry 29/30. Geometry clean: 8/10 for all three.</p><p>The geometry population is distinct. Small seed groups produce coarse intervals. A 36/36 observation does not guarantee population success.</p><p>Only two scenarios have all three verified clips. Their outcomes illustrate the study; they do not estimate its frequencies.</p></details>
  </aside>;
}

function VideoPanel({recording,method,index,pair,onMethod,videoRef,time,onReady,onError,playing}) {
  const ended=time>=recording.outcome.duration_s-.001;
  const frame=frameAt(time,recording.points.length);
  return <article className={`video-panel ${method==='fixed_retry'?'fixed':''}`}>
    <header><span className={`method-dot ${method}`}/><label className="sr-only" htmlFor={`method-${index}`}>{index===0?'Left':'Right'} comparison method</label><select id={`method-${index}`} value={method} onChange={e=>onMethod(index,e.target.value)}>{METHODS.map(m=><option key={m} value={m}>{LABELS[m]}</option>)}</select><span className="recording-badge">M9 RECORDING</span></header>
    <div className="video-stage"><video key={recording.source.job_id} ref={videoRef} src={asset(recording.video)} poster={asset(recording.poster)} preload="auto" playsInline muted aria-label={`${index===0?'Left':'Right'} recording: ${LABELS[method]}`} onLoadedMetadata={e=>{e.currentTarget.currentTime=mediaTarget(time,recording.outcome.duration_s);}} onCanPlay={onReady} onError={onError}/><span className="frame-tag">Control {frame+1}<span> / {recording.outcome.controls}</span></span>{ended&&<span className="end-tag">Recording ended · last frame held</span>}<span className="sync-tag"><i/>{playing&&!ended?'Playing in sync':ended?'Recorded end state':'Shared timeline'}</span></div>
    <footer><div><span className={`outcome ${recording.outcome.task_success?'success':'failure'}`}>{recording.outcome.task_success?'Task completed':'Task not completed'}</span><span className="subtle">Recorded outcome · {recording.outcome.controls} controls</span></div><div className="primitive-count"><strong>{recording.outcome.physical_primitives_completed}/{recording.outcome.physical_primitives_attempted}</strong><span>physical actions completed</span></div></footer>
  </article>;
}

function Traces({recording,time,onSeek}) {
  const [visible,setVisible]=useState(new Set(SIGNALS.map(s=>s.key)));
  const current=recording.points[frameAt(time,recording.points.length)];
  const events=recording.events.filter(e=>e.kind!=='outcome');
  return <>
    <div className="signal-readouts">{SIGNALS.map(signal=><button key={signal.key} type="button" className={!visible.has(signal.key)?'muted':''} aria-pressed={visible.has(signal.key)} onClick={()=>setVisible(prev=>{const n=new Set(prev);n.has(signal.key)?n.delete(signal.key):n.add(signal.key);return n;})}><span><i style={{background:signal.color}}/>{signal.label}</span><strong>{current.ratios[signal.key]===null?'Not ready':`${current.ratios[signal.key].toFixed(2)}×`}</strong></button>)}</div>
    <div className="chart-wrap"><div className="chart-axis"><span>≥4×</span><span>1×</span><span>0</span></div><svg className="signal-chart" viewBox="0 0 900 138" preserveAspectRatio="none" role="img" aria-label={`Historical detector scores for ${recording.label} through ${formatTime(time)}, relative to calibrated thresholds`}>
      {[0,30,60,90,120].map(y=><line key={y} x1="0" y1={y} x2="900" y2={y} className="grid-line"/>)}
      {[0,180,360,540,720,900].map(x=><line key={x} x1={x} y1="0" x2={x} y2="120" className="grid-line"/>)}
      <line x1="0" y1="90" x2="900" y2="90" className="threshold-line"/>
      {SIGNALS.filter(s=>visible.has(s.key)).map(s=><path key={s.key} d={causalPath(recording.points,s.key,time)} fill="none" stroke={s.color} strokeWidth={s.key==='combined'?2.6:1.8} strokeDasharray={s.key==='combined'?'6 3':undefined} vectorEffect="non-scaling-stroke"/>)}
      <line x1={time/10*900} y1="0" x2={time/10*900} y2="125" className="cursor-line"/>
      {events.map((e,i)=><g key={i} aria-hidden="true"><circle cx={e.at_s/10*900} cy="131" r="3" className={`event-${e.kind}`}/></g>)}
    </svg></div><div className="chart-ticks">{[0,2,4,6,8,10].map(t=><span key={t}>{t}s</span>)}</div>
    <div className="chart-caption"><span><i className="dashed"/>1× = calibrated threshold</span><span>Past scores only · display capped at 4× · exact value above</span></div>
    <details className="events-details"><summary>Inspect recorded events <span>{recording.events.length} markers</span></summary><div className="event-list">{recording.events.map((event,i)=><button key={i} type="button" className={`event-row event-row-${event.kind}`} onClick={()=>onSeek(event.at_s)}><time>{formatTime(event.at_s)}</time><span className={`event-symbol event-${event.kind}`}>{EVENT_GLYPHS[event.kind]}</span><span><strong>{event.label}</strong><small>{event.kind==='primitive'?'Physical action completion is separate from task success.':event.detail||`${EVENT_NAMES[event.kind]} · ${event.timing}`}</small></span><Icon name="arrow"/></button>)}</div></details>
  </>;
}

function Inspector({manifest,scenario,onScenario,family,setFamily,severity,setSeverity,pauseForDemo}) {
  const [pair,setPair]=useState(['no_recovery','fixed_retry']);
  const [time,setTime]=useState(0),[playing,setPlaying]=useState(false),[rate,setRate]=useState(1);
  const [ready,setReady]=useState(new Set()),[mediaError,setMediaError]=useState(''),[traceSide,setTraceSide]=useState(0);
  const left=useRef(null),right=useRef(null),frameLoop=useRef(null);
  const matching=filterCases(manifest.scenarios,family,severity);
  const recordings=pair.map(m=>scenario.recordings[m]);
  const maxDuration=Math.max(...recordings.map(r=>r.outcome.duration_s));
  const seek=value=>{const t=Math.min(maxDuration,Math.max(0,value));setPlaying(false);setTime(t);[left,right].forEach((ref,i)=>{if(ref.current)ref.current.currentTime=mediaTarget(t,recordings[i].outcome.duration_s);});};
  const changeMethod=(index,value)=>{setPlaying(false);setReady(new Set());setPair(prev=>replaceMethod(prev,index,value));};
  useEffect(()=>{setPlaying(false);setTime(0);setReady(new Set());setMediaError('');},[scenario.id]);
  useEffect(()=>{if(pauseForDemo)setPlaying(false);},[pauseForDemo]);
  useEffect(()=>{
    let canceled=false,token;
    const check=()=>{if(canceled)return;const available=pair.filter((m,i)=>[left,right][i].current?.readyState>=2);setReady(new Set(available));if(available.length<2)token=requestAnimationFrame(check);};
    check();if(time>maxDuration)setTime(maxDuration);
    return()=>{canceled=true;cancelAnimationFrame(token);};
  },[pair.join('|'),scenario.id]);
  useEffect(()=>{
    const videos=[left.current,right.current];
    if(videos.some(v=>!v))return;
    if(!playing){videos.forEach(v=>v.pause());return;}
    let canceled=false;
    const master=recordings[1].outcome.duration_s>recordings[0].outcome.duration_s?1:0;
    videos.forEach(v=>v.playbackRate=rate);
    const tick=()=>{
      if(canceled)return;
      const t=Math.min(maxDuration,videos[master].currentTime);setTime(t);
      videos.forEach((v,i)=>{if(i===master)return;const target=mediaTarget(t,recordings[i].outcome.duration_s);
        if(t>=recordings[i].outcome.duration_s-.05){v.pause();if(!v.seeking&&Math.abs(v.currentTime-target)>.025)v.currentTime=target;}
        else if(!v.seeking&&Math.abs(v.currentTime-target)>.075)v.currentTime=target;
      });
      if(videos[master].ended||t>=maxDuration-.001){setPlaying(false);setTime(maxDuration);return;}
      frameLoop.current=requestAnimationFrame(tick);
    };
    Promise.all(videos.map((v,i)=>time<recordings[i].outcome.duration_s-.05?v.play():Promise.resolve())).then(()=>{if(!canceled)frameLoop.current=requestAnimationFrame(tick);}).catch(()=>{setPlaying(false);setMediaError('Playback paused. Press play to try again.');});
    return ()=>{canceled=true;cancelAnimationFrame(frameLoop.current);videos.forEach(v=>v.pause());};
  },[playing,rate,pair.join('|'),scenario.id]);
  useEffect(()=>{
    function key(e){if(e.code==='Space'&&!['INPUT','SELECT','BUTTON','TEXTAREA','SUMMARY'].includes(document.activeElement?.tagName)){e.preventDefault();if(ready.size===2)setPlaying(p=>!p);}}
    window.addEventListener('keydown',key);return()=>window.removeEventListener('keydown',key);
  },[ready]);
  const toggle=()=>{if(time>=maxDuration-.05){seek(0);setPlaying(true);}else setPlaying(p=>!p);};
  return <section className="inspector" aria-label="Paired recording inspector">
    <div className="scenario-toolbar"><div className="field scenario-field"><label htmlFor="scenario">RECORDED SCENARIO <span>{matching.length} available</span></label><select id="scenario" value={scenario.id} onChange={e=>{setPlaying(false);onScenario(e.target.value);}}>{matching.map(c=><option key={c.id} value={c.id}>{c.title} · seed {c.seed}</option>)}</select></div><div className="field"><label htmlFor="family">DISTURBANCE</label><select id="family" value={family} onChange={e=>setFamily(e.target.value)}><option value="all">Both families</option><option value="source_impulse">Source impulse</option><option value="grasp_disruption">Grasp disruption</option></select></div><div className="field"><label htmlFor="severity">SEVERITY</label><select id="severity" value={severity} onChange={e=>setSeverity(e.target.value)}><option value="all">All recorded</option><option value="medium">Medium</option><option value="high">High</option><option value="low" disabled>Low · no recorded clips</option></select></div></div>
    <div className="scenario-heading"><div><div className="eyebrow">PAIRED FULL EPISODES · SEED {scenario.seed}</div><h2>{scenario.title}</h2><p>{scenario.description}</p></div><span className={`severity-pill ${scenario.severity}`}>{friendly(scenario.family)} <b>· {scenario.severity}</b></span></div>
    <div className="video-grid">{recordings.map((r,i)=><VideoPanel key={i} recording={r} method={pair[i]} index={i} pair={pair} onMethod={changeMethod} videoRef={i===0?left:right} time={time} onReady={()=>setReady(prev=>new Set([...prev,pair[i]]))} onError={()=>{setPlaying(false);setMediaError('A recording could not load. Reload this page to retry.');}} playing={playing}/>)}</div>
    {mediaError&&<p role="alert" className="error-note">{mediaError}</p>}
    <div className="transport"><button className="play-button" type="button" onClick={toggle} disabled={ready.size<2} aria-label={playing?'Pause paired recordings':'Play paired recordings'}><Icon name={playing?'pause':'play'}/><span>{playing?'Pause':ready.size<2?'Loading':'Play'}</span></button><button type="button" className="icon-button" onClick={()=>seek(0)} aria-label="Restart paired recordings"><Icon name="reset"/></button><label className="sr-only" htmlFor="seek">Shared playback time</label><input id="seek" aria-label="Shared playback time" type="range" min="0" max={maxDuration} step="0.05" value={time} onChange={e=>seek(Number(e.target.value))}/><output htmlFor="seek" className="clock" aria-live="off">{formatTime(time)}<span> / {formatTime(maxDuration)}</span></output><label className="sr-only" htmlFor="speed">Playback speed</label><select id="speed" value={rate} onChange={e=>setRate(Number(e.target.value))}><option value="0.5">0.5×</option><option value="1">1×</option><option value="2">2×</option></select></div>
    <div className="playback-note"><span><i className="linked-dot"/>One clock · 20 Hz recordings</span><span>Shorter recordings hold their last real frame.</span></div>
    <section className="trace-section" aria-label="Causal monitor traces"><div className="trace-heading"><div><div className="eyebrow">THE DECISION HISTORY</div><h3>Signals before each control</h3></div><div className="trace-tabs" aria-label="Choose trace method">{pair.map((m,i)=><button key={m} type="button" aria-pressed={traceSide===i} onClick={()=>setTraceSide(i)}>{i===0?'Left':'Right'} · {scenario.recordings[m].label}</button>)}</div></div>
    {!scenario.baseline_detection.advance_alert&&<div className="late-note"><span className="late-icon">!</span><p><strong>Missed advance detection on the unprotected baseline.</strong> The first combined alert follows physical failure onset. A later alert can still trigger recovery.</p></div>}
    <Traces key={pair[traceSide]+scenario.id} recording={recordings[traceSide]} time={time} onSeek={seek}/>
    <details className="read-chart"><summary>How to read this evidence</summary><p>Scores use observations available before each control. Each individual trace is divided by its own calibrated threshold. The dashed combined trace uses the frozen fusion threshold and drives alerts. Values are risk signals, not probabilities.</p><p>Video frame t shows the observation after control t; score t was available before that control. Evaluator onset frame f is placed at video timestamp (f−1)/20. Evaluator annotations are retrospective and are separate from selector inputs.</p><div className="threshold-values">{SIGNALS.map(s=><span key={s.key}>{s.label}<strong>{manifest.thresholds[s.key].toPrecision(4)}</strong></span>)}</div><p>Physical action completion is a geometry-based proxy. It does not mean the stacking task succeeded. The recorded task outcome uses native evaluator feedback.</p></details>
    </section>
  </section>;
}

function App(){
  const [manifest,setManifest]=useState(null),[scenario,setScenario]=useState(null),[id,setId]=useState(''),[family,setFamily]=useState('all'),[severity,setSeverity]=useState('all'),[error,setError]=useState(''),[demoOpen,setDemoOpen]=useState(false);
  const dialog=useRef(null);
  useEffect(()=>{fetch(asset('manifest.json')).then(r=>{if(!r.ok)throw Error('Export not found');return r.json();}).then(m=>{setManifest(m);setId(m.scenarios[0].id);}).catch(()=>setError('The recorded evidence could not load. Check that the M10 export is available, then reload.'));},[]);
  const matching=useMemo(()=>manifest?filterCases(manifest.scenarios,family,severity):[],[manifest,family,severity]);
  useEffect(()=>{if(matching.length&&!matching.some(c=>c.id===id))setId(matching[0].id);},[matching,id]);
  useEffect(()=>{if(!id)return;const controller=new AbortController();setScenario(null);fetch(asset(`scenarios/${id}.json`),{signal:controller.signal}).then(r=>{if(!r.ok)throw Error('Missing recording');return r.json();}).then(setScenario).catch(e=>{if(e.name!=='AbortError')setError('This recording could not load. Reload to retry.');});return()=>controller.abort();},[id]);
  useEffect(()=>{if(demoOpen)dialog.current?.showModal();else dialog.current?.close();},[demoOpen]);
  return <><a className="skip-link" href="#main">Skip to recordings</a><header className="topbar"><a className="brand" href="./" aria-label="Rescue Lab home"><span className="brand-mark"><Icon name="shield"/></span><span>Rescue Lab<small>by FailGuard</small></span></a><div className="topbar-meta"><span className="verified-dot"/>FROZEN M9 EVIDENCE<span className="divider"/><span>StackCube · 200 controls</span></div><button className="demo-button" onClick={()=>setDemoOpen(true)} type="button"><Icon name="play"/>Watch the 60s demo</button></header>
    <main id="main"><section className="intro"><div><div className="eyebrow">ROBOT RECOVERY, WITH THE EVIDENCE ATTACHED</div><h1>Watch the retry.<br className="mobile-break"/> Inspect the result.</h1><p>Real recordings. Shared time. Every task outcome kept in view.</p></div><div className="intro-note"><span>01 / INSPECT</span><p>Compare the same initial state.<br/>See what the guard did next.</p></div></section>
    {error?<section className="loading" role="alert"><h2>Evidence unavailable</h2><p>{error}</p><button onClick={()=>location.reload()}>Reload evidence</button></section>:!manifest?<section className="loading" role="status">Loading frozen experiment records…</section>:<div className="workspace"><Study study={manifest.study}/>{matching.length===0?<section className="loading"><h2>No filmed scenario matches both filters.</h2><p>Only two M9 scenarios have paired recordings. Their full traces remain genuine.</p><button onClick={()=>{setFamily('all');setSeverity('all');}}>Reset filters</button></section>:scenario?<Inspector key={scenario.id} manifest={manifest} scenario={scenario} onScenario={setId} family={family} setFamily={setFamily} severity={severity} setSeverity={setSeverity} pauseForDemo={demoOpen}/>:<section className="loading" role="status">Loading paired recordings…</section>}</div>}
    <footer className="page-footer"><span><Icon name="shield"/>Authentic recordings · models and thresholds unchanged</span><a href={asset('manifest.json')} download="failguard-m10-evidence.json">Download evidence manifest <Icon name="arrow"/></a></footer></main>
    <dialog ref={dialog} onClose={()=>{dialog.current?.querySelector('video')?.pause();setDemoOpen(false);}} aria-labelledby="demo-title"><div className="dialog-heading"><div><div className="eyebrow">RECORDED M9 FOOTAGE</div><h2 id="demo-title">Rescue Lab in 60 seconds</h2></div><button type="button" onClick={()=>{dialog.current?.querySelector('video')?.pause();setDemoOpen(false);}} aria-label="Close demo">×</button></div>{manifest&&<><video controls preload="metadata" playsInline src={demoOpen?asset(manifest.demo.video):undefined} poster={scenario?asset(scenario.recordings.fixed_retry.poster):undefined}><track kind="captions" srcLang="en" label="English" src={asset(manifest.demo.captions)} default/></video><p>Real-time source clips, followed by a labeled end-state hold. No new outcome footage. <a href={asset(manifest.demo.transcript)}>Read the transcript</a></p></>}</dialog>
  </>;
}

createRoot(document.getElementById('root')).render(<App/>);
