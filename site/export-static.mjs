// Writes the recorded site to static/ as plain files, so it can be hosted without a server.
// Every file is read from the real server first, so the hosted copy holds the same bytes.
// The only exceptions are the 3D models, which are compressed, and the two lines that load them.
// vercel.json maps the Lab's /api/ addresses onto static/saved/.
import {cpSync,copyFileSync,mkdirSync,readFileSync,rmSync,writeFileSync} from 'node:fs';
import path from 'node:path';
import {gzipSync} from 'node:zlib';
import {fileURLToPath} from 'node:url';
import {open} from './viewer/server.mjs';

const site=path.dirname(fileURLToPath(import.meta.url));
const out=path.join(site,'static');
const put=(name,bytes)=>{
  const file=path.join(out,name);
  mkdirSync(path.dirname(file),{recursive:true});
  writeFileSync(file,bytes);
};
rmSync(out,{recursive:true,force:true});
cpSync(path.join(site,'website/dist'),out,{recursive:true});

// The Lab paints the table in one plain colour, so its 3.8 MB of texture images never show. Shapes are untouched.
const withoutTextures=glb=>{
  const size=glb.readUInt32LE(12);
  const model=JSON.parse(glb.subarray(20,20+size));
  const data=glb.subarray(28+size);
  const images=new Set(model.images.map(image=>image.bufferView));
  const moved=new Map(),parts=[];
  let length=0;
  model.bufferViews=model.bufferViews.filter((view,i)=>{
    if(images.has(i))return false;
    moved.set(i,moved.size);
    const bytes=data.subarray(view.byteOffset??0,(view.byteOffset??0)+view.byteLength);
    view.byteOffset=length;
    parts.push(bytes,Buffer.alloc(-bytes.length&3));
    length+=bytes.length+(-bytes.length&3);
    return true;
  });
  for(const accessor of model.accessors)accessor.bufferView=moved.get(accessor.bufferView);
  delete model.images;delete model.textures;delete model.samplers;
  for(const material of model.materials){
    delete material.normalTexture;
    delete material.pbrMetallicRoughness.baseColorTexture;
    delete material.pbrMetallicRoughness.metallicRoughnessTexture;
  }
  model.buffers=[{byteLength:length}];
  let text=Buffer.from(JSON.stringify(model));
  text=Buffer.concat([text,Buffer.alloc(-text.length&3,' ')]);
  const word=(...values)=>{const bytes=Buffer.alloc(values.length*4);values.forEach((value,i)=>bytes.writeUInt32LE(value,i*4));return bytes;};
  return Buffer.concat([word(0x46546c67,2,28+text.length+length,text.length,0x4e4f534a),text,word(length,0x004e4942),...parts]);
};

const app=await open();
const get=async address=>{
  const response=await fetch(app.url+address);
  if(!response.ok)throw new Error(`${address} answered ${response.status}`);
  return Buffer.from(await response.arrayBuffer());
};
try{
  const meshes=Object.keys(JSON.parse(readFileSync(path.join(site,'recordings/scene/fixture-assets.json'))));
  const same=['lab.css','lab.mjs','identity.mjs','admission.mjs','recorder.mjs','managed-window.mjs',
    'bench.css','owner-run.json','journey.json','assets/geist-sans-C_ya05Eu.woff2','assets/geist-mono-BJ0bRpLQ.woff2',
    'three/build/three.module.js','three/build/three.core.js','three/examples/jsm/loaders/GLTFLoader.js',
    'three/examples/jsm/utils/BufferGeometryUtils.js','three/examples/jsm/utils/SkeletonUtils.js'];
  for(const name of same)put(name,await get('/'+name));
  // Hosts rarely compress 3D models, so these are compressed here and unpacked in the browser.
  for(const name of meshes){
    const glb=await get('/'+name);
    put(name+'.gz',gzipSync(name.endsWith('table.glb')?withoutTextures(glb):glb,{level:9}));
  }
  const load="loader.loadAsync('/api/cube-placement/'+name)";
  for(const name of ['bench-scene.mjs','legacy/bench.mjs']){
    const parts=(await get('/'+name)).toString().split(load);
    if(parts.length!==2)throw new Error(`${name} loads its models in a new way`);
    put(name,parts.join(`fetch('/'+name+'.gz').then(response=>{
    if(!response.ok)throw new Error('A 3D model could not be loaded.');
    return new Response(response.body.pipeThrough(new DecompressionStream('gzip'))).arrayBuffer();
  }).then(bytes=>loader.parseAsync(bytes,''))`));
  }
  put('live.html',await get('/live'));
  put('legacy/index.html',await get('/legacy/'));
  for(const name of ['setup','pilot','workspace','activity'])put(`saved/${name}.json`,await get('/api/'+name));
  const pilot=JSON.parse(await get('/api/pilot'));
  for(const {id,category} of Array.isArray(pilot)?pilot:pilot.runs){
    const kind=category==='ineligible'?'ineligible':'pair';
    put(`saved/${kind}/${id}.json`,await get(`/api/${kind}/${id}`));
  }
}finally{await app.close();}
copyFileSync(path.join(site,'recordings/three/LICENSE'),path.join(out,'three/LICENSE'));
copyFileSync(path.join(site,'recordings/scene/panda-assets/LICENSE.md'),path.join(out,'panda-assets/LICENSE.md'));
for(const name of ['react','react-dom','scheduler'])
  cpSync(path.join(site,'../licenses/npm',name),path.join(out,'licenses/npm',name),{recursive:true});
for(const name of ['LICENSE','NOTICE','THIRD_PARTY_NOTICES.md'])copyFileSync(path.join(site,'..',name),path.join(out,name));
console.log('static/ is ready');
