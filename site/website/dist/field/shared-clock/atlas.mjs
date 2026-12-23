// One square for each of the 288 cases. Pick a recovery choice to fill the squares, or a square to read its ten outcomes.
import {CHOICES,FAULTS,endingOf,lastFrame,loadStudy,nothingStacked} from './recorded-choices.mjs';

const $=id=>document.getElementById(id);
const make=(tag,text,name)=>{const node=document.createElement(tag);if(text!==undefined)node.textContent=text;if(name)node.className=name;return node;};
const LAYOUTS=[['native','Original layout, 24 starts'],['shifted','Shifted layout, 24 starts']];
const cells=new Map();
let chosen=1;

const about=item=>`${FAULTS[item.fault][0].toUpperCase()}${FAULTS[item.fault].slice(1)}, ${item.strength} strength, start ${item.seed}`;

function paint(cases){
  const {name}=CHOICES[chosen];
  let count=0;
  for(const item of cases){
    const cell=cells.get(item.id),done=item.choices[chosen][0];
    count+=done;
    cell.classList.toggle('on',Boolean(done));
    cell.setAttribute('aria-label',`${about(item)}: ${done?'stacked':nothingStacked(item)?'not stacked by any choice':'not stacked'}${item.decide===null?', the fault never happened':''}`);
  }
  $('atlas-count').textContent=`${count} of ${cases.length} stacked`;
  $('atlas').setAttribute('aria-label',`All 288 cases under: ${name}`);
}

function open(item){
  for(const [id,cell] of cells)cell.setAttribute('aria-pressed',String(id===item.id));
  const panel=$('atlas-case'),side=make('div'),list=make('ul');
  const total=item.choices.filter(([done])=>done).length;
  const id=make('p','Case ');
  id.append(make('span',item.id,'id'));
  side.append(make('h3',about(item)),id,make('p',item.decide===null
    ?'The fault never happened here. The carried cube never passed through the zone where it was set to fire, so all ten runs are identical.'
    :total?`${total} of the ten recorded choices stacked the cube.`:'None of the ten recorded choices stacked the cube.'));
  if(item.decide!==null){
    const links=make('p',undefined,'links'),link=make('a','Watch this case');
    link.href='/decide.html?case='+item.id;
    links.append(link);
    side.append(links);
  }
  for(const [index,choice] of item.choices.entries()){
    const row=make('li');
    row.append(make('span',CHOICES[index].name),make('span',endingOf(choice,lastFrame(item,choice),item),choice[0]?'yes':'no'));
    list.append(row);
  }
  panel.replaceChildren(side,list);
  panel.hidden=false;
}

// Arrow keys move to the nearest square in that direction, so the grid is one stop for the Tab key.
function step(event){
  const way={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]}[event.key];
  if(!way||!event.target.classList.contains('cell'))return;
  event.preventDefault();
  const middle=cell=>{const box=cell.getBoundingClientRect();return [box.x+box.width/2,box.y+box.height/2];};
  const [x,y]=middle(event.target);
  let best,shortest=Infinity;
  for(const cell of cells.values()){
    const [a,b]=middle(cell),along=(a-x)*way[0]+(b-y)*way[1],across=Math.abs((a-x)*way[1])+Math.abs((b-y)*way[0]);
    if(along>2&&along+across*8<shortest){shortest=along+across*8;best=cell;}
  }
  if(!best)return;
  event.target.tabIndex=-1;
  best.tabIndex=0;
  best.focus();
}

loadStudy().then(({cases})=>{
  const grid=$('atlas');
  for(const [layout,title] of LAYOUTS){
    const half=make('div'),starts=make('div',undefined,'atlas-starts');
    const own=cases.filter(item=>item.layout===layout);
    for(const seed of new Set(own.map(item=>item.seed))){
      const block=make('div',undefined,'atlas-start');
      for(const strength of ['high','medium','low'])for(const fault of ['shove','grip']){
        const item=own.find(entry=>entry.seed===seed&&entry.strength===strength&&entry.fault===fault);
        const cell=make('button',undefined,'cell');
        cell.type='button';
        cell.tabIndex=cells.size?-1:0;
        cell.setAttribute('aria-pressed','false');
        if(nothingStacked(item))cell.classList.add('never');
        if(item.decide===null)cell.classList.add('quiet');
        cell.addEventListener('click',()=>{for(const other of cells.values())other.tabIndex=-1;cell.tabIndex=0;open(item);});
        cells.set(item.id,cell);
        block.append(cell);
      }
      starts.append(block);
    }
    half.append(make('h3',title),starts);
    grid.append(half);
  }
  grid.addEventListener('keydown',step);
  const picker=$('atlas-choice');
  CHOICES.forEach(({name},index)=>picker.append(new Option(name,index,index===chosen,index===chosen)));
  picker.addEventListener('change',()=>{chosen=Number(picker.value);paint(cases);});
  paint(cases);
  $('atlas-tool').hidden=false;
  $('atlas-missing').hidden=true;
  // A link from a case on the decision page opens the same case here.
  const linked=cases.find(item=>item.id===new URLSearchParams(location.search).get('case'));
  if(linked){
    const cell=cells.get(linked.id);
    for(const other of cells.values())other.tabIndex=-1;
    cell.tabIndex=0;
    open(linked);
    cell.focus({preventScroll:true});
    $('atlas-case').scrollIntoView({block:'end'});
  }
}).catch(()=>{});
