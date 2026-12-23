import {assessTreatment} from '/admission.mjs';
import {gapText,sample,TRACE_CLIP_MM} from '/recorder.mjs';
import {assertIdentity,assertProtocolIneligible,PROTOCOL_INELIGIBLE,VERIFIED_COMPARISON,sameConfig} from '/identity.mjs';
import {managedHeaders} from '/managed-window.mjs';

const $=id=>document.getElementById(id);
const names={approach:'Approach',grasp:'Grasp',lift:'Lift',transport:'Transport',alignment:'Align',
  descent:'Descent',release:'Release command',verification:'Verify',retreat:'Post-stack retreat',
  recovery_settle:'Withdraw and wait',recovery_approach:'Approach settled cube',recovery_grasp:'Regrasp',
  recovery_lift:'Lift after regrasp'};
const state={pair:null,frame:0,detail:false,paths:false,playing:0,redraw:0,working:false,bench:null,
  quality:'balanced',speed:1,ticks:[],skipped:0,cues:true,viewEvents:[],gripLoss:-1,replayEnabled:false,ineligible:new Set(),flags:[]};
const box=$('box');
const archive=$('archive');
const timeline=$('timeline');
const a3Id='live-a945169e54dbdb9c';
const a3Recordings=new Set([a3Id,'live-60c6dfc85cdf0529']);
const a3Moments=[
  {frame:0,title:'The same stack, two responses',kind:'context',
    text:'Both arms must place the red cube on the teal cube and move away. They start in the same position and face the same forced opening. Only B can try picking up the cube again.'},
  {frame:47,title:'Both grippers are forced open',kind:'disturbance',
    text:'The jaw command is overridden for 50 milliseconds while the arms carry the cube. Both simulator grip flags switch off as the cube starts to fall.'},
  {frame:48,title:'A stops. B pulls back.',kind:'stop',
    text:'The jaws close again and the simulator reports a grasp. The cube is still falling: it dropped another 9.6 mm in one step. A stops because the cube slipped outside the expected holding position. B backs away to let it settle.'},
  {frame:61,title:'B returns to the settled cube',kind:'decision',
    text:'B waited until the cube settled and was within reach, then approached it from above. A has no recorded frames after the stop.'},
  {frame:83,title:'B tries another pickup',kind:'recovery',
    text:'The fingers begin closing on the cube where it settled. This is the regrasp attempt. The stack is still ahead.'},
  {frame:96,title:'B carries the cube again',kind:'recovery',
    text:'After closing and lifting, B resumes carrying the cube toward the teal target.'},
  {frame:137,title:'B completes the stack',kind:'outcome',
    text:'The simulator records a successful stack. The last step is to see whether it stays standing as the hand moves away.'},
  {frame:145,title:'The stack holds as B moves away',kind:'outcome',
    text:'The red cube stayed on the teal cube through B’s retreat. A stopped at F48; its later behavior is unknown.'},
];
const compact=matchMedia('(max-width:740px)');
const short=matchMedia('(max-height:520px)'); // A phone held sideways, or a zoomed-in desktop page.
const source=$('map-source');
const target=$('map-target');
const conditionNames={clean:'Clean repeat',held_tug:'Held tug',source_push:'Source push',jaw_fault:'Gripper fault'};
const conditionNotes={
  clean:'Same controller and initial conditions twice.',
  source_push:'A single tangential push while the cube is grounded and the jaws are open.',
  held_tug:'A 32 N downward force for 20 ms early in transport.',
  jaw_fault:'One 50 ms gripper-open override. This is a controlled actuator fault.'
};
const isMethods=pair=>['fault_recovery','recovery_methods'].includes(pair.comparison);
// LQ3 used an earlier regrasp rule. It is a different controller from the later guarded regrasp.
const isEarlierVariant=pair=>pair.comparison==='fault_recovery';
const conditionTitle=condition=>({clean:'Clean',held_tug:'Held tug',source_push:'Source push',jaw_fault:'Gripper fault'}[condition]??'Unknown condition');
const namesFor=pair=>{
  if(pair.comparison==='workspace')return pair.runs.map(run=>`Standard controller · ${run.source_cm.map(signed).join(', ')} cm`);
  if(isEarlierVariant(pair))return ['Standard controller','Earlier regrasp variant'];
  if(isMethods(pair))return ['Standard controller','Guarded regrasp'];
  return ['Standard controller · clean','Standard controller · '+(conditionNames[pair.experiment]??'Held tug').toLowerCase()];
};

async function load(url,options){
  let response;
  try{
    response=await fetch(url,{...options,signal:AbortSignal.timeout(6500)});
  }catch(error){
    if(error instanceof TypeError||error.name==='TimeoutError')
      throw Object.assign(new Error(pendingReceipt()
        ?'The local runner is disconnected. Open the FailGuard launcher, then use Reconnect to last request.'
        :'The local FailGuard site did not answer. Start it again, then reload this page.'),{disconnected:true});
    throw error;
  }
  if(!response.ok){
    const error=await response.json().catch(()=>null);
    throw Object.assign(new Error(error?.error??'The local comparison could not be loaded.'),{status:response.status});
  }
  return response.json();
}

function mapCoordinate(x,y){
  const [left,right,bottom,top]=state.display;
  return [(x-left)/(right-left),(top-y)/(top-bottom)];
}

function mapCube(dot,x,y){
  const [u,v]=mapCoordinate(x,y);
  dot.style.left=100*u+'%';
  dot.style.top=100*v+'%';
}

function geometric(x,y){
  const [left,right,bottom,top]=state.workspace.bounds_cm;
  const [tx,ty]=state.workspace.geometry.target_cm;
  if(!Number.isFinite(x)||!Number.isFinite(y)||x<left||x>right||y<bottom||y>top)return 'Outside the screened bounds';
  if(Math.hypot(x-tx,y-ty)<state.workspace.target_clearance_cm)return 'Target needs 6 cm clearance';
  for(const a of [Math.floor(x),Math.ceil(x)])for(const b of [Math.floor(y),Math.ceil(y)]){
    if(!state.screen.has(a+','+b))return 'The surrounding IK samples did not all pass';
  }
  return null;
}

const draftMode=()=>$('mode').querySelector(':checked').value;
const setupDraft=()=>({x:$('x').valueAsNumber,y:$('y').valueAsNumber,mode:draftMode(),experiment:$('condition').value});
const draftKey='failguard-lab-draft';
const treatmentFor=config=>assessTreatment(config,state.workspace.treatment_evidence);
const dataEndpoint=id=>(state.ineligible.has(id)?'/api/ineligible/':'/api/pair/')+id;

function placement(){
  if(!state.workspace)return;
  const x=$('x').valueAsNumber,y=$('y').valueAsNumber;
  const invalid=geometric(x,y);
  if(Number.isFinite(x)&&Number.isFinite(y))mapCube(source,x,y);
  source.dataset.illegal=String(Boolean(invalid));
  const tested=state.workspace.outcomes.find(row=>Math.hypot(row.xy_cm[0]-x,row.xy_cm[1]-y)<.0005);
  $('placement-note').textContent=invalid??(tested
    ? `Clean test ${tested.id.toUpperCase()} · ${tested.first_success===null?'stopped':'stacked'}`
    : 'Screened · exploratory for a new run');
  const treatment=invalid?null:treatmentFor(setupDraft());
  $('treatment-admission').textContent=treatment?.message??'';
  $('treatment-details').hidden=invalid!==null||treatment?.state==='not_requested';
  $('treatment-summary').textContent=!treatment?'Choose a reachable placement first.'
    :treatment.state==='not_requested'?'Both runs are set to proceed without a disturbance.'
    :treatment.state==='known_ineligible'?treatment.message
    :'Reach is checked now. The disturbance only happens if the cube and robot meet its rule at the trigger.';
  const draftConfig=setupDraft();
  const condition=conditionTitle(draftConfig.experiment);
  $('design-question').textContent=draftConfig.mode==='methods'
    ?(draftConfig.experiment==='clean'?'A asks the standard controller to stack. B runs the same clean task with guarded regrasp available.'
      :'Both arms start in the same place and can receive the same jaw fault. Only B can attempt guarded regrasp.')
    :(draftConfig.experiment==='clean'?'A and B repeat the same starting position with the standard controller and no disturbance.'
      :'A runs clean. B uses the same controller and placement with the '+condition.toLowerCase()+' if eligible.');
  $('replay-toggle').disabled=state.working||state.selecting;
  $('mode-replay').disabled=state.working||state.selecting||!archive.options.length;
  $('mode-design').disabled=state.working||state.selecting;
  setStep('r-place',invalid?'fail':'pass');
  setStep('r-treat',invalid?'na':treatment.state==='known_ineligible'?'fail':treatment.state==='not_requested'?'pass':'open');
  const draft=JSON.stringify(draftConfig);
  if(state.draft!==draft){
    if(state.draft&&!state.applyingDraft)state.draftNotice='Draft changed';
    state.draft=draft;
    state.checked=null;
    state.checkError=null;
    state.draftRevision=(state.draftRevision??0)+1;
    if(state.draftReady&&canDesign())saveDraft();
  }
  const checkable=!invalid&&treatment?.state!=='known_ineligible';
  const checked=checkable&&state.checked?.draft===draft;
  $('run').disabled=!checkable||state.working||state.selecting||Boolean(state.hasQueued)||
    (state.setup.allow_native?!checked:!state.setup.allow_planning);
  $('run').classList.toggle('primary',state.setup.allow_native?checked:state.setup.allow_planning);
  $('check-setup').classList.toggle('primary',!checked&&$('open-latest').hidden);
  $('check-setup').disabled=!checkable||state.working||!(state.setup.allow_native||state.setup.allow_planning);
  paintDraftAction(draftConfig,invalid,treatment,checked);
  setStep('r-check',!checkable?'na':checked?'pass':'open',
    invalid?'Fix the placement first.':!checkable?'This treatment is known to be ineligible here.'
    :checked?'This exact draft passed. Any edit requires a new check.':'Check this exact draft to enable saving.');
  const progress=state.jobStage;
  const available=state.setup.allow_native;
  setStep('r-run',!available?'locked':progress==='failed'?'fail':progress==='complete'?'pass':'open',
    !available?'Native execution is available from the primary FailGuard launcher.'
    :progress==='queued'?'Request saved. Follow the handoff below.'
    :progress==='running'?'The CPU runner is working on the saved request.'
    :progress==='failed'?'The saved request did not produce a verified result.'
    :progress==='complete'?'The CPU worker finished and released its resources.'
    :state.setup.managed_window?'The launcher closes its Chrome window before measuring native headroom.'
    :'After saving, close the browser before starting the CPU worker.');
  setStep('r-replay',progress==='complete'?'pass':'locked',progress==='complete'
    ?(state.resultKind===PROTOCOL_INELIGIBLE?'Execution sealed without the jaw fault.':'Matched result verified and available in Replay.')
    :'Available after the CPU worker exits and integrity checks pass.');
}

function saveDraft(){
  sessionStorage.setItem(draftKey,JSON.stringify({...setupDraft(),x:$('x').value,y:$('y').value}));
}

function paintDraftAction(config,invalid,treatment,checked){
  const panel=$('draft-state');
  const action=state.setup.managed_window?'run':'save';
  let title=state.draftNotice||'Check required';
  let detail='Choose Check setup before you '+action+' this draft.';
  let badge='open';
  if(invalid||treatment?.state==='known_ineligible'){
    title=invalid?'Fix the placement':'Change the placement or treatment';
    detail=invalid||treatment.message;
    badge='fail';
  }else if(state.checking){
    title='Checking this setup';
    detail='Screening the current placement, comparison and treatment.';
  }else if(state.checkError){
    title='Setup check did not pass';
    detail=state.checkError;
    badge='fail';
  }else if(checked){
    title='Setup ready';
    badge='pass';
    detail=state.setup.managed_window
      ?'Run to save this draft, close this FailGuard window and check RAM for CPU execution.'
      :'Save this draft for the local launcher. For a one-step run, open the site with OPEN_FAILGUARD.cmd.';
  }
  if(state.hasQueued){
    title='There is already a saved request';
    detail='Continue with the saved request before submitting another.';
    badge='open';
  }
  $('draft-mode').textContent=config.mode==='methods'?'Compare the controllers':'Disturbance against a clean run';
  $('draft-condition').textContent=conditionTitle(config.experiment);
  for(const axis of ['x','y'])$('draft-'+axis).textContent=$(axis).value?$(axis).value+' cm':'not set';
  if($('draft-title').textContent!==title)$('draft-title').textContent=title;
  if($('draft-next').textContent!==detail)$('draft-next').textContent=detail;
  panel.dataset.state=badge;
}

function drawMap(){
  if(!state.workspace)return;
  const grid=$('map-grid'),dpr=Math.min(2,devicePixelRatio);
  const w=grid.width=Math.round(grid.clientWidth*dpr), h=grid.height=Math.round(grid.clientHeight*dpr);
  if(!w||!h)return;
  const ctx=grid.getContext('2d');
  const point=(x,y)=>mapCoordinate(x,y).map((s,i)=>s*(i?h:w));
  const [left,right,bottom,top]=state.workspace.bounds_cm;
  for(let x=left;x<right;x++)for(let y=bottom;y<top;y++){
    if(![x,x+1].every(a=>[y,y+1].every(b=>state.screen.has(a+','+b))))continue;
    const [u,v]=point(x,y+1),[uu,vv]=point(x+1,y);
    ctx.fillStyle=x>=-12&&x<12&&y>=-20&&y<20?'#465961':'#33444c';
    ctx.fillRect(u,v,uu-u+.3,vv-v+.3);
  }
  ctx.lineWidth=dpr;
  ctx.strokeStyle='#7c9099';
  ctx.fillStyle='#c9cdcf';
  ctx.font=`${12*dpr}px "Source Sans 3", sans-serif`;
  for(const x of [-16,-8,0,8,16]){
    const [a,b]=point(x,bottom),[,t]=point(x,top);
    ctx.globalAlpha=.45;ctx.beginPath();ctx.moveTo(a,t);ctx.lineTo(a,b);ctx.stroke();
    ctx.globalAlpha=1;ctx.fillText(String(x),a-5*dpr,b+11*dpr);
  }
  for(const y of [-20,-10,0,10,20]){
    const [a,b]=point(left,y),[c]=point(right,y);
    ctx.globalAlpha=.45;ctx.beginPath();ctx.moveTo(a,b);ctx.lineTo(c,b);ctx.stroke();
    ctx.globalAlpha=1;ctx.fillText(String(y),a+3*dpr,b-2*dpr);
  }
  const [x,y]=point(-12,20),[u,v]=point(12,-20);
  ctx.strokeStyle='#a7adb0';ctx.setLineDash([4*dpr,3*dpr]);ctx.strokeRect(x,y,u-x,v-y);ctx.setLineDash([]);
  const [tx,ty]=state.workspace.geometry.target_cm;
  const [cx,cy]=point(tx,ty),[ex,ey]=point(tx+6,ty-6);
  ctx.fillStyle='#17332f';ctx.strokeStyle='#5fd0c3';
  ctx.beginPath();ctx.ellipse(cx,cy,ex-cx,ey-cy,0,0,Math.PI*2);ctx.fill();ctx.stroke();
  for(const row of state.workspace.outcomes){
    const [a,b]=point(...row.xy_cm);
    ctx.beginPath();ctx.arc(a,b,2.7*dpr,0,Math.PI*2);
    ctx.fillStyle=row.first_success===null?'#1f2b31':'#5fd0c3';ctx.fill();
    ctx.strokeStyle=row.first_success===null?'#f4f6f6':'#1f2b31';ctx.stroke();
  }
}

function placeFromPointer(event){
  const rect=$('map').getBoundingClientRect();
  const [a,b,c,d]=state.display;
  const [left,right,bottom,top]=state.workspace.bounds_cm;
  const x=Math.max(left,Math.min(right,a+(b-a)*(event.clientX-rect.left)/rect.width));
  const y=Math.max(bottom,Math.min(top,d-(d-c)*(event.clientY-rect.top)/rect.height));
  $('x').value=x.toFixed(3);
  $('y').value=y.toFixed(3);
  placement();
}

function fullscreenChanged(){
  $('transport-note').textContent='';
  setViewport();
  // Each view hides the other's controls, so focus moves with the visitor.
  $(document.fullscreenElement===box?'fs-play':'fullscreen').focus({preventScroll:true});
}

function setViewport(){
  const small=String(compact.matches||short.matches);
  if($('facts').dataset.small!==small){
    $('facts').dataset.small=small;
    $('facts').open=$('more-events').open=$('recording-picker').open=small==='false';
  }
  drawSoon();
  drawTrace();
}

// The plot and readouts end with each run's last sample. The rendered pose alone may be retained.
// Red marks the fault and teal a completed stack. Every other event stays neutral.
const kindColor={disturbance:'#ff8a7d',outcome:'#5fd0c3'};
const stripNames={...names,recovery_settle:'Withdraw',recovery_approach:'Reapproach',recovery_lift:'Lift',release:'Release',retreat:'Retreat'};
const laneColor=['#f4f6f6','#9cc6e4'];
const tracePad=()=>compact.matches?16:24;
const flagText=value=>value===null?'unavailable':String(value);
const pastEnd=(run,frame)=>frame>run.controls;

function probe(run,frame){
  if(pastEnd(run,frame))return 'No samples after F'+run.controls;
  const recorded=sample(run,frame);
  if(!recorded)return 'Measurement unavailable';
  return 'Cube centre to tool centre point '+gapText(recorded.distance)+' · grip flag '+flagText(recorded.grasp);
}

function showSample(run,i){
  const ended=pastEnd(run,state.frame);
  const recorded=ended?null:sample(run,state.frame);
  const flag=ended?'no record':recorded?flagText(recorded.grasp):'unavailable';
  $('flag'+i).textContent=flag;
  $('flag'+i).dataset.flag=flag;
  $('gap'+i).textContent=ended?'after F'+run.controls:'cube to TCP '+gapText(recorded?.distance??null);
  $('probe'+i).textContent=ended?'no record':'grip '+flag+' · TCP '+gapText(recorded?.distance??null);
}

function endPlate(run,i){
  const plate=$('end'+i);
  const held=heldThroughRetreat(run,state.ineligible.has(state.pair.id));
  const past=pastEnd(run,state.frame);
  const show=past||(!held&&state.frame===run.controls);
  plate.hidden=!show;
  $('cell'+i).dataset.ended=String(past);
  if(!show)return;
  plate.dataset.kind=held?'complete':'stop';
  $('end-title'+i).textContent=(held?'Run complete at F':'Run ended at F')+run.controls;
  $('end-pose'+i).textContent='· last recorded pose.';
  $('end-body'+i).textContent=held?'Stack recorded at F'+run.first_success+', held through retreat.'
    :(run.first_success===null?'':'Stack recorded at F'+run.first_success+'. ')+'Later behavior unknown.';
  $('result'+i).parentElement.hidden=true;
}

function drawTrace(){
  drawTraceOn($('trace'));
  if(document.fullscreenElement===box)drawTraceOn($('fs-trace'));
}

// One distance plot for both lanes, then a phase row for each lane with a thin grip bar under it.
// A lane has nothing drawn after its last recorded frame.
function drawTraceOn(canvas){
  const pair=state.pair;
  if(!pair||!canvas)return;
  const W=canvas.clientWidth,H=canvas.clientHeight;
  if(!W||!H)return;
  const dpr=Math.min(2,devicePixelRatio);
  if(canvas.width!==Math.round(W*dpr)||canvas.height!==Math.round(H*dpr)){
    canvas.width=Math.round(W*dpr);canvas.height=Math.round(H*dpr);
  }
  const ctx=canvas.getContext('2d');
  ctx.setTransform(dpr,0,0,dpr,0,0);
  ctx.clearRect(0,0,W,H);
  const max=Math.max(1,Number(timeline.max));
  const full=canvas.id==='fs-trace',small=compact.matches,pad=full?0:tracePad();
  const X=f=>pad+(W-2*pad)*f/max;
  const rowH=full?9:small?21:24,gripH=full?0:4,laneGap=full?3:6,axis=full?0:22;
  const rows=2*(rowH+gripH+(gripH?2:0))+laneGap;
  const top=full?5:16,bottom=H-axis-rows-(full?6:12);
  const Y=d=>bottom-(bottom-top)*Math.min(d,TRACE_CLIP_MM)/TRACE_CLIP_MM;
  const face=(size,weight=400)=>`${weight} ${size}px "Source Sans 3", sans-serif`;
  const quiet='#b9c5ca',ground='#1f2b31';
  ctx.textBaseline='middle';
  ctx.textAlign='left';
  // Scale. The labels sit just above their lines, at the left edge where the first samples are off the scale.
  for(const value of [TRACE_CLIP_MM,TRACE_CLIP_MM/2,0]){
    ctx.fillStyle='rgb(255 255 255 / .13)';
    ctx.fillRect(pad,Math.round(Y(value)),W-2*pad,1);
    if(full){
      ctx.fillStyle=quiet;ctx.font=face(12);
      if(value!==TRACE_CLIP_MM/2)ctx.fillText(value?value+' mm':'0',4,Y(value)+(value?10:-7));
      continue;
    }
    ctx.fillStyle=quiet;ctx.font=face(13);
    ctx.fillText(value===TRACE_CLIP_MM?value+' mm or more':value+(value?' mm':''),pad+14,Y(value)-8);
  }
  // Recorded events, behind the measured lines.
  if(state.cues)for(const {frame,kind} of state.flags){
    ctx.globalAlpha=kindColor[kind]?.7:.32;ctx.fillStyle=kindColor[kind]??'#f4f6f6';
    ctx.fillRect(Math.round(X(frame)),0,1,H-axis);
    ctx.globalAlpha=1;
  }
  // B first, so A stays visible where both lanes recorded the same values.
  ctx.lineJoin=ctx.lineCap='round';
  for(const i of [1,0]){
    const samples=state.traceSamples[i];
    ctx.strokeStyle=laneColor[i];
    for(const clipped of [true,false]){
      ctx.setLineDash(clipped?[.1,6]:[]);ctx.lineWidth=clipped?2:2.5;
      ctx.beginPath();
      let open=false;
      for(let f=1;f<samples.length;f++){
        const d=samples[f]?.distance??null,d0=samples[f-1]?.distance??null;
        if(d===null||d0===null||(d>=TRACE_CLIP_MM&&d0>=TRACE_CLIP_MM)!==clipped){open=false;continue;}
        if(!open)ctx.moveTo(X(f-1),Y(d0));
        open=true;
        ctx.lineTo(X(f),Y(d));
      }
      ctx.stroke();
    }
    ctx.setLineDash([]);
    const run=pair.runs[i],last=samples[run.controls]?.distance??null;
    if(run.first_success===null&&last!==null){
      ctx.fillStyle=laneColor[i];
      ctx.beginPath();ctx.arc(X(run.controls),Y(last),full?3:5.5,0,Math.PI*2);ctx.fill();
    }
  }
  // The playhead passes behind the row labels, so they stay readable at every frame.
  const px=X(state.frame),y0=H-axis-rows,labels=[];
  for(const [i,run] of pair.runs.entries()){
    const y=y0+i*(rowH+gripH+(gripH?2:0)+laneGap),end=X(run.controls),lane=i?'B':'A';
    const fault=eventApplied(run)?run.attempt.frame:null;
    const stages=run.stage_events.filter(event=>event.frame<run.controls);
    for(const [k,event] of stages.entries()){
      const from=X(event.frame),to=X(Math.min(stages[k+1]?.frame??run.controls,run.controls));
      if(to<=from)continue;
      const recovery=event.stage.startsWith('recovery');
      ctx.fillStyle=i&&!recovery?'#53748a':laneColor[i];
      ctx.fillRect(from,y,Math.max(1,to-from-(k<stages.length-1?1.5:0)),rowH);
      if(full)continue;
      const ink=i&&!recovery?'#f4f6f6':'#12181b';
      let x=from+7;
      if(!k){labels.push([lane,x,y,ink,750]);x+=20;}
      const label=stripNames[event.stage]??event.stage;
      ctx.font=face(small?13:14);
      const limit=fault!==null&&fault>=event.frame&&X(fault)<to?X(fault):to;
      if(x+ctx.measureText(label).width+5<limit)labels.push([label,x,y,ink,400]);
    }
    if(run.controls<max&&!full){
      ctx.font=face(small?13:14);
      const verb=run.first_success===null?' stopped':' finished';
      const note=[`${lane}${verb} at F${run.controls}. Nothing was recorded after this.`,'No record after F'+run.controls]
        .find(text=>end+12+ctx.measureText(text).width<X(max));
      if(note)labels.push([note,end+12,y,quiet,400,ground]);
    }
    if(gripH){
      const samples=state.traceSamples[i],g=y+rowH+2;
      for(let from=0,f=1;f<=samples.length;f++){
        const flag=samples[from]?.grasp??null;
        if(f<samples.length&&(samples[f]?.grasp??null)===flag)continue;
        const x=X(Math.max(from-.5,0)),to=X(Math.min(f-.5,run.controls));
        ctx.fillStyle=laneColor[i];
        // A filled bar marks true, a gap false, and dots an unavailable sample.
        if(flag===true)ctx.fillRect(x,g,Math.max(.5,to-x),gripH);
        else if(flag===null)for(let dot=x;dot<to;dot+=5)ctx.fillRect(dot,g+1,2,2);
        from=f;
      }
    }
    if(fault!==null){
      ctx.fillStyle='#e5483c';
      const width=Math.max(4,run.condition==='jaw_fault'?X(1)-X(0):0); // The jaw fault lasts one control.
      ctx.fillRect(X(fault+1)-width,y,width,rowH);
    }
  }
  if(!full){
    ctx.fillStyle=quiet;ctx.font=face(13);
    const step=(W-2*pad)/(max/20)<38?40:20;
    for(let f=0;f<=max;f+=step){
      ctx.textAlign=f?X(f)+14>W?'right':'center':'left';
      ctx.fillText(f/20+' s',Math.min(X(f),W-4),H-axis/2+2);
    }
    ctx.textAlign='left';
  }
  ctx.fillStyle='#fff';
  ctx.fillRect(px-1,0,2,H-axis);
  for(const [text,x,y,ink,weight,back] of labels){
    ctx.font=face(small?13:14,weight);
    if(back){ctx.fillStyle=back;ctx.fillRect(x-3,y,ctx.measureText(text).width+6,rowH);}
    ctx.fillStyle=ink;ctx.fillText(text,x,y+rowH/2+.5);
  }
}

// One mark on the clock for each frame that the step buttons visit.
const markOrder=['disturbance','stop','outcome','recovery','decision','detection','context'];
function markFor(frame){
  const events=state.viewEvents.filter(event=>event.frame===frame);
  const event=events.toSorted((a,b)=>markOrder.indexOf(a.kind)-markOrder.indexOf(b.kind))[0];
  return {frame,kind:event.kind,label:event.label.replace(/^Both · /,'').replace(' · ',' ').replace(/ \w/,text=>text.toLowerCase()),
    full:events.map(item=>item.label).join(', ')};
}

function buildFlags(){
  const rail=$('events'),last=Number(timeline.max);
  state.flags=state.moments.filter(({frame})=>frame>0&&frame<last).map(({frame})=>markFor(frame));
  rail.replaceChildren(...state.flags.map(({frame,kind,label,full})=>{
    const button=document.createElement('button'),name=document.createElement('span'),at=document.createElement('small');
    button.type='button';
    button.dataset.frame=frame;
    button.dataset.kind=kind;
    button.setAttribute('aria-label',`F${frame}, ${full}`);
    button.style.setProperty('--at',frame/last);
    name.textContent=label;at.textContent='F'+frame;
    button.append(name,at);
    button.onclick=()=>{pause();setFrame(frame);};
    return button;
  }));
  placeFlags();
}

// Labels sit beside their line without crossing another one. When there is no room, the most important labels stay.
function placeFlags(){
  const buttons=[...$('events').children],W=$('events').clientWidth;
  if(!W||!buttons.length)return;
  const pad=tracePad(),X=frame=>pad+(W-2*pad)*frame/Number(timeline.max);
  for(const button of buttons)button.dataset.side='right';
  const items=state.flags.map(({frame,kind},index)=>({x:X(frame),width:buttons[index].offsetWidth,worth:10-markOrder.indexOf(kind)}));
  let best=[-1,[]];
  const search=(index,free,score,sides)=>{
    if(index===items.length){if(score>best[0])best=[score,sides];return;}
    const {x,width,worth}=items[index],next=items[index+1]?.x??W-8;
    if(x>=free&&x+width<=next)search(index+1,x+width,score+worth+.1,[...sides,'right']);
    if(x-width>=free)search(index+1,x,score+worth,[...sides,'left']);
    search(index+1,Math.max(free,x),score,[...sides,'none']);
  };
  search(0,0,0,[]);
  buttons.forEach((button,index)=>{button.dataset.side=best[1][index];});
}

function setMode(mode){
  $('lab').dataset.mode=mode;
  $('mode-replay').setAttribute('aria-pressed',String(mode==='replay'));
  $('mode-design').setAttribute('aria-pressed',String(mode==='design'));
  const skip=$('skip');
  skip.href=mode==='design'?'#setup-title':'#play';
  skip.textContent=mode==='design'?'Skip to experiment setup':'Skip to playback';
}

function replayPlacement(pair){
  return pair?.comparison==='workspace'?pair.runs[Number($('seed-lane').value)]?.source_cm:pair?.source_cm;
}

function updateGhost(){
  const ghost=$('map-ghost');
  const xy=replayPlacement(state.pair??state.lastPair);
  ghost.hidden=!xy||!state.display;
  if(!ghost.hidden)mapCube(ghost,...xy);
}

function enterDesign(){
  if(state.working)return;
  if(state.replayEnabled){
    releaseReplay();
    history.replaceState(null,'','?setup=1');
  }else setMode('design');
  $('setup-title').scrollIntoView({block:'nearest'});
}

function setStep(id,value,text){
  const item=$(id);
  item.dataset.state=value;
  item.querySelector('.step-state').textContent={pass:'Passed',fail:'Failed',open:'Open',locked:'Locked',na:'Unavailable'}[value];
  if(text!==undefined)item.querySelector('p').textContent=text;
}

function drawSoon(){
  if(!state.redraw&&state.bench)state.redraw=requestAnimationFrame(()=>{
    state.redraw=0;
    if(!state.bench||!state.pair)return;
    drawBench();
    const resolution=state.bench.metrics().buffer;
    if(resolution){
      const text=resolution.join(' × ');
      $('render-resolution').textContent=text+' render buffer';
      $('fs-resolution').textContent=text;
    }
    $('stamp').dataset.rendered=String(state.frame);
  });
}

function drawBench(){
  state.bench.draw(state.pair,state.frame,state.detail,state.paths,state.quality,document.fullscreenElement===box,state.cues);
}

function detailMode(detail){
  state.detail=detail;
  $('detail').setAttribute('aria-pressed',String(detail));
  $('fs-detail').setAttribute('aria-pressed',String(detail));
  drawSoon();
}

function phase(run,index){
  const local=`F${Math.min(index,run.controls)}`;
  if(index>=run.controls&&run.first_success===null)return `${local} · Stopped${index>run.controls?' · held frame':''}`;
  if(index>run.controls)return `${local} · Final recorded pose`;
  if(index===run.first_success)return `${local} · Native stack`;
  const step=run.stage_events.findLast(event=>index>=event.frame);
  return `${local} · ${names[step?.stage]??'Initial state'}`;
}

function eventApplied(run){return Boolean(run.attempt?.applied_substeps||run.attempt?.applied_controls);}
function eventLabel(run){return run.condition==='jaw_fault'?'Gripper fault':run.condition==='source_push'?'Source push':'Held tug';}
function graspLoss(run){
  if(run.condition!=='jaw_fault'||!eventApplied(run))return -1;
  const start=run.attempt.frame+1,end=run.first_success??run.frames.length;
  return run.frames.findIndex((f,i)=>i>=start&&i<end&&f.native?.is_cubeA_grasped===false);
}

function heldThroughRetreat(run,ineligible){
  const terminal=run.terminal_reason==='success_retreat_observed'||
    (ineligible&&run.terminal_reason==='jaw_fault_not_delivered:success_retreat_observed');
  return terminal&&run.stack_after_retreat&&run.controls-run.first_success===8;
}

function showResult(run,index){
  const result=$('result'+index);
  const ended=state.frame>=run.controls;
  const stacked=run.first_success!==null&&state.frame>=run.first_success;
  result.parentElement.hidden=!ended&&!stacked;
  if(result.parentElement.hidden)return;
  const fullRetreat=ended&&stacked&&heldThroughRetreat(run,state.ineligible.has(state.pair.id));
  result.textContent=stacked
    ? `Stack F${run.first_success} · ${ended?(fullRetreat?'held through retreat':'retreat incomplete'):'retreat in progress'}`
    : `Stop F${run.controls} · ${run.terminal_reason==='geometric_hold_lost'?'hold geometry':run.terminal_reason.replaceAll('_',' ')}`;
  result.className=stacked&&(!ended||fullRetreat)?'ok':'warn';
}

function nextViewEvent(){
  return state.viewEvents.find(event=>event.frame>state.frame);
}

function previousMoment(){
  return state.moments?.findLast(event=>event.frame<state.frame);
}

function nextMoment(){
  return state.moments?.find(event=>event.frame>state.frame);
}

// A spent step button keeps keyboard focus, so it is marked unavailable instead of disabled.
function offerNext(button,next){
  button.disabled=!state.bench;
  button.setAttribute('aria-disabled',String(!next));
}

function updateMoment(){
  const current=state.moments.findLast(event=>event.frame<=state.frame);
  $('event-at').textContent='F'+current.frame+', '+(current.frame/20).toFixed(2)+' s';
  $('event-name').textContent=current.title;
  $('event-detail').textContent=current.text;
  $('moment-readout').dataset.kind=current.kind;
  showFacts(current);
  offerNext($('prev-key-event'),previousMoment());
  offerNext($('next-key-event'),nextMoment());
  const detail=$('moment-evidence');
  if(detail.open){
    const records=state.pair.runs.map((run,i)=>{
      const lane=i?'B':'A';
      const data=sample(run,state.frame);
      if(!data)return lane+' ended at F'+run.controls+' and has no sample at this playhead.';
      return lane+' · cube centre to tool centre point (TCP) '+gapText(data.distance)+' · gap between fingers '+gapText(data.jawGap)
        +' · simulator grip flag '+flagText(data.grasp)+'.';
    });
    $('measured-moment').textContent=$('run-identity').textContent+' · F'+state.frame+' · '+records.join(' ')+
      ' The grip flag reports the simulator’s grasp check. The position rule is checked separately.';
  }
  $('fs-note').textContent=(state.ineligible.has(state.pair.id)?'Fault not applied · ':'')+'F'+current.frame+' · '+current.title;
}

// What the recording shows when a run stops on the hold rule. Every number comes from the samples at that frame.
function stopFacts(run,lane){
  const last=sample(run,run.controls),before=sample(run,run.controls-1);
  if(run.terminal_reason!=='geometric_hold_lost'||!last)return [];
  const facts=[],both=lane.length>1,where=(both?'lanes ':'lane ')+lane;
  if(last.grasp!==null)facts.push(last.grasp&&before?.grasp===false
    ?['The grip flag returns to true.','The jaws closed again and the simulator reports a grasp in '+where+'.']
    :['The grip flag reads '+last.grasp+'.','This is the simulator’s own grasp check in '+where+'.']);
  if(last.drop>.5)facts.push(['The cube is still slipping.','It dropped '+(before?.drop>.5?'another ':'')+last.drop.toFixed(2)
    +' mm in this one step. Its centre is '+gapText(last.distance)+' from the tool centre point (TCP).']);
  facts.push(['The hold rule ends the run.','Recorded reason: '+run.terminal_reason+', after '+run.controls+' controls.']);
  facts.push(['What '+lane+' would do next is unknown.',(both?'They have':'It has')+' no later frames, so this page cannot say whether '+(both?'they':'it')+' would fail or succeed.']);
  return facts;
}

function showFacts(moment){
  const stops=state.pair.runs.flatMap((run,i)=>run.first_success===null&&run.controls===moment.frame?[{run,lane:i?'B':'A'}]:[]);
  const facts=stops.length?stopFacts(stops[0].run,stops.map(stop=>stop.lane).join(' and ')):[];
  $('facts').hidden=!facts.length;
  if($('facts').hidden||$('moment-facts').dataset.key===state.pair.id)return;
  $('moment-facts').dataset.key=state.pair.id;
  $('facts-title').textContent='What is known at F'+moment.frame+' · '+facts.length+' facts';
  $('moment-facts').replaceChildren(...facts.map(([title,text])=>{
    const item=document.createElement('li'),name=document.createElement('strong');
    name.textContent=title;
    item.append(name,' '+text);
    return item;
  }));
}

function setFrame(frame){
  state.frame=Math.min(Number(timeline.max),Math.max(0,frame));
  timeline.value=state.frame;
  offerNext($('fs-event'),nextViewEvent());
  $('fs-timeline').value=state.frame;
  const spokenTime=(state.frame/20).toFixed(2)+' seconds, native frame '+state.frame+'; '+state.pair.runs
    .map((run,i)=>(i?'B ':'A ')+phase(run,state.frame)+', '+probe(run,state.frame)).join('; ');
  timeline.setAttribute('aria-valuetext',spokenTime);
  $('fs-timeline').setAttribute('aria-valuetext',spokenTime);
  const seconds=(state.frame/20).toFixed(2)+' s',place=document.createElement('small');
  place.textContent=`F${state.frame} of ${timeline.max}`;
  $('time').replaceChildren(seconds,' ',place);
  $('fs-time').textContent=`F${String(state.frame).padStart(3,'0')} · ${seconds}`;
  $('stamp').textContent=`${state.pair.id.toUpperCase()} · F${String(state.frame).padStart(3,'0')}`;
  for(const [i,run] of state.pair.runs.entries()){
    $('phase'+i).textContent=phase(run,state.frame);
    const cue=$('cue'+i);
    const at=run.attempt?.frame+1;
    cue.hidden=!(state.cues&&eventApplied(run)&&state.frame>=at&&state.frame<=Math.min(at+9,run.controls));
    cue.textContent=cue.hidden?'':`Applied F${at} · ${treatmentDetail(run)}`;
    showSample(run,i);
    showResult(run,i);
    endPlate(run,i);
  }
  const latest=state.viewEvents.findLast(event=>event.frame<=state.frame)?.frame;
  for(const rail of [$('events'),$('timings')])
    for(const button of rail.children)
      button.setAttribute('aria-current',String(Number(button.dataset.frame)===latest));
  drawTrace();
  updateMoment();
  if(!state.playing)setPlayLabel();
  drawSoon();
}

function setPlayLabel(){
  const label=state.frame===state.gripLoss&&$('pause-at-fault').checked?'Continue':'Play';
  $('play').textContent=label;
  $('fs-play').textContent=label;
  $('lab').dataset.playing=String(Boolean(state.playing));
}

function pause(){
  cancelAnimationFrame(state.playing);
  state.playing=0;
  setPlayLabel();
}

function play(){
  if(state.working||!state.bench||!state.pair)return;
  if(state.playing)return pause();
  const max=Number(timeline.max);
  if(state.frame===max)setFrame(0);
  const initial=state.frame;
  let start;
  let previous;
  $('play').textContent='Pause';
  $('fs-play').textContent='Pause';
  $('lab').dataset.playing='true';
  const tick=now=>{
    start??=now;
    if(previous!==undefined){
      state.ticks.push(now-previous);
      if(state.ticks.length>500)state.ticks.shift();
    }
    previous=now;
    const stop=$('pause-at-fault').checked&&state.gripLoss>state.frame?state.gripLoss:max;
    const frame=Math.min(stop,initial+Math.floor((now-start)*state.speed/50));
    state.skipped+=Math.max(0,frame-state.frame-1);
    if(frame!==state.frame)setFrame(frame);
    if(frame>=stop)pause();
    else state.playing=requestAnimationFrame(tick);
  };
  state.playing=requestAnimationFrame(tick);
}

function disposeBench(){
  pause();
  cancelAnimationFrame(state.redraw);
  state.redraw=0;
  const bench=state.bench;
  state.bench=null;
  if(!bench)return;
  bench.dispose();
  const previous=$('stage');
  const next=previous.cloneNode(false);
  next.removeAttribute('width');
  next.removeAttribute('height');
  previous.replaceWith(next);
}

function setReplayControls(){
  for(const id of ['play','restart','timeline','detail','paths','evidence','fullscreen','quality','speed','fs-speed'])$(id).disabled=!state.bench;
  $('events').inert=!state.bench;
  offerNext($('prev-key-event'),previousMoment());
  offerNext($('next-key-event'),nextMoment());
  offerNext($('fs-event'),nextViewEvent());
}

async function ensureBench(){
  if(!state.replayEnabled||state.bench||state.retired||document.hidden)return;
  if(state.mount){await state.mount;return;}
  const canvas=$('stage');
  canvas.addEventListener('webglcontextlost',()=>{
    if(state.working||!state.bench)return;
    pause();
    $('replay-status').textContent='The 3D context stopped. Reload the lab to restore playback.';
  },{once:true});
  state.mount=import('/bench-scene.mjs').then(({createBench})=>createBench(canvas,box,state.setup.panda_rig));
  try{
    const bench=await state.mount;
    state.bench=bench;
    if(state.retired||document.hidden)disposeBench();
  } catch(cause){
    throw new Error(/WebGL/.test(cause.message)
      ?'The 3D view could not start. Turn on hardware acceleration or try another browser.'
      :'The 3D scene files could not load. Reload the page to try again.',{cause});
  } finally {state.mount=null;}
}

function addEvent(rail,{label,frame,kind}){
  const button=document.createElement('button');
  button.type='button';
  button.dataset.frame=frame;
  button.dataset.kind=kind;
  const at=document.createElement('span'),lane=document.createElement('span'),text=document.createElement('span');
  const [,who,title]=/^(A|B|Both) · (.+)$/.exec(label)??[null,'',label];
  at.className='ev-frame';at.textContent='F'+frame;
  lane.className='ev-lane';lane.textContent=who;
  text.textContent=title;
  button.append(at,' ',lane,' ',text);
  button.onclick=()=>{pause();setFrame(frame);};
  rail.append(button);
}

// kind: disturbance, detection, decision, recovery, outcome, stop or context. who: the lane(s) the event belongs to on the trace.
function eventsFor(pair){
  const slots=[];
  const ineligible=state.ineligible.has(pair.id);
  const add=(label,frame,note,lane='',kind='context',who=lane)=>{
    const match=lane&&slots.find(item=>item.label===label&&item.frame===frame&&item.lane);
    if(match){
      match.lane='Both';
      match.who='Both';
      if(match.note!==note)match.note+=' '+note;
    }else slots.push({label,frame,note,lane,kind,who});
  };
  const action=(run,stage)=>run.stage_events.find(event=>event.stage===stage)?.frame;
  add('Start',0,'Both views share the native control clock.');
  if(ineligible)add('Fault eligibility check',pair.match.through_control,
    'The registered jaw fault was ineligible at this control. The nominal jaw command stayed in effect.','','decision','Both');
  for(const [i,run] of pair.runs.entries()){
    const lane=i?'B':'A';
    if(eventApplied(run))add(eventLabel(run),run.attempt.frame+1,treatmentDetail(run)+'.',lane,'disturbance');
    const grasp=action(run,'grasp');
    if(grasp!==undefined)add('Grasp',grasp,'Fingers start closing around the source.',lane);
    const loss=graspLoss(run);
    if(loss>=0){
      add('Grip lost',loss,'The simulator’s grip flag switches to false. Inspect the cube and jaw positions in close-up.',lane,'detection');
      const regained=run.frames.findIndex((frame,index)=>index>loss&&index<=run.controls&&frame.native?.is_cubeA_grasped===true);
      if(regained>=0)add('Grip flag returns',regained,
        'The simulator reports a grasp again. The rule for the cube’s position under the jaws is checked separately.',lane,'context');
    }
    if(run.event){
      const offset=run.event.geometry?.offset_error_m;
      const geometry=Number.isFinite(offset)?` The cube had shifted ${(1000*offset).toFixed(1)} mm in the grip.`:'';
      add(`${lane} · Withdraw`,run.event.start,`${lane} opens the jaws and withdraws vertically after measured slip.${geometry}`,'','decision',lane);
      if(run.event.reapproach!==undefined)add(`${lane} · Reapproach`,run.event.reapproach,`${lane} found a stable, reachable source and starts a new approach.`,'','recovery',lane);
      const grip=action(run,'recovery_grasp');
      if(grip!==undefined)add(`${lane} · Regrasp`,grip,`${lane} starts closing the jaws on the settled cube.`,'','recovery',lane);
      if(run.event.resumed_transport!==undefined)add(`${lane} · Resume`,run.event.resumed_transport,
        `${lane} completed the regrasp and lift and resumed ordinary transport.`,'','recovery',lane);
    }
    const release=action(run,'release');
    if(release!==undefined)add('Release',release,'The jaws are commanded to open. Stack is checked separately.',lane);
    if(run.first_success!==null)add('Stack',run.first_success,'ManiSkill records stack success. Watch the retreat to check that the cube stays stacked.',lane,'outcome');
    else add(`${lane} · Stop`,run.controls,`${lane} stops at F${run.controls}. ${stopDetail(run)}`,'','stop',lane);
  }
  const held=pair.runs.filter(run=>heldThroughRetreat(run,ineligible)).length;
  add('End',Math.max(...pair.runs.map(run=>run.controls)),held
    ? `${held===2?'Both stacks held':'The successful stack held'} through the recorded retreat.`
    : 'End of the shared replay. A lane may have finished earlier.','',held?'outcome':'context');
  state.viewEvents=slots.sort((a,b)=>a.frame-b.frame)
    .map(event=>event.lane?{...event,label:`${event.lane} · ${event.label}`,note:`${event.lane} · ${event.note}`}:event);
  state.moments=a3Recordings.has(pair.id)?a3Moments:
    [...Map.groupBy(state.viewEvents,event=>event.frame)].flatMap(([frame,events])=>{
      const key=events.filter(e=>e.kind!=='context'||e.label==='Start'||e.label==='End');
      if(!key.length)return [];
      return [{
        frame,kind:key[0].kind,title:key.map(e=>e.label).join(' / '),
        text:frame===0?comparisonQuestion(pair,ineligible):key.map(e=>e.note).join(' ')
      }];
    });
  const losses=pair.runs.map(graspLoss).filter(frame=>frame>=0);
  state.gripLoss=losses.length?Math.min(...losses):-1;
  $('fault-option').hidden=state.gripLoss<0;
  $('timings').replaceChildren();
  for(const event of state.viewEvents)addEvent($('timings'),event);
  buildFlags();
}

function treatmentDetail(run){
  if(run.condition==='jaw_fault')return '50 ms jaw-open override';
  if(run.condition==='held_tug')return '32 N downward load for 20 ms';
  return 'One 10 ms grounded impulse';
}

function stopDetail(run){
  if(run.terminal_reason==='geometric_hold_lost')
    return 'The cube slipped outside the expected holding position under the jaws.';
  return `Native stop reason: ${run.terminal_reason.replaceAll('_',' ')}.`;
}

// The earlier rule needed the cube 20 mm below the tool centre point (TCP), or lower than 85 mm. See native/recovery.py.
function earlierRule(run){
  const last=run.frames[run.controls];
  const gap=(1000*(last.tcp[2]-last.source[2])).toFixed(1);
  return `The earlier rule needed the cube to be 20 mm below the tool centre point (TCP). The cube was ${gap} mm below when the run stopped at F${run.controls}, so no regrasp started.`;
}

function question(pair){
  if(pair.comparison==='workspace')return ['Placement comparison','How does the starting position change the motion?'];
  if(isEarlierVariant(pair))return ['Earlier recovery variant','Did the earlier regrasp rule respond to the jaw fault?'];
  if(isMethods(pair))return ['Recovery-method comparison',pair.experiment==='clean'
    ?'Does enabling regrasp change a clean run?':'Can a guarded regrasp recover from the same jaw fault?'];
  return ['Condition comparison',({jaw_fault:'What happens if the jaws open during transport?',
    source_push:'Can the same controller pick up a cube that slides?',
    held_tug:'Can the gripper keep hold through a downward tug?',
    clean:'Does the same setup repeat?'})[pair.experiment]??'How did the two recorded runs differ?'];
}

function explain(pair){
  if(!pair.technical_valid)return 'This run did not pass the matching or treatment checks. Inspect its saved telemetry before comparing outcomes.';
  if(pair.comparison==='workspace')return 'Both lanes use the same nominal controller. These are distinct tested placements, shown on one clock.';
  if(isMethods(pair)){
    const event=pair.runs[1].event;
    if(isEarlierVariant(pair)&&!event)return 'Same start and jaw override in both lanes. B used an earlier regrasp variant. '+earlierRule(pair.runs[1]);
    if(pair.experiment==='clean')return 'Both lanes ran clean. Only the availability of guarded regrasp differs.';
    return event
      ? 'Same start and jaw override in both lanes. The clock marks the recorded recovery decisions.'
      : 'Same start and actuator fault in both lanes. This recording contains no guarded withdrawal.';
  }
  if(pair.experiment==='jaw_fault')return 'Both lanes use the nominal controller. B received the 50 ms actuator override. The hold guard stops B if the cube slips outside the expected hold.';
  return 'Both lanes use the same nominal controller. '+(conditionNotes[pair.experiment]??conditionNotes.held_tug);
}

function showIdentity(pair,ineligible){
  const start=pair.comparison!=='workspace'&&pair.source_cm?coords(...pair.source_cm):pair.runs.map((run,i)=>`${i?'B':'A'} ${coords(...run.source_cm)}`).join(' / ');
  const origin=ineligible?'Fault was not applied':pair.id.startsWith('live-')&&(isMethods(pair)||pair.id===state.generatedId)
    ?'Completed native run':'Saved recording';
  const through=pair.match?.through_control;
  // Clean pairs repeat one trajectory. The page compares the recorded frames before it says so.
  const matched=pair.comparison==='workspace'?'different starting positions'
    :Number.isInteger(through)?'matched through control '+through
    :JSON.stringify(pair.runs[0].frames)===JSON.stringify(pair.runs[1].frames)?'every recorded frame matches':'matched start';
  const parts=[origin,pair.id,start,pair.surface+' cubes','seed '+pair.seed,'20 Hz',
    ...pair.runs.map((run,i)=>(i?'B ':'A ')+run.controls+' controls'),
    matched+(pair.technical_valid?' · technical check passed':' · technical check not passed')];
  const strip=$('run-identity');
  strip.replaceChildren(...parts.flatMap((part,i)=>{
    const item=document.createElement('span');
    item.textContent=part;
    item.className=i===1?'run-id':i===2?'run-start':i===parts.length-1?(pair.technical_valid?'run-check':'run-check warn'):'';
    return i?[' ',item]:[item];
  }));
  strip.hidden=false;
}

async function select(id,verifiedPair){
  if(state.working&&!verifiedPair)return;
  pause();
  const pending=state.selection=Symbol();
  state.selecting=true;
  placement();
  let pair;
  try {
    const payload=verifiedPair??await load(dataEndpoint(id));
    if(state.ineligible.has(id)){
      const [x,y]=payload.source_cm??[];
      const mode=payload.comparison==='recovery_methods'?'methods':'conditions';
      pair=assertProtocolIneligible(payload,id,{x,y,mode,experiment:payload.experiment});
    }else pair=assertIdentity(payload,id);
    if(state.selection!==pending)return;
    $('compare').hidden=false;
    await ensureBench();
    if(state.selection!==pending)return;
  } finally {
    if(state.selection===pending){
      state.selecting=false;
      placement();
    }
  }
  state.pair=pair;
  state.traceSamples=pair.runs.map(run=>run.frames.slice(0,run.controls+1).map((_,frame)=>sample(run,frame)));
  setMode('replay');
  if(state.bench){
    $('frozen-view').hidden=true;
    $('frozen-view').removeAttribute('src');
    $('suspended').hidden=true;
  }
  if(![...archive.options].some(option=>option.value===id))
    addArchive({id,category:state.ineligible.has(id)?'ineligible':pair.experiment,label:`Session · ${conditionTitle(pair.experiment)}`});
  archive.value=id;
  const selected=archive.selectedOptions[0];
  if($('case-family').value!=='all'&&selected?.dataset.category!==$('case-family').value){
    $('case-family').value=selected?.dataset.category??'all';
    filterArchive();
  }
  $('replay-status').textContent='';
  timeline.max=Math.max(...pair.runs.map(run=>run.controls));
  $('fs-timeline').max=timeline.max;
  delete $('moment-facts').dataset.key;
  const ineligible=state.ineligible.has(id);
  const placementCase=pair.comparison==='workspace';
  const laneSelector=$('seed-lane');
  laneSelector.replaceChildren();
  for(const [index,run] of pair.runs.entries()){
    if(!run.source_cm)continue;
    const option=document.createElement('option');
    option.value=index;
    option.textContent=(index?'B ':'A ')+coords(...run.source_cm);
    laneSelector.append(option);
  }
  $('seed-lane-label').hidden=!placementCase||!canDesign();
  $('seed-design').hidden=!canDesign();
  $('seed-design').disabled=!pair.source_cm&&!laneSelector.options.length;
  $('seed-design').textContent=placementCase?'Use this starting position in Design':ineligible?'Use this position for a clean run':'Use this example in Design';
  const titles=ineligible?(isMethods(pair)?['Standard controller','Guarded regrasp available']:['Standard controller · clean','Standard controller · no override']):namesFor(pair);
  for(const [i,title] of titles.entries())$('lane'+i).textContent=`${i?'B':'A'} · ${title}`;
  $('explanation').textContent=ineligible
    ?'The native runs finished and the stacks held through retreat. Neither lane received the requested jaw fault. This replay documents the completed execution.'
    :explain(pair);
  $('case-scope').textContent='These are individual simulation recordings from the later controller. The frozen M9 study used different recovery methods and measured completed stacks across 36 paired disturbed trials.'
    +(isEarlierVariant(pair)?' '+earlierRule(pair.runs[1])+' The guarded regrasp shown in other recordings is a later controller.'
      :pair.comparison==='recovery_methods'&&pair.experiment==='jaw_fault'&&!ineligible?' The five saved guarded-regrasp fault recordings cover three distinct cases. Two are frame-identical repeats.':'');
  const [kind,prompt]=ineligible?['Completed native execution','Jaw fault was not applied']:question(pair);
  $('comparison-kind').textContent=kind;
  const [before,after]=prompt.split('the same jaw fault');
  const stress=document.createElement('em');
  stress.textContent='the same';
  $('question').replaceChildren(...(after===undefined?[prompt]:[before,stress,' jaw fault'+after]));
  showIdentity(pair,ineligible);
  $('use-setup').disabled=!pair.source_cm;
  $('use-setup').textContent='Use replay setup';
  $('download').hidden=false;
  $('download').href=dataEndpoint(id);
  $('download').download=id+(ineligible?'-fault-not-applied.json':'-native-comparison.json');
  eventsFor(pair);
  setReplayControls();
  setViewport();
  setFrame(0);
  updateGhost();
}

const signed=value=>String(value).replace('-','−');
const coords=(x,y)=>`(${signed(x)}, ${signed(y)}) cm`;
const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms));
const pendingKey='failguard-lab-request';
function showQueued(job,managed=false){
  state.hasQueued=true;
  state.jobStage='queued';
  $('status').dataset.scope='request';
  $('queued-reference').textContent=`${job.id} · ${coords(job.config.x,job.config.y)} · ${job.config.mode==='methods'?'Matched methods':'Nominal conditions'} · ${conditionTitle(job.config.experiment)}`;
  $('queued-request').hidden=false;
  $('queued-title').textContent=managed?'Handing this request to the launcher':'Close the browser, then start the saved request';
  $('managed-progress').hidden=!managed;
  $('manual-handoff').hidden=managed;
  $('status').textContent='The request is on disk. No simulation has started.';
  $('resume-request').hidden=true;
  releaseReplay();
  $('queued-title').focus({preventScroll:true});
  $('queued-request').scrollIntoView({block:'nearest'});
}
function pendingReceipt(){
  try{
    const receipt=JSON.parse(localStorage.getItem(pendingKey)??'null');
    return receipt?.token&&receipt.config?receipt:null;
  }catch{return null;} // A damaged receipt cannot be reconnected.
}
function leaveReceipt(value){
  if(value)localStorage.setItem(pendingKey,JSON.stringify(value));
  $('resume-request').hidden=!pendingReceipt();
}
function clearReceipt(token){
  if(pendingReceipt()?.token===token)localStorage.removeItem(pendingKey);
  leaveReceipt(null);
}

function addArchive(item){
  if(item.result_kind===PROTOCOL_INELIGIBLE)state.ineligible.add(item.id);
  const option=document.createElement('option');
  option.value=item.id;
  option.dataset.category=item.category;
  option.textContent=item.label;
  archive.append(option);
  countArchive();
}

function countArchive(){
  const all=[...archive.options],shown=all.filter(option=>!option.hidden).length;
  $('archive-count').textContent='Saved recording · '+(shown===all.length?all.length+' in total':shown+' of '+all.length);
}

function canDesign(){
  return state.setup.allow_native||state.setup.allow_planning;
}

function filterArchive(){
  const category=$('case-family').value;
  for(const option of archive.options)option.hidden=category!=='all'&&option.dataset.category!==category;
  countArchive();
}

function comparisonQuestion(pair,ineligible){
  if(ineligible)return 'The requested disturbance was ineligible. Both runs completed with the original jaw command.';
  if(pair.comparison==='workspace')return 'Only the starting position changes. Both arms use the same controller.';
  if(isEarlierVariant(pair))return 'Same starting position and disturbance. B has an earlier regrasp rule. '+(pair.runs[1].event?'':'It never triggered in this recording.');
  if(isMethods(pair))return pair.experiment==='clean'
    ?'Both arms start in the same place and run clean. Only B has guarded regrasp available.'
    :'Same starting position and disturbance. Only B can try picking up the cube again.';
  return pair.experiment==='clean'
    ?'The standard controller repeats the same clean setup.'
    :'Same controller and starting position. A runs clean; the disturbance only applies to B.';
}

function showTreatment(){
  const methodMode=draftMode()==='methods';
  const key=$('condition').value;
  $('condition-note').textContent=methodMode
    ? (key==='jaw_fault'?'When eligible, both arms receive the same 50 ms jaw-open override. Only guarded regrasp differs.'
      :'Both arms run clean. Only the availability of guarded regrasp differs.')
    : conditionNotes[key];
  placement();
}
function setTreatments(preferred){
  const methodMode=draftMode()==='methods';
  $('condition').replaceChildren();
  for(const item of state.setup.experiments){
    if(methodMode&&!['jaw_fault','clean'].includes(item.id))continue;
    const option=document.createElement('option');
    option.value=item.id;
    const labels={jaw_fault:'Open the gripper while carrying',source_push:'Push the cube before pickup',held_tug:'Pull the cube down while held',clean:'No disturbance in either run'};
    option.textContent=methodMode&&item.id==='jaw_fault'?'Open both grippers while carrying':labels[item.id];
    $('condition').append(option);
  }
  const options=[...$('condition').options];
  $('condition').value=options.some(o=>o.value===preferred)?preferred:(methodMode?'jaw_fault':'source_push');
  showTreatment();
}
function useSetup(){
  const pair=state.pair??state.lastPair;
  const source=replayPlacement(pair);
  const cleanSeed=pair?.comparison==='workspace'||state.ineligible.has(pair?.id);
  const preset=source
    ?{x:source[0],y:source[1],mode:!cleanSeed&&isMethods(pair)?'methods':'conditions',experiment:cleanSeed?'clean':pair.experiment}
    :state.setup.design_default;
  if(preset)applyDraft(preset,source?'Recording copied into the draft':'A3 reference copied');
}

function applyDraft(config,notice){
  state.applyingDraft=true;
  state.draftNotice=notice;
  state.checked=null;
  state.checkError=null;
  state.draftRevision=(state.draftRevision??0)+1;
  if(!state.hasQueued&&$('status').dataset.scope==='request'&&state.jobStage!=='failed')$('status').textContent='';
  try{
    [$('x').value,$('y').value]=[config.x,config.y];
    $('mode').querySelector('[value="'+(config.mode==='methods'?'methods':'conditions')+'"]').checked=true;
    setTreatments(config.experiment);
  }finally{state.applyingDraft=false;}
  if(state.draftReady&&canDesign())saveDraft();
}

function suspendPlayback(){
  if(state.bench&&state.pair){
    drawBench();
    const image=$('frozen-view');
    image.src=$('stage').toDataURL('image/jpeg',.85);
    image.hidden=false;
  }
  disposeBench();
  $('suspended').textContent='Saved frame · rendering paused while CPU physics runs';
  $('suspended').hidden=false;
  setReplayControls();
}

async function waitForFinal(job,config,token,waitForHandoff=false){
  const expires=Date.now()+(waitForHandoff?15000:120000);
  let failures=0;
  while(Date.now()<expires){
    if(job?.token!==token||!sameConfig(job.config,config)||!/^live-[0-9a-f]{16}$/.test(job.id))
      throw new Error('Experiment integrity failure. The worker acknowledged a different request.');
    if(job.status==='failed'||job.status==='interrupted'||job.status==='not_admitted'){
      const mem=job.preflight;
      const details=job.result_kind==='resource_preflight_failed'&&Number.isFinite(mem?.used_bytes)&&Number.isFinite(mem.available_bytes)
        ?' RAM measured '+(mem.used_bytes/1e9).toFixed(2)+' GB used and '+(mem.available_bytes/1e9).toFixed(2)+
          ' GB available. Admission requires at most '+(mem.ceiling_bytes/1e9).toFixed(2)+' GB used and at least '+
          (mem.minimum_available_bytes/1e9).toFixed(2)+' GB available.':'';
      throw new Error(job.error+details+' Request '+job.id+'.');
    }
    if(job.status==='complete'||(job.status==='queued'&&!waitForHandoff))return job;
    if(job.status!=='running'&&job.status!=='queued')throw new Error('Experiment integrity failure. The run status is invalid.');
    if(job.status==='running'){
      state.jobStage='running';
      placement();
      if(job.phase)$('status').textContent=job.phase+'.';
    }
    await delay(350);
    try {
      const next=await load('/api/status/'+token);
      if(next.id!==job.id)throw new Error('Experiment integrity failure. The worker changed the run ID.');
      job=next;
      failures=0;
    } catch(error){
      if(error.disconnected&&++failures<4)continue;
      throw error;
    }
  }
  throw Object.assign(new Error('The runner has not confirmed this request yet. Use Reconnect to check its status without running it again.'),{disconnected:true});
}

async function openResult({id,token,result_kind:kind},config,detach,preferReplay=false){
  if(kind!==PROTOCOL_INELIGIBLE&&kind!==VERIFIED_COMPARISON)throw new Error('The native result has an unknown classification.');
  const ineligible=kind===PROTOCOL_INELIGIBLE;
  const payload=await load((ineligible?'/api/ineligible/':'/api/pair/')+id);
  const pair=ineligible?assertProtocolIneligible(payload,id,config):assertIdentity(payload,id,config);
  state.generatedId=id;
  state.hasQueued=false;
  state.jobStage='complete';
  state.resultKind=kind;
  $('queued-request').hidden=true;
  if(![...archive.options].some(o=>o.value===id))
    addArchive({id,result_kind:kind,label:`${ineligible?'Fault was not applied':conditionTitle(config.experiment)} · ${coords(config.x,config.y)}`});
  if(!preferReplay&&(detach()||!state.replayEnabled)){
    $('result-reference').textContent='Request '+id+' · '+coords(config.x,config.y);
    $('result-reference').hidden=false;
    $('open-latest').hidden=false;
    $('open-latest').textContent=ineligible?'Open execution without fault':'Open verified replay';
    $('open-latest').onclick=async()=>{
      await navigate(id,pair);
      if(state.pair?.id===id){
        $('open-latest').hidden=true;
        $('result-reference').hidden=true;
        clearReceipt(token);
        $('status').textContent=ineligible?'Native execution finished. The fault was not applied.':'Verified replay is open.';
      }
    };
    $('status').textContent=ineligible?'Native execution finished. The fault was not applied.':'Verified replay ready when you want to open it.';
    $('open-latest').focus({preventScroll:true});
    $('open-latest').scrollIntoView({block:'nearest'});
  }else{
    try{
      state.replayEnabled=true;
      await select(id,pair);
      if(state.pair?.id!==id)throw new Error('The verified result could not be opened.');
    }catch(error){
      releaseReplay();
      $('replay-status').textContent=error.message;
      return openResult({id,token,result_kind:kind},config,()=>true);
    }
    history.replaceState(null,'','?run='+id);
    clearReceipt(token);
    $('status').textContent=ineligible?'Native execution finished. The fault was not applied.':'Verified replay ready. Draft edits belong to the next experiment.';
  }
}

function handleRequestFailure(error,token){
  if(error.disconnected){
    state.hasQueued=true;
    $('resume-request').hidden=false;
    $('status').textContent=`${error.message} Request ${token.slice(0,8)} is available for reconnect.`;
  } else{
    clearReceipt(token);
    state.hasQueued=false;
    state.jobStage='failed';
    $('queued-request').hidden=true;
    if(error.status===428||error.status===404){
      state.checked=null;
      $('status').dataset.scope='draft';
    }
    $('status').textContent=error.status===404?'No saved receipt was found for this request. Check the draft before saving again.':error.message;
  }
  $('status').focus({preventScroll:true});
  $('status').scrollIntoView({block:'center'});
}

async function restorePlayback(){
  if(state.replayEnabled&&!state.bench&&!document.hidden){
    try{
      for(let i=0;i<300;i++){
        if(!(await load('/api/activity')).busy)break;
        if(i===299)throw new Error('The local runner is busy. Reconnect after it finishes.');
        await delay(350);
      }
      await ensureBench();
    }catch(error){
      $('replay-status').textContent=error.message;
    }
  }
  state.working=false;
  archive.disabled=false;
  $('pending').hidden=true;
  if(state.bench){
    $('frozen-view').hidden=true;
    $('frozen-view').removeAttribute('src');
    $('suspended').hidden=true;
  }else if(!document.hidden){
    $('suspended').textContent='Last verified frame · reconnect to restore playback';
  }
  setReplayControls();
  placement();
  drawSoon();
  // A recording picked while playback was coming back opens now, so the list and the loaded record agree.
  if(state.replayEnabled&&state.pair&&!document.hidden&&archive.value&&archive.value!==state.pair.id)void navigate(archive.value);
}

async function resumeRequest(preferReplay=false){
  if(state.working)return;
  const receipt=pendingReceipt();
  if(!receipt)return leaveReceipt(null);
  const {token,config}=receipt;
  state.working=true;
  placement();
  archive.disabled=true;
  $('status').dataset.scope='request';
  $('status').textContent='Checking saved request…';
  suspendPlayback();
  try{
    const job=await load('/api/status/'+token);
    const result=await waitForFinal(job,config,token);
    if(result.status==='queued'){showQueued(result);return;}
    await openResult(result,config,()=>false,preferReplay&&receipt.managed);
    $('resume-request').hidden=true;
  }catch(error){
    handleRequestFailure(error,token);
  }finally{await restorePlayback();}
}

async function checkDraft(config){
  const revision=state.draftRevision;
  const trigger=document.activeElement;
  state.working=true;
  state.checking=true;
  state.checked=null;
  state.checkError=null;
  if(state.jobStage==='failed'){
    state.jobStage=undefined;
    $('status').textContent='';
  }
  placement();
  try{
    const check=await load('/api/check',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(config)});
    if(!check.accepted||!sameConfig(config,check.config)||!check.validation)throw new Error('The setup check did not match this draft.');
    if(revision!==state.draftRevision||!sameConfig(config,setupDraft())){
      return;
    }
    state.checked={draft:JSON.stringify(config),proof:check.validation};
  }catch(error){if(revision===state.draftRevision)state.checkError=error.message;}
  finally{
    state.checking=false;
    state.working=false;
    placement();
    // The button was disabled during the check. Return keyboard focus unless the visitor moved on.
    if(['check-setup','run'].includes(trigger?.id)&&[document.body,trigger].includes(document.activeElement))trigger.focus({preventScroll:true});
  }
}

async function submit(){
  if(state.working||state.selecting||state.hasQueued||!(state.setup.allow_native||state.setup.allow_planning)||!$('setup').reportValidity())return;
  const config=Object.freeze(setupDraft());
  if(geometric(config.x,config.y)||treatmentFor(config).state==='known_ineligible')return;
  if(!state.setup.allow_native){
    await checkDraft(config);
    return;
  }
  if(state.checked?.draft!==JSON.stringify(config))return;
  const validation=state.checked.proof;
  const token=crypto.randomUUID();
  const managed=state.setup.managed_window;
  leaveReceipt({token,config,managed});
  $('resume-request').hidden=true;
  const request={detached:false};
  state.request=request;
  state.working=true;
  placement();
  archive.disabled=true;
  $('pending').hidden=false;
  $('open-latest').hidden=true;
  $('result-reference').hidden=true;
  $('detach').disabled=false;
  $('submitted').textContent=`${coords(config.x,config.y)} · ${config.mode==='methods'?'Matched methods':'Nominal conditions'} · ${conditionTitle(config.experiment)}`;
  $('status').dataset.scope='request';
  $('status').textContent='Submitting this configuration…';
  $('replay-status').textContent='';
  suspendPlayback();
  try{
    let job;
    try {
      job=await load('/api/run',{method:'POST',headers:{'Content-Type':'application/json',...(managed?managedHeaders():{})},
        body:JSON.stringify({...config,token,validation})});
    } catch(error){
      if(!error.disconnected)throw error;
      await delay(500);
      job=await load('/api/status/'+token);
    }
    if(job.status==='running'&&!request.detached)$('status').textContent='Running two guarded CPU executions in sequence.';
    if(job.status==='queued'&&managed)showQueued(job,true);
    const result=await waitForFinal(job,config,token,managed);
    if(result.status==='queued'){showQueued(result);return;}
    await openResult(result,config,()=>request.detached);
  } catch(error){
    handleRequestFailure(error,token);
  } finally {
    await restorePlayback();
  }
}

async function navigate(id,verifiedPair){
  if(state.working)return;
  const call=state.navigation=Symbol();
  state.replayEnabled=true;
  $('replay-toggle').textContent='Release replay renderer';
  try{
    await select(id,verifiedPair);
    if(call!==state.navigation)return;
    if(state.pair?.id===id)history.replaceState(null,'','?run='+id);
  }catch(error){
    if(call!==state.navigation)return;
    archive.value=state.pair?.id??'';
    $('replay-status').textContent=error.message;
  }
}

function releaseReplay(){
  disposeBench();
  state.replayEnabled=false;
  state.lastPair=state.pair??state.lastPair;
  state.pair=null;
  setMode('design');
  state.viewEvents=[];
  state.moments=[];
  state.paths=false;
  $('paths').setAttribute('aria-pressed','false');
  $('compare').hidden=true;
  $('replay-toggle').textContent='Load saved replay';
  $('question').textContent='Saved playback on request';
  $('comparison-kind').textContent='';
  $('run-identity').hidden=true;
  $('run-identity').replaceChildren();
  $('frozen-view').hidden=true;
  $('frozen-view').removeAttribute('src');
  const canCopy=Boolean(state.lastPair?.source_cm||state.lastPair?.comparison==='workspace');
  $('use-setup').disabled=!(canCopy||state.setup.design_default);
  $('use-setup').textContent=canCopy?'Use replay setup':'Use A3 reference setup';
  updateGhost();
}

async function init(){
  const [setup,catalog,workspace]=await Promise.all([load('/api/setup',{headers:managedHeaders()}),load('/api/pilot'),load('/api/workspace')]);
  state.setup=setup;
  const preparing=setup.allow_native||setup.allow_planning;
  const browserClosed=setup.execution_mode==='browser_closed';
  $('setup').dataset.recordedOnly=String(!preparing);
  $('setup-title').textContent=setup.allow_native?'Custom native experiment':setup.allow_planning?'Check an experiment setup':'Saved experiments';
  if(browserClosed&&setup.allow_native)$('run').textContent=setup.managed_window?'Run CPU comparison':'Save CPU request';
  $('setup-config').disabled=!preparing;
  $('recorded-only-note').hidden=preparing||!new URLSearchParams(location.search).has('setup');
  if(setup.allow_planning&&!setup.allow_native)$('run').textContent='Check setup';
  $('modes').hidden=!preparing;
  $('seed-design').hidden=!preparing;
  $('run').classList.toggle('primary',setup.allow_planning&&!setup.allow_native);
  $('check-setup').hidden=!setup.allow_native;
  state.workspace=workspace;
  state.screen=new Set(workspace.screen.filter(row=>row.geometric).map(row=>row.xy_cm.join(',')));
  state.display=[-18.5,18.5,-29,32];
  mapCube(target,...workspace.geometry.target_cm);
  const mapping=new ResizeObserver(drawMap);
  mapping.observe($('map'));
  setTreatments();
  $('mode').onchange=()=>setTreatments($('condition').value);
  $('condition').onchange=showTreatment;
  $('setup').addEventListener('submit',event=>event.preventDefault());
  $('run').onclick=()=>void submit();
  $('check-setup').onclick=()=>void checkDraft(setupDraft());
  $('resume-request').onclick=()=>void resumeRequest();
  $('copy-command').onclick=async()=>{
    try{
      await navigator.clipboard.writeText($('cpu-command').textContent);
      $('status').textContent='Command copied. Close the browser before running it.';
    }catch{
      $('status').textContent='Copy was unavailable. Select the command or use the saved-request launcher.';
    }
  };
  $('use-setup').onclick=useSetup;
  $('detach').onclick=()=>{
    state.request.detached=true;
    $('detach').disabled=true;
    $('status').textContent='Still running in the background. You can edit the next setup.';
    $('x').focus({preventScroll:true});
  };
  $('status').textContent=setup.allow_native?''
    :setup.allow_planning?'Setup checks and saved playback are available.':'Saved playback is available.';
  $('map').onpointerdown=event=>{$('map').setPointerCapture(event.pointerId);placeFromPointer(event);};
  $('map').onpointermove=event=>{if($('map').hasPointerCapture(event.pointerId))placeFromPointer(event);};
  for(const axis of ['x','y'])$(axis).oninput=placement;
  for(const item of catalog)addArchive(item);
  if(catalog.some(item=>item.id===a3Id))archive.value=a3Id;
  archive.onchange=()=>{if(state.replayEnabled&&archive.value)void navigate(archive.value);};
  $('case-family').onchange=()=>{
    const options=[...archive.options];
    const current=options.find(option=>option.value===state.pair?.id);
    filterArchive();
    if(current&&!current.hidden){
      archive.value=current.value;
      return;
    }
    const preferred=options.find(option=>!option.hidden);
    if(preferred){
      archive.value=preferred.value;
      if(state.replayEnabled)void navigate(preferred.value);
    }
  };
  $('seed-design').onclick=()=>{
    if(!canDesign()||state.working||state.selecting)return;
    useSetup();
    enterDesign();
    $('setup-title').focus({preventScroll:true});
  };
  $('replay-toggle').onclick=()=>{
    if(state.replayEnabled){releaseReplay();history.replaceState(null,'','?setup=1');}
    else void navigate(archive.value);
  };
  $('mode-replay').onclick=()=>{
    if(state.replayEnabled)setMode('replay');
    else void navigate(archive.value);
  };
  $('mode-design').onclick=enterDesign;
  const tracing=new ResizeObserver(()=>{drawTrace();if(state.pair)placeFlags();});
  tracing.observe($('trace-wrap'));
  // The labels are drawn on a canvas, so repaint once the page fonts arrive.
  void document.fonts.ready.then(()=>{setViewport();drawMap();if(state.pair)placeFlags();});
  const seekTrace=event=>{
    const left=$('trace').getBoundingClientRect().left+tracePad();
    const width=$('trace').clientWidth-2*tracePad();
    setFrame(Math.round(Number(timeline.max)*(event.clientX-left)/width));
  };
  $('trace').onpointerdown=event=>{if(!state.bench)return;pause();$('trace').setPointerCapture(event.pointerId);seekTrace(event);};
  $('trace').onpointermove=event=>{if($('trace').hasPointerCapture(event.pointerId))seekTrace(event);};
  for(const [id,find] of [['prev-key-event',previousMoment],['next-key-event',nextMoment]])$(id).onclick=()=>{
    const moment=find();
    if(!moment)return;
    pause();
    setFrame(moment.frame);
  };
  const openOptions=open=>{
    $('transport').dataset.open=String(open);
    $('more-controls').setAttribute('aria-expanded',String(open));
  };
  $('more-controls').onclick=()=>openOptions($('transport').dataset.open!=='true');
  $('options').onkeydown=event=>{
    if(event.key!=='Escape'||$('transport').dataset.open!=='true')return;
    openOptions(false);
    $('more-controls').focus();
  };
  // On a phone the options are a row in the playback bar and stay until More is pressed again.
  document.addEventListener('pointerdown',event=>{if(!compact.matches&&!$('options').contains(event.target))openOptions(false);});
  $('moment-evidence').ontoggle=()=>{
    if(state.pair)updateMoment();
  };
  $('play').onclick=play;
  $('fs-play').onclick=play;
  $('pause-at-fault').onchange=()=>{if(!state.playing)setPlayLabel();};
  $('fs-event').onclick=()=>{
    const next=nextViewEvent();
    if(!next)return;
    pause();
    setFrame(next.frame);
  };
  $('restart').onclick=()=>{pause();setFrame(0);};
  timeline.oninput=()=>{pause();setFrame(Number(timeline.value));};
  $('fs-timeline').oninput=()=>{pause();setFrame(Number($('fs-timeline').value));};
  $('quality').onchange=()=>{state.quality=$('quality').value;drawSoon();};
  const setSpeed=value=>{
    const active=Boolean(state.playing);
    pause();
    state.speed=Number(value);
    $('fs-speed').value=value;
    $('speed').value=value;
    if(active)play();
  };
  $('fs-speed').onchange=()=>setSpeed($('fs-speed').value);
  $('speed').onchange=()=>setSpeed($('speed').value);
  $('fullscreen').onclick=async()=>{
    $('transport-note').textContent='';
    // Some embedded browsers neither open full screen nor report a refusal.
    await Promise.race([box.requestFullscreen(),delay(1500)]).catch(()=>{});
    if(document.fullscreenElement!==box)$('transport-note').textContent='Your browser did not open full screen. Playback continues here.';
  };
  $('fs-exit').onclick=()=>{if(document.fullscreenElement)void document.exitFullscreen();};
  document.addEventListener('fullscreenchange',fullscreenChanged);
  $('detail').onclick=()=>detailMode(!state.detail);
  $('fs-detail').onclick=()=>detailMode(!state.detail);
  $('evidence').onclick=()=>{
    state.cues=!state.cues;
    $('evidence').setAttribute('aria-pressed',String(state.cues));
    $('events').hidden=!state.cues;
    setFrame(state.frame);
  };
  $('paths').onclick=()=>{
    state.paths=!state.paths;
    $('paths').setAttribute('aria-pressed',String(state.paths));
    drawSoon();
  };
  const observer=new ResizeObserver(setViewport);
  observer.observe(box);
  const visibilityChanged=()=>{
    if(document.hidden){
      disposeBench();
      return;
    }
    if(state.pair&&!state.working&&!state.selecting&&!state.bench){
      state.working=true;
      void restorePlayback();
    }
  };
  document.addEventListener('visibilitychange',visibilityChanged);
  addEventListener('pageshow',event=>{if(event.persisted)location.reload();});
  addEventListener('pagehide',()=>{
    state.retired=true;
    disposeBench();
    observer.disconnect();
    mapping.disconnect();
    tracing.disconnect();
    document.removeEventListener('fullscreenchange',fullscreenChanged);
    document.removeEventListener('visibilitychange',visibilityChanged);
  },{once:true});
  const options=new URLSearchParams(location.search);
  const requested=options.get('run');
  state.replayEnabled=(!options.has('setup')||!preparing)&&(Boolean(requested)||(!setup.allow_planning&&!browserClosed));
  if(state.replayEnabled&&(await load('/api/activity')).busy){
    $('status').textContent='Another tab is running native physics. Playback will open automatically.';
    for(let i=0;i<300;i++){
      await delay(350);
      if(!(await load('/api/activity')).busy)break;
      if(i===299)throw new Error('Physics is still active. Reload after it finishes.');
    }
    $('status').textContent='Screened workspace · one comparison at a time';
  }
  if(state.replayEnabled&&(catalog.length||requested)){
    $('replay-toggle').textContent='Release replay renderer';
    try{await select(requested||archive.value||catalog[0].id);}
    catch(error){
      // The rest of the page still works, and any entry in the list can be opened.
      archive.value='';
      playbackFailed(requested&&error.status===404
        ?new Error('No saved recording has the ID '+requested.slice(0,40)+'. Choose one from the list.'):error);
    }
  }else releaseReplay();
  // The mode switch replaces the visible renderer toggle; the toggle stays bound for the existing release path.
  $('replay-toggle').hidden=true;
  $('resume-request').hidden=!pendingReceipt();
  $('play').disabled=!state.bench;
  let restored;
  try{restored=JSON.parse(sessionStorage.getItem(draftKey));}catch{ /* The current tab can start a fresh draft. */ }
  if(!restored&&options.has('resume'))restored=pendingReceipt()?.config;
  applyDraft(restored??state.setup.design_default,restored?'Draft restored':'Check required');
  state.draftReady=true;
  if(preparing)saveDraft();
  placement();
  if(browserClosed&&setup.allow_native&&!requested){
    if(pendingReceipt())void resumeRequest(options.get('resume')==='1'&&setup.managed_window);
    else if((await load('/api/activity')).queued){
      state.hasQueued=true;
      $('status').textContent='A request is already saved. Use the browser profile that saved it, or close this browser and run OPEN_FAILGUARD.cmd -ExecuteQueued.';
      placement();
    }
  }
  window.lab={
    select,
    seek(frame,detail){pause();detailMode(detail);setFrame(frame);},
    state(){return {id:state.pair?.id,frame:state.frame,max:Number(timeline.max),
      rendered:Number($('stamp').dataset.rendered),renderer:state.bench?.gpu(),speed:state.speed};},
    sample(){return {render:state.bench?.metrics(),ticks:[...state.ticks],skipped:state.skipped};},
    resetSample(){state.ticks=[];state.skipped=0;state.bench?.resetSampling();}
  };
}

function playbackFailed(error){
  if(!state.pair){
    $('compare').hidden=true;
    $('question').textContent='This recording did not open';
  }
  $('replay-status').textContent=error.message;
}

init().catch(playbackFailed);
