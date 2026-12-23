// Starts the recorded site on a free port and reads every page and every saved recording once.
import {open} from './viewer/server.mjs';

const app=await open();
const get=async path=>{
  const res=await fetch(app.url+path);
  if(res.status!==200)throw new Error(`${path} answered ${res.status}`);
  return res;
};
try{
  for(const page of ['/','/decide.html','/live','/film.html','/study.html','/lab.html','/experiment.html','/research.html'])
    if(!(await (await get(page)).text()).includes('FailGuard'))throw new Error(`${page} has no title`);
  const runs=(await (await get('/api/pilot')).json());
  const list=Array.isArray(runs)?runs:runs.runs;
  if(list.length!==28)throw new Error(`${list.length} recordings listed, 28 expected`);
  for(const {id,category} of list){
    const pair=await (await get(`/api/${category==='ineligible'?'ineligible':'pair'}/${id}`)).json();
    if(pair.runs?.length!==2)throw new Error(`${id} does not hold two runs`);
  }
  const refused=await fetch(app.url+'/api/run',{method:'POST',body:'{}'});
  if(refused.ok)throw new Error('The recorded site accepted a request to run an experiment');
  console.log(`8 pages and ${list.length} recordings read. No experiment can be started.`);
}finally{await app.close();}
