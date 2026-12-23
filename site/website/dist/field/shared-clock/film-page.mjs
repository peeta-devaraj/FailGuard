// Chapters, the film map and the caption list. All of them follow the video's own clock and caption track.
const video=document.querySelector('#flagship');
const track=video.querySelector('track');
const cover=document.querySelector('#film-start');
const now=document.querySelector('#chapter-now');
const map=document.querySelector('#film-map');
const segments=[...map.querySelectorAll('span')];
const list=document.querySelector('#film-cues');
const chapters=[...document.querySelectorAll('#chapters button')].map(button=>({
  button,from:Number(button.dataset.from),to:Number(button.dataset.to),
  study:button.className,label:button.querySelector('small').textContent,
}));
const length=chapters.at(-1).to;
const half=.025; // half a film frame, so a jump lands inside the chapter's first frame
let current=0;

function drawCues(){
  const {from,to}=chapters[current];
  const cues=[...track.track.cues??[]].filter(cue=>cue.startTime>=from-.01&&cue.startTime<to-.01);
  list.replaceChildren(...cues.map(cue=>{
    const item=document.createElement('li');
    const time=document.createElement('time');
    const text=document.createElement('span');
    time.textContent=`${cue.startTime.toFixed(1)}–${cue.endTime.toFixed(1)} s`;
    text.textContent=cue.text.replace(/\s*\n\s*/g,' ');
    item.append(time,text);
    return item;
  }));
  const note=document.querySelector('#no-cues');
  if(track.readyState===3)note.textContent='The captions could not load. The full transcript has the same text.';
  note.hidden=cues.length>0||track.readyState<2;
}
function draw(){
  const seconds=video.currentTime;
  map.style.setProperty('--progress',Math.min(1,seconds/length));
  const index=Math.max(0,chapters.findLastIndex(chapter=>seconds>=chapter.from-.001));
  if(index===current)return;
  current=index;
  const chapter=chapters[current];
  chapters.forEach(({button},position)=>position===current?button.setAttribute('aria-current','true'):button.removeAttribute('aria-current'));
  segments.forEach((segment,position)=>segment.classList.toggle('now',position===current));
  now.dataset.study=chapter.study;
  now.firstElementChild.textContent=chapter.label;
  now.lastElementChild.textContent=`${chapter.from.toFixed(1)}–${chapter.to.toFixed(1)} s`;
  drawCues();
}
function jump(seconds){
  cover.hidden=true;
  video.controls=true;
  video.currentTime=seconds;
}
for(const {button,from} of chapters)button.addEventListener('click',()=>jump(from+half));
map.addEventListener('click',event=>{
  const box=map.getBoundingClientRect();
  jump(Math.min(length-half,Math.max(0,(event.clientX-box.left)/box.width*length)));
});
for(const event of ['timeupdate','seeking','seeked'])video.addEventListener(event,draw);
track.addEventListener('load',drawCues);
track.addEventListener('error',drawCues);
if(track.track.mode==='disabled')track.track.mode='hidden';
if(!cover.hidden){
  // The start button and the player's own controls would overlap.
  video.controls=false;
  cover.addEventListener('click',()=>{video.controls=true;});
}
segments[0].classList.add('now');
drawCues();
