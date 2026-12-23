import {createHash} from 'node:crypto';
import {existsSync,mkdirSync,readFileSync,readdirSync,renameSync,writeFileSync} from 'node:fs';
import path from 'node:path';
import {assertIdentity,assertProtocolIneligible,classifyCompleted,modeOf,sameConfig,PROTOCOL_INELIGIBLE,VERIFIED_COMPARISON} from './identity.mjs';

export const validToken=token=>typeof token==='string'&&/^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/.test(token);
export const validId=id=>typeof id==='string'&&/^live-[0-9a-f]{16}$/.test(id);
const read=file=>JSON.parse(readFileSync(file));
const digest=payload=>createHash('sha256').update(payload).digest('hex');
const evidenceFiles=['request.json',
  ...['left','right'].flatMap(lane=>['trajectory.json','frames.jsonl','controls.jsonl','issued.jsonl'].map(name=>lane+'/'+name))];
const equal=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
function atomic(file,value){
  const temp=file+'.tmp';
  writeFileSync(temp,JSON.stringify(value));
  renameSync(temp,file);
}

export function admittedPair(folder,id){
  if(!existsSync(path.join(folder,'admitted.json')))return null;
  const receipt=read(path.join(folder,'admitted.json'));
  const payload=readFileSync(path.join(folder,'pair.json'));
  if(existsSync(path.join(folder,'ineligible.json'))||receipt.id!==id||!receipt.config||receipt.sha256!==digest(payload))
    throw new Error('Stored experiment integrity failure.');
  assertIdentity(JSON.parse(payload),id,receipt.config);
  return payload;
}

function evidenceDigests(folder,id){
  const files=[...evidenceFiles,'../'+id+'-screen.json','../'+id+'-worker-exit.json','../'+id+'-environment.json'];
  return Object.fromEntries(files.map(name=>[name,digest(readFileSync(path.join(folder,name)))]));
}

function assertMatchingEvidence(folder,pair,id){
  const rows=file=>readFileSync(file,'utf8').trim().split('\n').map(line=>JSON.parse(line));
  const marker=read(path.join(folder,'..',id+'-worker-exit.json'));
  const screen=read(path.join(folder,'..',id+'-screen.json'));
  const request=read(path.join(folder,'request.json'));
  const environment=read(path.join(folder,'..',id+'-environment.json'));
  if(marker.id!==id||marker.exit_code!==0||!Number.isInteger(marker.worker_pid)||marker.worker_pid<=0||
    screen.geometric!==true||!equal(screen.xy_cm,pair.source_cm)||request.id!==id||
    request.condition!==pair.experiment||!equal(request.point_cm,pair.source_cm)||
    request.mode!==(pair.comparison==='recovery_methods'?'methods':'conditions')||
    request.same_fault!==(request.mode==='methods')||environment.environment?.physics!=='physx_cpu')
    throw new Error('Experiment integrity failure. The process or configuration evidence does not match the saved pair.');
  for(const [index,run] of pair.runs.entries()){
    const lane=index?'right':'left';
    const file=name=>path.join(folder,lane,name);
    const trajectory=read(file('trajectory.json'));
    const issued=rows(file('issued.jsonl'));
    if(run.id!==lane||!equal({...trajectory,id:lane},run)||!equal(rows(file('frames.jsonl')),run.frames)||
      !equal(rows(file('controls.jsonl')),run.records)||issued.length!==run.controls||
      !issued.every((row,i)=>row.control===i&&row.stage===run.records[i].stage&&equal(row.action,run.records[i].action)))
      throw new Error('Experiment integrity failure. The native trace does not match the saved pair.');
  }
}

export function ineligiblePair(folder,id){
  const file=path.join(folder,'ineligible.json');
  if(!existsSync(file))return null;
  const receipt=read(file);
  const payload=readFileSync(path.join(folder,'pair.json'));
  if(existsSync(path.join(folder,'admitted.json'))||receipt.id!==id||receipt.kind!==PROTOCOL_INELIGIBLE||
    !receipt.config||receipt.sha256!==digest(payload)||!equal(receipt.evidence,evidenceDigests(folder,id)))
    throw new Error('Stored protocol-ineligible evidence failed integrity verification.');
  assertProtocolIneligible(JSON.parse(payload),id,receipt.config);
  return {payload,config:receipt.config};
}

export function jobsAt(native){
  const requests=path.join(native,'requests');
  const owners=path.join(native,'owner-runs');
  const requestPath=token=>path.join(requests,token+'.json');
  const folderFor=id=>path.join(owners,id);
  function save(job){
    mkdirSync(requests,{recursive:true});
    atomic(requestPath(job.token),job);
  }
  function finalized(id){
    const file=path.join(owners,id+'-worker-exit.json');
    if(!existsSync(file))return false;
    try{
      const worker=read(file);
      return worker.id===id&&worker.exit_code===0&&Number.isInteger(worker.worker_pid)&&worker.worker_pid>0;
    }catch{return false;}
  }
  function commit(job){
    const {id,config}=job;
    const folder=folderFor(id);
    const published=admittedPair(folder,id);
    if(published){
      assertIdentity(JSON.parse(published),id,config);
      return VERIFIED_COMPARISON;
    }
    const retained=ineligiblePair(folder,id);
    if(retained){
      if(!sameConfig(config,retained.config))throw new Error('Stored protocol-ineligible request differs.');
      return PROTOCOL_INELIGIBLE;
    }
    if(!finalized(id))throw new Error('Native worker finalization was not confirmed.');
    const screen=read(path.join(owners,id+'-screen.json'));
    const request=read(path.join(folder,'request.json'));
    if(!screen.geometric||!sameConfig(config,{x:screen.xy_cm[0],y:screen.xy_cm[1],experiment:request.condition,mode:request.mode})||
      request.id!==id||Boolean(request.same_fault)!==(modeOf(config)==='methods'&&config.experiment==='jaw_fault')||
      !sameConfig(config,{x:request.point_cm[0],y:request.point_cm[1],experiment:request.condition,mode:request.mode}))
      throw new Error('Experiment integrity failure. Native admission and the submission differ.');
    const payload=readFileSync(path.join(folder,'pair.json'));
    const pair=JSON.parse(payload);
    const kind=classifyCompleted(pair,id,config);
    const receipt={id,config,sha256:digest(payload)};
    if(kind===PROTOCOL_INELIGIBLE){
      assertMatchingEvidence(folder,pair,id);
      atomic(path.join(folder,'ineligible.json'),{...receipt,kind,evidence:evidenceDigests(folder,id)});
    }else atomic(path.join(folder,'admitted.json'),receipt);
    return kind;
  }
  function peek(token){
    if(!validToken(token)||!existsSync(requestPath(token)))return null;
    const job=read(requestPath(token));
    if(job.token!==token||!validId(job.id))throw new Error('Experiment request receipt is invalid.');
    return job;
  }
  function restore(token){
    const job=peek(token);
    if(!job)return null;
    if(job.status==='running'){
      try{
        job.worker_finalized=finalized(job.id);
        job.result_kind=commit(job);
        job.status='complete';
        job.recovered=true;
      }catch(error){
        if(job.worker_finalized){
          job.status='failed';
          job.result_kind='technical_failure';
          job.failure=error.failure??'verification_failed';
          job.error=error.failure?error.message:'The worker finished, but the native result did not pass verification. Open a saved comparison or choose a different setup.';
        }else{
          job.status='interrupted';
          job.result_kind='interrupted';
          job.interruption='runner_stopped';
          job.error=`The previous runner stopped before verification. Any traces for ${job.id} remain on disk. You can open a saved comparison or start a fresh request.`;
        }
      }
      job.ended_at??=new Date().toISOString();
      save(job);
    }
    return job;
  }
  function tokens(){
    return existsSync(requests)?readdirSync(requests).filter(name=>name.endsWith('.json'))
      .map(name=>name.slice(0,-5)).filter(validToken):[];
  }
  const qualificationSlots=()=>tokens().map(token=>peek(token).qualification_slot).filter(Boolean);
  return {save,peek,restore,commit,qualificationSlots,tokens};
}
