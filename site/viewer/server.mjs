import {createHash, createHmac, randomBytes, timingSafeEqual} from 'node:crypto';
import {createReadStream, existsSync, readFileSync, readdirSync, statSync, writeFileSync} from 'node:fs';
import {createServer} from 'node:http';
import os from 'node:os';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {serveWebsite} from './serve-website.mjs';
import {modeOf,sameConfig,PROTOCOL_INELIGIBLE,VERIFIED_COMPARISON} from './identity.mjs';
import {assessTreatment} from './admission.mjs';
import {admittedPair,ineligiblePair,jobsAt,validId,validToken} from './job-store.mjs';

const viewer=path.dirname(fileURLToPath(import.meta.url));
const root=path.dirname(viewer);
const recordings=path.join(root,'recordings');
const scene=path.join(recordings,'scene');
const legacy=path.join(recordings,'legacy');
const legacyRun=path.join(legacy,'owner-run.json');
const setup=JSON.parse(readFileSync(path.join(scene,'native-scene.json'))).setup;
const rigFiles=JSON.parse(readFileSync(path.join(scene,'fixture-assets.json')));
const native=path.join(root,'native');
const website=path.join(root,'website/dist');
const accepted=path.join(recordings,'lq3');
const lq5=path.join(recordings,'lq5');
const lq4=path.join(recordings,'lq4');
const geometry=JSON.parse(readFileSync(path.join(root,'qualification/geometry.json')));
const results=JSON.parse(readFileSync(path.join(root,'qualification/result.json')));
const treatmentReport=JSON.parse(readFileSync(path.join(root,'qualification/treatment-evidence.json')));
for(const {name,sha256} of treatmentReport.binding){
  if(createHash('sha256').update(readFileSync(path.join(root,name))).digest('hex')!==sha256)
    throw new Error('Retained treatment evidence does not match the native source.');
}
const treatmentEvidence=treatmentReport.evidence;
const screen=new Set(geometry.screen.filter(row=>row.geometric).map(row=>row.xy_cm.join(',')));
const experiments=[{id:'source_push',label:'Clean vs source push'},{id:'held_tug',label:'Clean vs held tug'},
  {id:'jaw_fault',label:'Clean vs gripper fault'},
  {id:'clean',label:'Two clean executions'}];
const fields=new Set(['index.html','lab.css','lab.mjs','bench-scene.mjs','identity.mjs','admission.mjs','recorder.mjs','managed-window.mjs']);
const MIME={'.html':'text/html; charset=utf-8','.mjs':'text/javascript','.js':'text/javascript',
  '.css':'text/css','.glb':'model/gltf-binary','.woff2':'font/woff2','.json':'application/json'};
export const chrome='C:/Program Files/Google/Chrome/Application/chrome.exe';
export const chromeFlags=['--no-first-run','--disable-background-networking','--disable-sync',
  '--disable-component-update','--no-proxy-server','--host-resolver-rules=EXCLUDE 127.0.0.1, MAP * ~NOTFOUND',
  '--force-high-performance-gpu'];

function send(res,file){
  if(!existsSync(file)||!statSync(file).isFile())return res.writeHead(404).end();
  res.writeHead(200,{'Content-Type':MIME[path.extname(file)]||'application/octet-stream',
    'Content-Length':statSync(file).size,'Cache-Control':'private, max-age=0'});
  createReadStream(file).on('error',()=>res.destroy()).pipe(res);
}

function json(res,status,value){
  res.writeHead(status,{'Content-Type':'application/json','Cache-Control':'no-store'}).end(JSON.stringify(value));
}

export function validate(body){
  if(!body||Object.keys(body).sort().join(',')!=='experiment,mode,x,y'||
    !['conditions','methods'].includes(body.mode)||!Number.isFinite(body.x)||!Number.isFinite(body.y)||!experiments.some(item=>item.id===body.experiment))
    throw new Error('Enter two finite coordinates and choose a comparison and treatment.');
  if(body.mode==='methods'&&!['jaw_fault','clean'].includes(body.experiment))
    throw new Error('Guarded regrasp compares the same jaw fault, or the same clean setup, in both arms.');
  const [left,right,bottom,top]=geometry.bounds_cm;
  if(body.x<left||body.x>right||body.y<bottom||body.y>top)
    throw new Error('Use X from −16 to 16 cm and Y from −23 to 23 cm.');
  const [x,y]=geometry.geometry.target_cm;
  if(Math.hypot(body.x-x,body.y-y)<6)throw new Error('Keep the source at least 6 cm from the target.');
  for(const a of [Math.floor(body.x),Math.ceil(body.x)])for(const b of [Math.floor(body.y),Math.ceil(body.y)]){
    if(!screen.has(a+','+b))throw new Error('The surrounding IK screen samples did not all pass.');
  }
  return body;
}

const archived=/^(workspace-0[1-8]|source-a[13]|fault-a[13])$/;
const live=/^live-[0-9a-f]{16}$/;
const registered=/^lq4-(a1|owner)-(clean|fault)$/;
// These recordings match another saved recording frame for frame.
export const repeats={'live-60c6dfc85cdf0529':'live-a945169e54dbdb9c','live-bd8d46d3de115ac4':'lq4-a1-fault','live-47034310c97db612':'lq4-a1-clean',
  'live-6e1034faa76a551b':'live-0455b2d0189dcb8e','live-70f249c998d5404e':'live-f1bcbb9d4b8162eb'};
const conditions={clean:'no disturbance',jaw_fault:'gripper fault',source_push:'source push',held_tug:'held tug'};
const place=xy=>xy.map(value=>String(value).replace('-','−')).join(', ')+' cm';
const describe=(kind,condition,xy,id)=>`${kind} · ${conditions[condition]??condition} · ${place(xy)}${repeats[id]?' · exact repeat':''}`;

const examples=[
  {id:'live-4cb2f6dbe0bbccb0',category:'jaw_fault',label:describe('Clean vs disturbed','jaw_fault',[-14.897,-18.609])},
  {id:'source-a1',category:'source_push',label:describe('Clean vs disturbed','source_push',[8.227,-7.802])},
  {id:'live-0455b2d0189dcb8e',category:'held_tug',label:describe('Clean vs disturbed','held_tug',[-14.897,-18.609])},
  {id:'live-6b3c06c286890d80',category:'source_push',label:describe('Clean vs disturbed','source_push',[14.532,-9.246])}
];

function resolvePair(id){
  if(archived.test(id))return path.join(accepted,'runs',id,'pair.json');
  if(registered.test(id))return path.join(lq4,'runs',id,'pair.json');
  if(live.test(id))return path.join(accepted,'owner-runs',id,'pair.json');
}

function listPilot(nativeRoot){
  const folder=path.join(accepted,'runs');
  const previous=readdirSync(folder).filter(id=>archived.test(id)&&!examples.some(item=>item.id===id))
    .map(id=>path.join(folder,id,'pair.json')).filter(existsSync)
    .map(file=>{
      const {id,source_cm,sources,experiment,technical_valid}=JSON.parse(readFileSync(file));
      const label=sources? `Starting positions · ${id.replace('workspace-0','pair ')}`
        : describe(experiment==='jaw_fault'?'Earlier regrasp variant':'Clean vs disturbed',experiment,source_cm,id);
      return {id,source_cm,label,technical_valid,category:sources?'placements':experiment};
    });
  const pilot=['lq4-a1-clean','lq4-a1-fault','lq4-owner-clean','lq4-owner-fault']
    .filter(id=>existsSync(resolvePair(id))).map(id=>{
      const category=id.endsWith('-clean')?'clean':'jaw_fault';
      return {id,category,label:describe('Recovery methods',category,JSON.parse(readFileSync(resolvePair(id))).source_cm,id)};
    });
  const seen=[lq4,lq5,nativeRoot].flatMap((base,index)=>{
    const session=path.join(base,'owner-runs');
    return existsSync(session)?readdirSync(session).filter(id=>live.test(id)).flatMap(id=>{
        const ordinary=path.join(session,id,'admitted.json');
        const ineligible=path.join(session,id,'ineligible.json');
        const receipt=index===2&&existsSync(ineligible)?ineligible:ordinary;
        if(!existsSync(receipt))return [];
        const {config}=JSON.parse(readFileSync(receipt));
        if(receipt===ineligible)return {id,category:'ineligible',result_kind:PROTOCOL_INELIGIBLE,
          label:`Fault was not applied · ${place([config.x,config.y])}`};
        return {id,category:config.experiment,label:describe(modeOf(config)==='methods'?'Recovery methods':'Clean vs disturbed',config.experiment,[config.x,config.y],id)};
      }):[];
  });
  const first=seen.find(item=>item.id==='live-a945169e54dbdb9c');
  return [first,pilot.find(item=>item.id==='lq4-owner-fault'),...examples,...pilot.filter(item=>item.id!=='lq4-owner-fault'),...seen.filter(item=>item!==first),...previous].filter(Boolean);
}

const designDefault=JSON.parse(readFileSync(path.join(root,'qualification/protocol.json'))).slots
  .find(slot=>slot.id==='fgi6-a3-browser-closed').config;
const startCeiling=11_015_213_056;
const memorySample=()=>{
  const available_bytes=os.freemem();
  return {epoch:Date.now()/1000,available_bytes,used_bytes:os.totalmem()-available_bytes};
};
const workerProgress={
  importing_simulator:'Loading the pinned CPU runtime',
  simulator_imported:'CPU runtime loaded',
  creating_environment:'Creating the simulation environment',
  checking_environment:'Checking the environment',
  screening_placement:'Checking exact placement',
  executing_comparison:'Running the two CPU simulations',
  pair_written:'Raw trajectories saved',
  closing_environment:'Closing the simulation environment',
  worker_finalized:'Worker finalized',
  worker_exited:'Worker exited',
};

export async function open({port=0,allowNative=false,allowPlanning=false,execute,liveLimit=6,nativeRoot=native,
  qualification=false,executionKey,sampleMemory=memorySample}={}){
  if(allowNative&&!executionKey)throw new Error('Use the supported FailGuard launcher for custom experiments.');
  if(allowNative&&!execute)({runNative:execute}=await import('../qualification/native-launch.mjs'));
  const expected='d8d5a20c27c3d719a33a9a8b63bac604d5288c370e4a7131d73cb784ea988f6d';
  if(createHash('sha256').update(readFileSync(legacyRun)).digest('hex')!==expected)
    throw new Error('Historical response hash differs.');
  let busy=null;
  let started=0;
  let closing=false;
  let execution;
  let browserSession;
  const ledger=jobsAt(nativeRoot);
  const deferred=Boolean(executionKey);
  const schedule=qualification?JSON.parse(readFileSync(path.join(root,'qualification/protocol.json'))).slots:null;
  const occupied=schedule?ledger.qualificationSlots():[];
  const nextSlot=()=>schedule?.find(slot=>!occupied.includes(slot.id));
  const requestsByToken=new Map();
  const requests=[];
  const validationKey=randomBytes(32);
  const proofFor=({x,y,mode,experiment})=>createHmac('sha256',validationKey)
    .update(JSON.stringify([x,y,mode,experiment])).digest();
  const lookup=token=>requestsByToken.get(token)??(allowNative?ledger.restore(token):ledger.peek(token));
  const queued=()=>ledger.tokens().map(token=>ledger.peek(token)).find(job=>job.status==='queued');
  const browserKeyMatches=req=>Boolean(browserSession&&req.headers['x-failguard-window-key']===browserSession.key);
  const supervised=req=>browserKeyMatches(req)&&Date.now()<browserSession.leaseUntil;
  function notAdmitted(res,job,kind,error){
    Object.assign(job,{status:'not_admitted',result_kind:kind,error,ended_at:new Date().toISOString()});
    ledger.save(job);
    requestsByToken.set(job.token,job);
    phase(job.id,kind);
    return json(res,200,job);
  }
  function progress(job){
    if(job.status!=='running')return job;
    const file=path.join(nativeRoot,'owner-runs',job.id+'-worker.jsonl');
    if(!existsSync(file))return {...job,phase:'Starting the CPU worker'};
    for(const line of readFileSync(file,'utf8').trimEnd().split('\n').reverse()){
      try{const row=JSON.parse(line);if(row.id===job.id&&workerProgress[row.phase])return {...job,phase:workerProgress[row.phase]};}
      catch{ /* The worker can still be writing its last trace line. */ }
    }
    return {...job,phase:'Starting the CPU worker'};
  }
  function statusOf(job){
    if(job.result_kind)return job;
    if(job.status==='complete')return {...job,result_kind:VERIFIED_COMPARISON};
    if(job.status==='interrupted')return {...job,result_kind:'interrupted'};
    if(job.status==='failed'){
      const retained=ineligiblePair(path.join(nativeRoot,'owner-runs',job.id),job.id);
      if(retained&&sameConfig(job.config,retained.config))return {...job,status:'complete',prior_status:'failed',
        result_kind:PROTOCOL_INELIGIBLE,worker_finalized:true,error:undefined};
      return {...job,result_kind:'technical_failure'};
    }
    return job;
  }
  function phase(id,name){
    const {rss,heapUsed,external}=process.memoryUsage();
    console.log(JSON.stringify({id,phase:name,epoch:Date.now()/1000,node_rss_bytes:rss,node_heap_bytes:heapUsed,node_external_bytes:external}));
  }
  function start(job){
    job.status='running';
    job.began_at=new Date().toISOString();
    ledger.save(job);
    requestsByToken.set(job.token,job);
    busy=job;
    started++;
    phase(job.id,'native_admitted');
    const {id,config}=job;
    execution=(async()=>{
      try {
        await execute('review',{id,point:[config.x,config.y],experiment:config.experiment,comparison:config.mode});
        job.worker_finalized=true;
        phase(id,'verifying_pair');
        job.result_kind=ledger.commit(job);
        phase(id,'published_pair');
        job.status='complete';
      } catch(error){
        console.error(`${id} ${error.message}`);
        job.status=error.interruption?'interrupted':'failed';
        job.result_kind=error.interruption?'interrupted':'technical_failure';
        if(error.interruption)job.interruption=error.interruption;
        if(error.failure)job.failure=error.failure;
        job.error=error.failure?error.message:error.message.startsWith('Experiment integrity failure.')
          ?`${error.message} Open a saved comparison or choose a different setup.`
          :`${error.message}. Any traces for ${id} remain on disk. Open a saved comparison or submit a fresh request.`;
      } finally {
        job.ended_at=new Date().toISOString();
        try{ledger.save(job);}
        catch(error){console.error(`${id} request receipt: ${error.message}`);}
        busy=null;
        console.log(`${job.ended_at} ${id} ${job.status}`);
      }
    })();
  }
  const service=createServer(async(req,res)=>{
    res.setHeader('X-Content-Type-Options','nosniff');
    const expectedHost='127.0.0.1:'+service.address().port;
    if(req.headers.host!==expectedHost)return res.writeHead(403).end();
    let endpoint='';
    try{
      const url=new URL(req.url,'http://'+expectedHost);
      const name=endpoint=decodeURIComponent(url.pathname).slice(1);
      if(/[\\:]/.test(name)||name.split('/').some(part=>part.startsWith('.')))return res.writeHead(404).end();
      const trusted=allowNative&&req.headers['x-failguard-launcher-key']===executionKey&&!req.headers.origin;
      if(name==='api/managed-window'){
        if(!trusted||qualification)return json(res,403,{error:'Only the primary local launcher can supervise a window.'});
        if(req.method==='POST'){
          if(closing||busy||browserSession?.leaseUntil>Date.now())return json(res,409,{error:'A FailGuard window is already supervised or an execution is active.'});
          browserSession={key:randomBytes(32).toString('hex'),leaseUntil:Date.now()+10000,token:null};
          return json(res,201,{key:browserSession.key});
        }
        if(!browserKeyMatches(req))return json(res,403,{error:'This browser session is no longer supervised.'});
        if(req.method==='DELETE'){
          browserSession=null;
          return json(res,200,{closed:true});
        }
        if(req.method==='GET'){
          browserSession.leaseUntil=Date.now()+10000;
          const job=browserSession.token&&lookup(browserSession.token);
          return json(res,200,{request:job?.status==='queued'?job:null});
        }
        return res.writeHead(405).end();
      }
      if(name==='api/window-refused'&&req.method==='POST'){
        if(!trusted||!browserKeyMatches(req))return res.writeHead(403).end();
        const token=req.headers['x-failguard-request'];
        const job=token===browserSession.token&&lookup(token);
        if(!job||job.status!=='queued')return json(res,409,{error:'The saved request is no longer pending.'});
        const error=req.headers['x-failguard-window-refusal']==='other_browser_open'
          ?'Close the other browser windows before starting a fresh request. The launcher did not start a CPU worker.'
          :'The launcher could not confirm that its Chrome window and processes closed. No CPU worker started. Use the main launcher to open a new supervised window.';
        browserSession.token=null;
        return notAdmitted(res,job,'browser_handoff_failed',error);
      }
      if(name==='api/start-queued'&&req.method==='POST'){
        if(!trusted)
          return json(res,403,{error:'Start CPU work from the local FailGuard launcher after closing the browser.'});
        if(closing||busy)return json(res,409,{error:'An execution is active or the launcher is stopping.'});
        const token=req.headers['x-failguard-request'];
        const watched=Boolean(browserSession?.token&&browserSession.leaseUntil>Date.now());
        if((token&&(!supervised(req)||browserSession.token!==token))||(!token&&watched))
          return json(res,409,{error:'The launcher handoff is bound to another request.'});
        const job=token?lookup(token):queued();
        if(!job||job.status!=='queued')return json(res,404,{error:'There is no saved request waiting to run.'});
        if(started>=liveLimit)return json(res,429,{error:'The launcher has used its comparison allowance.'});
        const memory=sampleMemory();
        job.preflight={...memory,ceiling_bytes:startCeiling,minimum_available_bytes:1_500_000_000};
        if(browserSession?.token===job.token)browserSession.token=null;
        if(!Number.isFinite(memory.used_bytes)||!Number.isFinite(memory.available_bytes)||
          memory.used_bytes>startCeiling||memory.available_bytes<1_500_000_000){
          return notAdmitted(res,job,'resource_preflight_failed',
            'The measured RAM headroom did not pass. No native worker started. Saved experiments are available.');
        }
        start(job);
        return json(res,202,job);
      }
      if((name==='api/run'||name==='api/check')&&req.method==='POST'){
        requests.push({method:'POST',path:name});
        if(req.headers.origin!=='http://'+expectedHost||!req.headers['content-type']?.startsWith('application/json'))
          return json(res,403,{error:'Use the local lab form to start an experiment.'});
        let size=0;
        const chunks=[];
        for await(const chunk of req){
          size+=chunk.length;
          if(size>1024)return json(res,413,{error:'Experiment request is too large.'});
          chunks.push(chunk);
        }
        let config,token,validation;
        try {
          const body=JSON.parse(Buffer.concat(chunks));
          if(name==='api/run') {
            token=body.token;
            if(!validToken(token))throw new Error('The request has no valid experiment token.');
            validation=body.validation;
            delete body.token;
            delete body.validation;
          }
          config=Object.freeze(validate(body));
        }
        catch(error){return json(res,422,{error:error.message});}
        const previous=token&&lookup(token);
        if(previous)return sameConfig(config,previous.config)
          ?json(res,202,statusOf(previous)):json(res,409,{error:'This experiment token is already bound to a different configuration.'});
        const treatment=assessTreatment(config,treatmentEvidence);
        if(treatment.state==='known_ineligible')return json(res,422,{error:treatment.message,geometry:'screened',treatment,config});
        if(name==='api/check')return json(res,200,{accepted:true,geometry:'screened',treatment,config,validation:proofFor(config).toString('hex')});
        if(!allowNative||closing)return json(res,503,{error:'The CPU runner is unavailable. Open a saved case or relaunch the local lab.'});
        const requestHandoff=Boolean(req.headers['x-failguard-window-key']);
        if(requestHandoff&&!supervised(req))
          return json(res,409,{error:'This window is no longer supervised. Reopen FailGuard with the main launcher. No request was saved.'});
        if(typeof validation!=='string'||!/^[0-9a-f]{64}$/.test(validation)||
          !timingSafeEqual(proofFor(config),Buffer.from(validation,'hex')))
          return json(res,428,{error:'Check this exact setup again before saving the CPU request.'});
        if(busy||(deferred&&queued()))return json(res,409,{error:'A native comparison is active or already saved. Reconnect to the existing request.'});
        if(started>=liveLimit)return json(res,429,{error:`This session has used its ${liveLimit} native comparisons. Open a saved case.`});
        const slot=nextSlot();
        if(schedule&&(!slot||!sameConfig(config,slot.config)))
          return json(res,422,{error:'This qualification run is limited to the next registered configuration.'});
        const id='live-'+randomBytes(8).toString('hex');
        const job={id,token,config,status:'queued',queued_at:new Date().toISOString(),...(slot?{qualification_slot:slot.id}:{})};
        if(slot)occupied.push(slot.id);
        ledger.save(job);
        requestsByToken.set(token,job);
        if(requestHandoff)browserSession.token=token;
        phase(id,'request_saved_browser_can_close');
        return json(res,202,job);
      }
      if(req.method==='HEAD')return serveWebsite(req,res,website,name)?undefined:res.writeHead(404).end();
      if(req.method!=='GET')return res.writeHead(405).end();
      if(name==='api/setup'||name==='api/cube-placement/setup'){
        return json(res,200,{...setup,lab_version:'FG-D4J',design_default:designDefault,allow_planning:allowPlanning,qualification_mode:qualification,
          managed_window:supervised(req),
          execution_mode:deferred?'browser_closed':'recorded_only',
          allow_native:allowNative&&!closing&&(!schedule||Boolean(nextSlot())),
          qualification:qualification?nextSlot()?.id??'complete':null,remaining:schedule?schedule.length-occupied.length:liveLimit-started,experiments});
      }
      if(name==='api/activity')return json(res,200,{busy:Boolean(busy),queued:deferred&&Boolean(queued())});
      if(name.startsWith('api/status/')){
        const token=name.slice(11);
        const job=lookup(token);
        if(!job)return json(res,404,{error:'Experiment request not found.'});
        return json(res,200,progress(statusOf(job)));
      }
      if(name==='api/workspace')return json(res,200,{...geometry,outcomes:results.workspace,treatment_evidence:treatmentEvidence});
      if(name==='api/pilot')return json(res,200,listPilot(nativeRoot));
      if(name.startsWith('api/ineligible/')){
        const id=name.slice('api/ineligible/'.length);
        const stored=validId(id)&&busy?.id!==id&&ineligiblePair(path.join(nativeRoot,'owner-runs',id),id);
        if(!stored)return json(res,404,{error:'A sealed protocol-ineligible execution is unavailable.'});
        return res.writeHead(200,{'Content-Type':MIME['.json'],'Cache-Control':'no-store'}).end(stored.payload);
      }
      const id=name.startsWith('api/pair/')?name.slice('api/pair/'.length):'';
      if(id){
        if(busy?.id===id)return json(res,404,{error:'A verified native result is unavailable.'});
        if(live.test(id)){
          for(const directory of [nativeRoot,lq5,lq4]){
            const local=path.join(directory,'owner-runs',id);
            if(!existsSync(local))continue;
            const payload=admittedPair(local,id);
            if(!payload)return json(res,404,{error:'A verified native result is unavailable.'});
            return res.writeHead(200,{'Content-Type':MIME['.json'],'Cache-Control':'no-store'}).end(payload);
          }
        }
        const file=resolvePair(id);
        if(file)return send(res,file);
      }
      if(name==='live')return send(res,path.join(viewer,'index.html'));
      if(name!=='index.html'&&fields.has(name))return send(res,path.join(viewer,name));
      if(name==='legacy'||name==='legacy/'){
        const html=readFileSync(path.join(legacy,'index.html'),'utf8').replace('src="/bench.mjs"','src="/legacy/bench.mjs"')
          .replace('<div class="mark">FAIL<span></span>GUARD</div>','<a href="/live" class="mark" aria-label="Return to Experimental Lab">FAIL<span></span>GUARD</a>');
        return res.writeHead(200,{'Content-Type':MIME['.html']}).end(html);
      }
      if(name==='legacy/bench.mjs')return send(res,path.join(legacy,'bench.mjs'));
      if(name==='bench.css')return send(res,path.join(legacy,'bench.css'));
      if(name==='owner-run.json')return send(res,legacyRun);
      if(name==='journey.json')return send(res,path.join(legacy,'journey.json'));
      const mesh=name.replace(/^api\/cube-placement\//,'');
      if(Object.hasOwn(rigFiles,mesh))return send(res,path.join(scene,mesh));
      if(/^three\/(build|examples\/jsm)\/[\w./-]+\.js$/.test(name))
        return send(res,path.join(recordings,name));
      if(/^assets\/geist-(sans|mono)-[\w-]+\.woff2$/.test(name))
        return send(res,path.join(recordings,name));
      if(serveWebsite(req,res,website,name))return;
      if(!name.startsWith('api/')&&req.headers.accept?.includes('text/html'))
        return res.writeHead(404,{'Content-Type':MIME['.html']}).end(readFileSync(path.join(website,'404.html')));
      return res.writeHead(404).end();
    } catch(error) {
      if(res.headersSent)res.destroy();
      else if(endpoint.startsWith('api/pair/')||endpoint.startsWith('api/ineligible/'))json(res,409,{error:'Saved result could not be verified. Open another recording.'});
      else json(res,400,{error:'Invalid local request.'});
    }
  });
  await new Promise((resolve,reject)=>service.once('error',reject).listen(port,'127.0.0.1',resolve));
  if(allowNative){
    for(const token of ledger.tokens()){
      try{ledger.restore(token);}
      catch(error){console.error(`Request reconciliation: ${error.message}`);}
    }
  }
  return {url:'http://127.0.0.1:'+service.address().port,catalog:listPilot(nativeRoot),requests,
    async close(){
      closing=true;
      await execution;
      return new Promise(resolve=>{service.close(resolve);service.closeAllConnections();});
    }};
}

if(process.argv.includes('--serve')){
  const option=key=>process.argv.includes(key)?process.argv[process.argv.indexOf(key)+1]:undefined;
  const requested=Number(option('--serve')??8410);
  const keyFile=option('--key-file');
  const executionKey=keyFile?readFileSync(keyFile,'utf8').trim():undefined;
  if(process.argv.includes('--live')&&!executionKey)throw new Error('Use the supported FailGuard launcher for custom experiments.');
  const app=await open({port:requested,allowNative:process.argv.includes('--live'),allowPlanning:process.argv.includes('--plan'),
    liveLimit:Number(option('--limit')??6),qualification:process.argv.includes('--qualification'),executionKey});
  console.log(app.url);
  const heartbeat=option('--pulse');
  let sequence=0;
  const pulse=()=>{if(heartbeat)writeFileSync(heartbeat,String(++sequence));};
  pulse();
  const stopFile=option('--stop-file');
  let stopping=false;
  const stop=async()=>{
    if(stopping)return;
    stopping=true;
    await app.close();
    clearInterval(activity);
  };
  const activity=setInterval(()=>{
    pulse();
    if(stopFile&&existsSync(stopFile))void stop();
  },1500);
  for(const signal of ['SIGINT','SIGTERM'])process.once(signal,stop);
}
