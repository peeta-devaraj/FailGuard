// Read-only Node verification of the final static bundle. No Python process.
import fs from 'node:fs';
import path from 'node:path';
import http from 'node:http';
import crypto from 'node:crypto';
import assert from 'node:assert/strict';

const root=path.resolve('releases/m11/site');
const out=path.resolve('releases/m11-qualification/static-node-check.json');
const mime={'.html':'text/html','.js':'text/javascript','.css':'text/css','.json':'application/json','.mp4':'video/mp4','.vtt':'text/vtt','.txt':'text/plain'};
const server=http.createServer((req,res)=>{
  const url=new URL(req.url,'http://localhost');
  let relative=decodeURIComponent(url.pathname).replace(/^\/project\//,'').replace(/^\//,'');
  if(!relative)relative='index.html';
  const file=path.resolve(root,relative);
  if(!file.startsWith(root+path.sep)||!fs.existsSync(file)||!fs.statSync(file).isFile()){res.writeHead(404);res.end();return;}
  const size=fs.statSync(file).size;
  res.setHeader('Content-Type',mime[path.extname(file)]??'application/octet-stream');
  res.setHeader('Accept-Ranges','bytes');
  if(req.headers.range){
    const m=/^bytes=(\d+)-(\d*)$/.exec(req.headers.range);
    if(!m){res.writeHead(416);res.end();return;}
    const start=Number(m[1]),end=Math.min(Number(m[2]||size-1),size-1);
    if(start>end||start>=size){res.writeHead(416);res.end();return;}
    res.writeHead(206,{'Content-Range':`bytes ${start}-${end}/${size}`,'Content-Length':end-start+1});
    fs.createReadStream(file,{start,end}).pipe(res);
  }else{res.writeHead(200,{'Content-Length':size});fs.createReadStream(file).pipe(res);}
});
const checks=[];
try{
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
  const origin=`http://127.0.0.1:${server.address().port}`;
  for(const prefix of ['/','/project/']){
    const html=await fetch(origin+prefix).then(r=>{assert.equal(r.status,200);return r.text();});
    const urls=[...html.matchAll(/(?:src|href)=["'](\.\/[^"']+)["']/g)].map(m=>m[1]);
    const manifest=await fetch(origin+prefix+'lab/manifest.json').then(r=>r.json());
    assert.equal(manifest.scenarios.length,2);
    urls.push('lab/manifest.json','lab/demo/en.vtt','lab/demo/transcript.txt','lab/demo/rescue-lab-60s.mp4');
    urls.push(...fs.readdirSync(path.join(root,'lab/scenarios')).filter(n=>n.endsWith('.json')).map(n=>'lab/scenarios/'+n));
    urls.push(...fs.readdirSync(path.join(root,'lab/media')).filter(n=>n.endsWith('.mp4')).map(n=>'lab/media/'+n));
    for(const relative of urls){
      const response=await fetch(new URL(relative,origin+prefix));assert.equal(response.status,200);
      const bytes=Buffer.from(await response.arrayBuffer());
      const local=fs.readFileSync(path.join(root,relative.replace(/^\.\//,'')));
      assert.equal(crypto.createHash('sha256').update(bytes).digest('hex'),crypto.createHash('sha256').update(local).digest('hex'));
      checks.push({prefix,relative,status:response.status,content_type:response.headers.get('content-type')});
    }
    const response=await fetch(origin+prefix+'lab/demo/rescue-lab-60s.mp4',{headers:{Range:'bytes=0-1023'}});
    assert.equal(response.status,206);assert.equal((await response.arrayBuffer()).byteLength,1024);
    checks.push({prefix,relative:'demo byte range',status:206,bytes:1024});
  }
  fs.writeFileSync(out,JSON.stringify({status:'PASS',runtime:'Node HTTP + browser assets; no Python, checkpoint, simulator, API service or rebuild',checks,scope:'Real root/subdirectory resource loads and video byte ranges. Serving does not execute Python. Existing M10 browser and M11 behavior checks are reused.'},null,2)+'\n');
  console.log(JSON.stringify({status:'PASS',checks:checks.length,Python_required:false}));
}finally{await new Promise(resolve=>server.close(resolve));}
