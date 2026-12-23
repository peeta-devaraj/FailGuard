// Home opening: plays or steps the saved A3 recording. Without this script the page shows both last frames.
const $=id=>document.getElementById(id);
const opening=$('opening'),range=$('opening-frame'),toggle=$('opening-toggle'),playhead=opening.querySelector('.playhead');
const lanes=[...opening.querySelectorAll('.lane')].map(lane=>({lane,scene:lane.querySelector('.scene'),still:lane.querySelector('img'),canvas:lane.querySelector('canvas'),
  title:lane.querySelector('.caption h2'),text:lane.querySelector('.caption p')}));
const RATE=20,END=145,A_STOP=48;
const same='Both arms run the same controller and follow the same path.';
const forced='The jaw command is overridden for 50 ms and the cube starts to fall.';
// Each caption applies from its frame until the next one. The last entry repeats the page's own text.
const captions=[
  [[0,'A: standard controller',same],[47,'A is forced open at F47',forced],[A_STOP,lanes[0].title.textContent,lanes[0].text.textContent]],
  [[0,'B: guarded regrasp','The same path so far. Only B may try to pick the cube up again.'],[47,'B is forced open at F47',forced],
    [48,'B backs away','It opens its jaws, withdraws and lets the cube settle.'],
    [61,'B goes back for the cube','It approaches from above. At F83 it starts closing its jaws on the cube where it settled.'],
    [96,'B carries the cube again','It regrasped and lifted the cube, and now moves toward the teal one.'],
    [137,'B stacks it at F137','The simulator records a completed stack. The arm still has to move away.'],
    [END,lanes[1].title.textContent,lanes[1].text.textContent]],
];
let frame=END,playing=false,video,token=0;
// The last caption is the longest in both lanes. An unseen copy holds its height, so nothing moves during playback.
for(const {text} of lanes){
  const size=text.cloneNode(true);
  size.className='size';
  size.setAttribute('aria-hidden','true');
  text.after(size);
}

function show(value){
  frame=Math.max(0,Math.min(END,value));
  range.value=frame;
  opening.dataset.frame=frame;
  opening.style.setProperty('--frame',frame);
  playhead.hidden=false;
  for(const [index,{lane,title,text}] of lanes.entries()){
    const caption=captions[index].findLast(([from])=>frame>=from);
    lane.dataset.ended=String(index===0&&frame>=A_STOP);
    if(title.textContent!==caption[1]){title.textContent=caption[1];text.textContent=caption[2];}
  }
  range.setAttribute('aria-valuetext',`${(frame/RATE).toFixed(2)} seconds, frame ${frame}. ${lanes.map(({title})=>title.textContent).join('. ')}.`);
}

// The clip holds both lanes side by side, so each canvas takes its own half of one decoded frame.
function paint(){
  for(const [index,{canvas,still}] of lanes.entries()){
    const half=video.videoWidth/2;
    if(canvas.width!==half){canvas.width=half;canvas.height=video.videoHeight;}
    canvas.getContext('2d').drawImage(video,index*half,0,half,video.videoHeight,0,0,half,video.videoHeight);
    canvas.hidden=false;
    still.style.visibility='hidden';
  }
}

const label=()=>{
  opening.dataset.playing=String(playing);
  toggle.querySelector('span').textContent=playing?'Pause':frame===END?'Play the recording':'Play';
  toggle.querySelector('path').setAttribute('d',playing?'M0 0h4v13H0zM8 0h4v13H8z':'M0 0l12 6.500L0 13z');
};
function pause(){
  token++;
  if(playing){playing=false;video.pause();}
  label();
}
function fail(){
  token++;
  playing=false;
  for(const {canvas,still} of lanes){canvas.hidden=true;still.style.visibility='';}
  show(END);
  playhead.hidden=range.hidden=toggle.hidden=true;
  $('opening-error').hidden=false;
}
function load(){
  if(video)return video.ready;
  video=document.createElement('video');
  video.muted=video.playsInline=true;
  video.preload='auto';
  video.src='/field/shared-clock/media/a3-both-endings.mp4';
  video.ready=new Promise((resolve,reject)=>{video.onloadeddata=resolve;video.onerror=reject;});
  return video.ready;
}
const at=value=>(value+.5)/RATE;

let wanted=null;
async function seek(value){
  pause();
  show(value);
  // While one seek runs, only the latest request is kept.
  if(wanted!==null){wanted=value;return;}
  wanted=value;
  try{
    await load();
    while(true){
      const target=wanted;
      if(Math.abs(video.currentTime-at(target))>.001)
        await new Promise(resolve=>{video.addEventListener('seeked',resolve,{once:true});video.currentTime=at(target);});
      paint();
      if(target===wanted)break;
    }
  }catch{fail();}
  wanted=null;
}

async function play(){
  const run=++token;
  playing=true;
  if(frame===END)show(0);
  label();
  try{
    await load();
    if(run!==token)return;
    await new Promise(resolve=>{video.addEventListener('seeked',resolve,{once:true});video.currentTime=at(frame);});
    if(run!==token)return;
    paint();
    await video.play();
  }catch{if(run===token)fail();return;}
  const next=()=>{
    if(run!==token)return;
    paint();
    show(Math.floor(video.currentTime*RATE+.01));
    if(video.ended||frame===END){show(END);pause();$('opening-status').textContent=lanes.map(({title,text})=>title.textContent+'. '+text.textContent).join(' ');}
    else requestAnimationFrame(next);
  };
  requestAnimationFrame(next);
}

toggle.addEventListener('click',()=>{if(playing)pause();else void play();});
range.addEventListener('input',()=>void seek(Number(range.value)));
range.hidden=toggle.hidden=false;

const reveal=()=>{
  if(location.hash!=='#sequence')return;
  document.querySelector('.study-details').open=true;
  $('sequence').scrollIntoView();
};
reveal();
addEventListener('hashchange',reveal);
