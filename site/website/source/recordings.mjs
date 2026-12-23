// Writes src/recording-index.json: all 35 retained recordings, read from the recording files.
import {createHash} from 'node:crypto';
import {existsSync,readdirSync,readFileSync,writeFileSync} from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {repeats} from '../../viewer/server.mjs';

const here=path.dirname(fileURLToPath(import.meta.url));
const root=path.resolve(here,'../..');
const sha256=data=>createHash('sha256').update(data).digest('hex');
const comparisons=['recovery_methods','live_condition','fault_recovery','workspace'];
const conditions=['jaw_fault','source_push','held_tug','clean'];

function pairFiles(){
  return ['recordings/lq3','recordings/lq4','recordings/lq5','native'].flatMap(base=>['runs','owner-runs'].flatMap(kind=>{
    const folder=path.join(root,base,kind);
    if(!existsSync(folder))return [];
    return readdirSync(folder).map(id=>({id,stored:base==='native'?'native/owner-runs':base,file:path.join(folder,id,'pair.json')}))
      .filter(item=>existsSync(item.file));
  }));
}

function comparisonEntry({id,stored,file}){
  const raw=readFileSync(file);
  const pair=JSON.parse(raw);
  if(pair.id!==id)throw new Error('Recording id differs from its folder: '+id);
  return {frames:sha256(JSON.stringify(pair.runs.map(run=>run.frames))),entry:{
    id,group:'comparison',comparison:pair.comparison,condition:pair.experiment??'clean',stored,sha256:sha256(raw),seed:pair.seed,
    sources:pair.comparison==='workspace'?pair.runs.map(run=>run.source_cm):[pair.source_cm],
    valid:pair.technical_valid,delivered:!pair.runs.some(run=>run.terminal_reason.startsWith('jaw_fault_not_delivered')),
    lanes:pair.runs.map(run=>({condition:run.condition??'clean',controls:run.controls,stacked:run.first_success,
      held:Boolean(run.stack_after_retreat&&run.controls-run.first_success===8),
      reason:run.first_success===null?run.terminal_reason:null})),
    ...(repeats[id]?{repeat:repeats[id]}:{}),
  }};
}

function demonstrationEntry({file,href,stored,label,mode}){
  const raw=readFileSync(file);
  const run=JSON.parse(raw);
  return {id:run.run_id,group:'demonstration',comparison:'learned_policy',label,mode,stored,file:href,sha256:sha256(raw),bytes:raw.length,
    seed:run.seed,sources:[run.source_cm],surfaces:run.surfaces.map(row=>row.surface.id),
    impulse:run.push?.impulse_newton_seconds??null,
    outcomes:run.surfaces.map(({surface,runs})=>({surface:surface.id,
      methods:runs.map(({method,success,controls})=>({method,success,controls}))}))};
}

export function buildIndex(){
  const found=pairFiles().map(comparisonEntry);
  // A repeat must match its original frame for frame, and no unlisted repeat may exist.
  const original=new Map();
  for(const {frames,entry} of found.filter(item=>!item.entry.repeat)){
    if(original.has(frames))throw new Error(`Unlisted repeat: ${entry.id} and ${original.get(frames)}`);
    original.set(frames,entry.id);
  }
  for(const {frames,entry} of found)if(entry.repeat&&original.get(frames)!==entry.repeat)throw new Error('Repeat differs: '+entry.id);
  const pairs=found.map(item=>item.entry).sort((a,b)=>comparisons.indexOf(a.comparison)-comparisons.indexOf(b.comparison)
    ||conditions.indexOf(a.condition)-conditions.indexOf(b.condition)
    ||(a.comparison==='workspace'?a.id.localeCompare(b.id):a.sources[0][0]-b.sources[0][0])
    ||Number(Boolean(a.repeat))-Number(Boolean(b.repeat)));

  const catalog=JSON.parse(readFileSync(path.join(here,'src/experiment-catalog.json')));
  const demonstrations=catalog.fixtures.map(item=>{
    const entry=demonstrationEntry({file:path.join(here,'../dist',item.file),href:item.file,stored:'experiment-fixtures',
      label:item.label,mode:item.mode});
    if(entry.sha256!==item.sha256||entry.id!==item.run_id||String(entry.impulse)!==String(item.impulse))throw new Error('Pinned demonstration changed: '+item.key);
    return entry;
  });
  demonstrations.push(demonstrationEntry({file:path.join(root,'recordings/legacy/owner-run.json'),href:'owner-run.json',
    stored:'recordings/legacy',label:'Owner run · baseline push',mode:'baseline'}));
  return [...pairs,...demonstrations];
}

if(process.argv[1]===fileURLToPath(import.meta.url)){
  const index=buildIndex();
  writeFileSync(path.join(here,'src/recording-index.json'),JSON.stringify(index,null,1)+'\n');
  console.log(`${index.length} recordings, ${index.filter(row=>row.repeat).length} exact repeats.`);
}
