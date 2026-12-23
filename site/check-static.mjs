// Serves static/ with the addresses and headers from vercel.json, then checks every page and recording.
// `node check-static.mjs --host 8538` keeps it open for a browser instead.
import {createHash} from 'node:crypto';
import {createServer} from 'node:http';
import {readFileSync,readdirSync} from 'node:fs';
import path from 'node:path';
import {gunzipSync} from 'node:zlib';
import {fileURLToPath} from 'node:url';
import {serveWebsite} from './viewer/serve-website.mjs';
import {open} from './viewer/server.mjs';

const site=path.dirname(fileURLToPath(import.meta.url));
const root=path.join(site,'static');
const config=JSON.parse(readFileSync(path.join(site,'vercel.json')));
// Enough of Vercel's address syntax for the patterns above: ":name", ":name(a|b)" and "(.*)".
const compile=source=>{
  const names=[];
  const text=source.replace(/:(\w+)(\([^)]*\))?/g,(_,name,choices)=>{names.push(name);return choices??'([^/]+)';});
  return {names,pattern:new RegExp('^'+text+'$')};
};
const rewrites=config.rewrites.map(rule=>({...rule,...compile(rule.source)}));
const headers=config.headers.map(rule=>({...rule,...compile(rule.source)}));
const host=createServer((req,res)=>{
  const address=decodeURIComponent(new URL(req.url,'http://host').pathname);
  if(!['GET','HEAD'].includes(req.method))return res.writeHead(405).end();
  const extra=headers.filter(rule=>rule.pattern.test(address)).flatMap(rule=>rule.headers);
  const write=res.writeHead.bind(res);
  res.writeHead=(status,base={})=>write(status,{...base,...Object.fromEntries(extra.map(({key,value})=>[key,value]))});
  if(address.split('/').includes('..'))return res.writeHead(404).end();
  const direct=address.endsWith('/')?address+'index.html':address;
  if(serveWebsite(req,res,root,direct.slice(1)))return;
  for(const rule of rewrites){
    const found=rule.pattern.exec(address);
    if(!found)continue;
    const target=rule.names.reduce((text,name,i)=>text.replace(':'+name,found[i+1]),rule.destination);
    if(serveWebsite(req,res,root,target.slice(1)))return;
  }
  res.writeHead(404,{'Content-Type':'text/html; charset=utf-8'}).end(readFileSync(path.join(root,'404.html')));
});
const wanted=process.argv.indexOf('--host');
await new Promise(resolve=>host.listen(wanted>0?Number(process.argv[wanted+1]):0,'127.0.0.1',resolve));
const base='http://127.0.0.1:'+host.address().port;
if(wanted>0)console.log(base);
else{
  const fail=text=>{throw new Error(text);};
  const read=async(from,address)=>{
    const response=await fetch(from+address);
    if(response.status!==200)fail(`${address} answered ${response.status}`);
    return Buffer.from(await response.arrayBuffer());
  };
  const app=await open();
  try{
    const pages=['/','/decide.html','/live','/film.html','/study.html','/lab.html','/experiment.html','/research.html','/legacy/'];
    const recordings=JSON.parse(await read(base,'/api/pilot'));
    if(recordings.length!==28)fail(`${recordings.length} recordings, 28 expected`);
    const answers=['/api/setup','/api/cube-placement/setup','/api/pilot','/api/workspace','/api/activity',
      ...recordings.map(({id,category})=>`/api/${category==='ineligible'?'ineligible':'pair'}/${id}`)];
    for(const address of [...pages,...answers])
      if(!(await read(base,address)).equals(await read(app.url,address)))fail(`${address} differs from the local site`);
    // Every shape in the compressed models must hold the same bytes as the original.
    const shapes=glb=>{
      const size=glb.readUInt32LE(12),model=JSON.parse(glb.subarray(20,20+size)),data=glb.subarray(28+size);
      const views=model.accessors.map(({bufferView,...rest})=>{
        const view=model.bufferViews[bufferView];
        return [rest,createHash('sha256').update(data.subarray(view.byteOffset??0,(view.byteOffset??0)+view.byteLength)).digest('hex')];
      });
      return JSON.stringify([views,model.meshes,model.nodes,model.scenes]);
    };
    const models=readdirSync(path.join(root,'panda-assets')).filter(name=>name.endsWith('.gz')).map(name=>name.slice(0,-3));
    if(models.length!==11)fail(`${models.length} models, 11 expected`);
    for(const name of models){
      const packed=gunzipSync(await read(base,`/panda-assets/${name}.gz`)),original=await read(app.url,'/panda-assets/'+name);
      if(name==='table.glb'?shapes(packed)!==shapes(original):!packed.equals(original))fail(`${name} changed when it was compressed`);
    }
    const response=await fetch(base+'/');
    const policy=response.headers.get('content-security-policy');
    for(const page of pages)
      for(const [,code] of (await read(base,page)).toString().matchAll(/<script(?![^>]*\ssrc=)[^>]*>([\s\S]*?)<\/script>/g)){
        const hash=createHash('sha256').update(code.replaceAll('\r\n','\n')).digest('base64');
        if(!policy.includes(`'sha256-${hash}'`))fail(`${page} has an inline script the policy would block`);
      }
    if((await fetch(base+'/no-such-page')).status!==404)fail('A missing page did not answer 404');
    const part=await fetch(base+'/field/flagship.mp4',{headers:{Range:'bytes=0-99'}});
    if(part.status!==206)fail('Video seeking is not available');
    console.log(`${pages.length} pages and ${answers.length} saved answers match the local site. ${models.length} compressed models keep every shape.`);
  }finally{await app.close();host.close();}
}
