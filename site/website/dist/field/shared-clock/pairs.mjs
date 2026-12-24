// The 126 cases the fixed rule failed: its recording beside the one with both new moves, on one clock.
import {FAULTS,seconds} from './recorded-choices.mjs';
import {readCase} from './arm-poses.mjs';

const $=id=>document.getElementById('pairs-'+id);
const still=matchMedia('(prefers-reduced-motion: reduce)');
const range=$('frame'),canvas=$('canvas'),picker=$('case'),start=$('start');
const NAMES={regrasp:'Regrasp',realign:'Realign',carry:'Carry',pickup:'Pick up'};
const isNew=([name])=>name==='carry'||name==='pickup';
const make=(tag,text,name)=>{const node=document.createElement(tag);if(text!==undefined)node.textContent=text;if(name)node.className=name;return node;};
const state={token:0,frame:0,close:false,item:null,pair:null,bench:null,playing:false};

const ending=run=>run.stacked?`Stacked at ${seconds(run.last)}`:run.holding?'Still holding the cube at the 10\u00a0s limit':'Not stacked by the 10\u00a0s limit';
export const sameRun=({frames})=>!frames[0]&&!frames[1];
export const groupOf=item=>item.both.stacked?item.both.moves.find(isNew)[0]:'failed';
const GROUPS=[['carry','Rescued by carry and place'],['pickup','Rescued by pick up beside the target'],['failed','Still failed']];

// One or two sentences on what was recorded. Every clause comes from the case file.
export function story(item){
  const {rule,both}=item,first=both.moves.find(isNew),text=[];
  const hit=item.fault==='shove'?'The cube was shoved away':'The gripper was forced open';
  if(rule.hit!==null)text.push(`${hit} at ${seconds(rule.hit)}, ${item.strength} strength.`);
  else if(both.hit!==null)text.push(`The planned gripper fault never struck under the fixed rule, because the policy got stuck first. With the new moves it struck at ${seconds(both.hit)}, after the ${first?NAMES[first[0]].toLowerCase():'new move'} had started.`);
  else text.push('The planned gripper fault never struck in either run.');
  if(sameRun(item))text.push('No new move changed anything here, so both recordings are the same.');
  else if(first)text.push(`The new ${first[0]==='carry'?'carry':'pickup'} move started at ${seconds(first[1])}${both.stacked?'.':', and the cube still was not stacked.'}`);
  return `Case ${item.id}. ${text.join(' ')}`;
}

function draw(){if(state.bench&&state.pair)state.bench.draw(state.pair,state.frame,state.close,false,'high',false,false);}
function show(frame){
  state.frame=Math.max(0,Math.min(state.end,frame));
  range.value=state.frame;
  range.setAttribute('aria-valuetext',seconds(state.frame));
  $('clock').style.setProperty('--frame',state.frame);
  $('now').textContent=seconds(state.frame);
  draw();
}
function label(){const over=state.frame>=state.end;start.firstChild.textContent=state.playing?'Pause':over?'Play again':'Play';}
function stop(){state.token++;state.playing=false;label();}
function play(from){
  stop();
  if(still.matches){show(state.end);label();return;}
  const token=state.token,begin=performance.now();
  state.playing=true;
  show(from);
  label();
  const tick=now=>{
    if(token!==state.token)return;
    const frame=from+Math.floor(Math.max(0,now-begin)/50);
    if(frame!==state.frame)show(frame);
    if(frame>=state.end)stop();
    else requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
}

function strip(id,run){
  const bar=(kind,from,to,text)=>{const node=make('i',undefined,kind);node.style.setProperty('--a',from);node.style.setProperty('--b',to);if(text)node.append(make('span',text));return node;};
  const parts=[bar('ran',0,run.last),...run.moves.map(move=>bar(isNew(move)?'move new':'move',move[1],move[2],NAMES[move[0]]))];
  if(run.hit!==null)parts.push(bar('hit',run.hit,run.hit+1));
  if(run.stacked)parts.push(bar('done',run.last-1,run.last));
  parts.push(make('b'));
  $(id).replaceChildren(...parts);
}
function describe(item){
  for(const key of ['rule','both']){
    $(key).textContent=ending(item[key]);
    $(key).className=item[key].stacked?'yes':'';
    strip('strip-'+key,item[key]);
  }
  $('story').textContent=story(item);
}

async function open(item,playNow){
  stop();
  Object.assign(state,{item,pair:null});
  picker.value=item.id;
  // The faster run holds its last recorded frame while the other one finishes.
  state.end=Math.max(item.rule.last,item.both.last);
  describe(item);
  const response=await fetch(`/study-600/runs/${item.id}.bin`);
  if(!response.ok)throw new Error('This recording could not be loaded. Its result above is still right.');
  const buffer=await response.arrayBuffer();
  if(state.item!==item)return;
  const runs=readCase(buffer,item,state.study.scale);
  state.pair={id:item.id,runs:runs.map((run,index)=>({id:String(index),frames:run()}))};
  if(playNow)play(0);else show(0);
}
const report=error=>{$('story').textContent=error.message;};

// The 3D scene is large, so it loads only when someone asks to play.
async function begin(item){
  start.disabled=true;
  start.firstChild.textContent='Loading…';
  $('stage').setAttribute('aria-busy','true');
  try{
    if(!state.bench){
      const [{createBench},rig]=await Promise.all([import('/bench-scene.mjs'),fetch('/study-288/rig.json').then(response=>response.json())]);
      canvas.hidden=false;
      state.bench=await createBench(canvas,$('stage'),rig);
      canvas.addEventListener('webglcontextlost',()=>{stop();state.bench=null;$('story').textContent='The 3D view stopped. Reload the page to bring it back.';},{once:true});
      new ResizeObserver(draw).observe(canvas);
    }
    await open(item,true);
    $('stage').querySelector('img').hidden=true;
    start.className='btn main';
    $('foot').prepend(start);
    $('clock').hidden=$('key').hidden=$('zoom').hidden=false;
    draw();
    start.disabled=false;
    start.focus({preventScroll:true});
    label();
  }catch(error){
    if(!state.bench){canvas.hidden=true;start.hidden=true;describe(item);$('story').textContent+=' The 3D view could not start here, but you can still read the recorded result of every case.';}
    else{start.disabled=false;report(error);}
  }
  $('stage').removeAttribute('aria-busy');
}
const choose=item=>{if(state.bench)void open(item,true).catch(report);else{state.item=item;picker.value=item.id;void begin(item);}};

const wanted=()=>state.study.cases.find(item=>item.id===picker.value);
start.addEventListener('click',()=>{
  if(!state.bench)void begin(wanted());
  else if(state.playing)stop();
  else play(state.frame>=state.end?0:state.frame);
});
picker.addEventListener('change',()=>choose(wanted()));
$('next').addEventListener('click',()=>choose(state.order[(state.order.indexOf(wanted())+1)%state.order.length]));
$('zoom').addEventListener('click',()=>{state.close=!state.close;$('zoom').setAttribute('aria-pressed',String(state.close));draw();});
range.addEventListener('input',()=>{const frame=Number(range.value);stop();show(frame);label();});

fetch('/study-600/cases.json').then(response=>{if(!response.ok)throw new Error();return response.json();}).then(study=>{
  state.study=study;
  state.order=[];
  for(const [key,title] of GROUPS){
    const own=study.cases.filter(item=>groupOf(item)===key),group=document.createElement('optgroup');
    group.label=`${title}, ${own.length} cases`;
    for(const item of own)group.append(new Option(`${FAULTS[item.fault][0].toUpperCase()}${FAULTS[item.fault].slice(1)}, ${item.strength}, start ${item.seed}`,item.id));
    state.order.push(...own);
    picker.append(group);
  }
  $('pick').hidden=start.hidden=false;
  $('missing').hidden=true;
}).catch(()=>{});
