// "You make the call": a recorded case plays up to the fault, the visitor picks a choice, and that choice's recording plays.
import {CHOICES,endingOf,lastFrame,loadStudy,nothingStacked,seconds} from './recorded-choices.mjs';
import {readCase} from './arm-poses.mjs';

const $=id=>document.getElementById(id);
const range=$('frame'),canvas=$('stage'),still=matchMedia('(prefers-reduced-motion: reduce)');
const LIMIT=200;
const state={token:0,frame:0,end:0,playing:false,close:false,choice:null,tried:new Map()};
const make=(tag,text,name)=>{const node=document.createElement(tag);if(text!==undefined)node.textContent=text;if(name)node.className=name;return node;};

// The same order for everyone: a seeded shuffle of every case where the fault happened.
function ordered(cases){
  const list=cases.filter(item=>item.decide!==null);
  let seed=288;
  for(let index=list.length-1;index>0;index--){
    seed=(seed*48271)%2147483647;
    const other=seed%(index+1);
    [list[index],list[other]]=[list[other],list[index]];
  }
  return list;
}

function draw(){
  if(!state.bench||!state.poses)return;
  const run={id:state.item.id+state.run,frames:state.poses};
  state.bench.draw({id:'case',runs:[run]},Math.min(state.frame,state.poses.length-1),state.close,false,'high',false,false);
}
function show(frame){
  state.frame=Math.max(0,Math.min(state.end,frame));
  range.value=state.frame;
  range.setAttribute('aria-valuetext',seconds(state.frame));
  $('call').style.setProperty('--frame',state.frame);
  $('clock').textContent=seconds(state.frame);
  draw();
}
function stop(){state.token++;state.playing=false;}
function play(from,done){
  stop();
  const token=state.token,begin=performance.now();
  show(from);
  if(still.matches){show(state.end);done?.();return;}
  state.playing=true;
  const tick=now=>{
    if(token!==state.token)return;
    const frame=from+Math.floor(Math.max(0,now-begin)/50);
    if(frame!==state.frame)show(frame);
    if(frame>=state.end){state.playing=false;done?.();}
    else requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
}

function strip(actions=[],stacked=false){
  const bar=(kind,from,to,label)=>{const node=make('i',undefined,kind);node.style.setProperty('--a',from);node.style.setProperty('--b',to);if(label)node.append(make('span',label));return node;};
  const {hit,decide}=state.item;
  const parts=[bar('ran',0,state.end),...actions.map(([name,from,to])=>bar('move',from,to,name==='regrasp'?'Regrasp':'Realign')),bar('hit',hit,Math.max(decide,hit+1))];
  if(stacked)parts.push(bar('done',state.end-1,state.end));
  parts.push(make('b'));
  $('strip').replaceChildren(...parts);
}

const pick=key=>state.item.choices[CHOICES.findIndex(choice=>choice.key===key)];
const nameOf=move=>move==='regrasp'?'Regrasp':'Realign';
const ASKED={force_regrasp:'regrasp',force_realign:'realign'};
// The move that ran in place of the one the visitor asked for, when the robot's checks ruled that one out.
const swapped=(key,[,,,moves])=>ASKED[key]&&moves.length&&moves[0][0]!==ASKED[key]?moves[0]:null;
const moveText=(key,choice)=>{const [,,,moves]=choice;return moves.length?`${nameOf(moves[0][0])} at ${seconds(moves[0][1])}${swapped(key,choice)?`, ${ASKED[key]} not possible`:''}`:'No move made';};

function openRun(choice){
  state.run=choice[1];
  state.poses=state.runs?.[choice[1]]();
  state.end=lastFrame(state.item,choice);
  range.max=LIMIT;
  strip(choice[3],choice[2]==='stacked');
}

function list(){
  const {item}=state;
  const count=item.choices.filter(([stacked])=>stacked).length;
  $('all-note').textContent=count?`${count} of the ten stacked the cube here. Select one to watch it.`
    :'None of the ten stacked the cube here. Select one to watch it.';
  $('case-link').href=`/study.html?case=${item.id}`;
  $('list').replaceChildren(...CHOICES.map(({key,name},index)=>{
    const choice=item.choices[index],button=make('button');
    button.type='button';
    button.dataset.choice=key;
    button.setAttribute('aria-pressed',String(state.choice===key));
    button.append(make('strong',name),make('span',moveText(key,choice)),make('span',endingOf(choice,lastFrame(item,choice),item),choice[0]?'yes':'no'));
    button.addEventListener('click',()=>{decide(key);$('call').scrollIntoView({block:'start',behavior:still.matches?'auto':'smooth'});});
    const row=make('li');
    row.append(button);
    return row;
  }));
}

function verdict(key){
  const {item}=state,choice=pick(key),rule=pick('reference');
  const notes=[],instead=swapped(key,choice),sameMoves=JSON.stringify(choice[3])===JSON.stringify(rule[3]);
  if(instead)notes.push(`You asked for a ${ASKED[key]}, but it was not possible at that moment. The robot made a ${instead[0]} at ${seconds(instead[1])} instead, just as the fixed rule did.`);
  else if(!choice[3].length&&key!=='unprotected')notes.push('No recovery move started in this run, so the policy carried on alone.');
  if(nothingStacked(item))notes.push('None of the ten recorded choices stacked the cube in this case.');
  else if(sameMoves&&!instead)notes.push(rule[3].length?'The fixed rule made the same moves.':'The fixed rule made no move either.');
  else if(!instead)notes.push(`The fixed rule ${rule[0]?'stacked it':'did not stack it'}.`);
  const calls=[...state.tried.values()],right=calls.filter(([mine])=>mine).length,theirs=calls.filter(([,its])=>its).length;
  if(calls.length>1)notes.push(`So far your first calls stacked ${right} of ${calls.length}. The fixed rule stacked ${theirs}.`);
  const ending=endingOf(choice,lastFrame(item,choice),item);
  $('prompt').textContent=ending+'.';
  $('detail').textContent=notes.join(' ');
  $('said').textContent=`${ending}. ${notes.join(' ')}`;
}

function decide(key){
  const {item}=state,choice=pick(key);
  const typed=$('choices').contains(document.activeElement);
  state.choice=key;
  if(!state.tried.has(item.id))state.tried.set(item.id,[choice[0],pick('reference')[0]]);
  $('choices').hidden=true;
  $('after').hidden=false;
  if(typed)$('next').focus({preventScroll:true});
  const instead=swapped(key,choice);
  $('prompt').textContent=instead?`${nameOf(ASKED[key])} was not possible here.`:CHOICES.find(entry=>entry.key===key).name+'…';
  $('detail').textContent=instead?`Playing the recorded run. The robot makes a ${instead[0]} at ${seconds(instead[1])} instead.`:'Playing the recorded run.';
  $('said').textContent=instead?`${$('prompt').textContent} ${$('detail').textContent}`:'';
  openRun(choice);
  range.disabled=false;
  list();
  play(item.decide,()=>{verdict(key);$('all').hidden=false;});
}

function ask(){
  const {item}=state;
  $('prompt').textContent=item.fault==='shove'?'The cube was just shoved away.':'The gripper was just forced open.';
  $('case-id').textContent=item.id;
  $('detail').textContent=`A ${item.strength}-strength fault, ${seconds(item.hit)} into the run. What should the robot do?`;
  $('said').textContent=`${$('prompt').textContent} ${$('detail').textContent}`;
}

async function openCase(item,move=true){
  stop();
  const token=state.token;
  Object.assign(state,{item,choice:null,runs:null,poses:null,run:0});
  $('all').hidden=$('after').hidden=true;
  $('choices').hidden=false;
  range.disabled=true;
  history.replaceState(null,'','?case='+item.id);
  ask();
  state.end=item.decide;
  strip();
  show(item.decide);
  const response=await fetch(`/study-288/runs/${item.id}.bin`);
  if(!response.ok)throw new Error('The recording for this case could not be loaded. The recorded results still work.');
  const buffer=await response.arrayBuffer();
  if(state.item!==item)return;
  state.runs=readCase(buffer,item,state.study.scale);
  // Someone may choose before the recording arrives. Then their run opens instead of the lead-in.
  if(state.choice){const key=state.choice;state.choice=null;decide(key);return;}
  if(token!==state.token)return;
  state.poses=state.runs[0]();
  if(move)play(Math.max(0,item.hit-24));else show(item.decide);
}
const report=error=>{$('stage-error').textContent=error.message;};
function next(){
  const at=state.order.indexOf(state.item);
  void openCase(state.order[(at+1)%state.order.length]).catch(report);
  $('prompt').tabIndex=-1;
  $('prompt').focus({preventScroll:true});
  scrollTo({top:0,behavior:still.matches?'auto':'smooth'});
}

async function mount(){
  try{
    const [{createBench},rig]=await Promise.all([import('/bench-scene.mjs'),fetch('/study-288/rig.json').then(response=>response.json())]);
    state.bench=await createBench(canvas,$('stage-box'),rig,{single:true});
    canvas.addEventListener('webglcontextlost',()=>{state.bench=null;$('stage-error').textContent='The 3D view stopped. Reload the page to bring it back.';},{once:true});
    $('zoom').hidden=false;
    new ResizeObserver(draw).observe(canvas);
    draw();
  }catch{
    $('stage-error').textContent='The 3D view could not start here. You can still choose and read the recorded results.';
  }
}

for(const button of $('choices').children)button.addEventListener('click',()=>decide(button.dataset.choice));
$('next').addEventListener('click',next);
$('again').addEventListener('click',()=>{const key=state.choice;play(state.item.decide,()=>verdict(key));});
$('zoom').addEventListener('click',()=>{state.close=!state.close;$('zoom').setAttribute('aria-pressed',String(state.close));draw();});
range.addEventListener('input',()=>{const frame=Number(range.value);stop();if(state.choice&&$('all').hidden){verdict(state.choice);$('all').hidden=false;}show(frame);});

loadStudy().then(async study=>{
  state.study=study;
  state.order=ordered(study.cases);
  const wanted=new URLSearchParams(location.search).get('case');
  const mounting=mount();
  const item=state.order.find(entry=>entry.id===wanted)??state.order[0];
  await Promise.race([mounting,new Promise(resolve=>setTimeout(resolve,2500))]);
  await openCase(item);
}).catch(error=>{
  if(!state.item)$('prompt').textContent='The recorded cases could not be loaded.';
  report(error);
});
