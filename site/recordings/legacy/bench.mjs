import {
  ACESFilmicToneMapping, BoxGeometry, BufferGeometry, Color, DirectionalLight, Group, HemisphereLight, Line,
  LineBasicMaterial, Mesh, MeshStandardMaterial, PCFShadowMap, PerspectiveCamera, PlaneGeometry, Scene,
  Vector3, WebGLRenderer
} from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';

const query = id => document.getElementById(id);
const labels = {no_recovery:'No recovery',fixed_retry:'Fixed retry',carry_and_place:'Carry and place'};
const stage = query('stage');
const slider = query('timeline');
const pick = query('method');
const grid = query('canvas-box');
const BOUND = 200;
const SCALE = {paper:'#a7b5b8',bench:'#667578',floor:'#899a9e',source:'#c85d48',target:'#4a9a82',baseline:'#ff9972',compare:'#9aceff'};
const lens = new PerspectiveCamera(32,1,.03,12);
lens.up.set(0,0,1);
let engine;
let rigs;
let benchSize;
let journey;
let runs;
let take=0;
let request=0;
let drawing=0;
let pausedStart=0;
let detail=false;
let showPaths=false;
let terminal=false;
const models=new Map();
const finishes=new Map();

const place=(object, pos, q) => {
  object.position.set(...pos);
  object.quaternion.set(q[1],q[2],q[3],q[0]).normalize();
};
const read = async url => {
  const result=await fetch(url);
  if(!result.ok) throw new Error('Saved input unavailable: '+url);
  return result.json();
};
const loader = new GLTFLoader();
function asset(name) {
  if(!models.has(name))models.set(name,loader.loadAsync('/api/cube-placement/'+name).then(x=>x.scene));
  return models.get(name);
}
function item(color,roughness=.71,metalness=0) {
  return new MeshStandardMaterial({color,roughness,metalness});
}
const tableFinish=item(SCALE.bench,.86);
const floorFinish=item(SCALE.floor,.96);
const cubeGeometry=new BoxGeometry(.04,.04,.04);
const sourceFinish=item(SCALE.source,.65);
const targetFinish=item(SCALE.target,.65);
const floorGeometry=new PlaneGeometry(20,20);
const traces = [new LineBasicMaterial({color:SCALE.baseline,transparent:true,opacity:.82}),new LineBasicMaterial({color:SCALE.compare,transparent:true,opacity:.82})];
const benchCamera={eye:[.91,-.86,.79],focus:[-.23,.028,.263],vertical:32};
const gripperCamera={eye:[.60,-.44,.57],focus:[.055,.035,.13],vertical:35};
const zUp=new Vector3(0,0,1);

function matteFinish(material) {
  if(!material.isMeshStandardMaterial)return material;
  if(!finishes.has(material)) {
    const matte=material.clone();
    matte.roughness=Math.max(.56,material.roughness);
    finishes.set(material,matte);
  }
  return finishes.get(material);
}
function polishedRobot(model) {
  const copy=model.clone(true);
  copy.traverse(node=>{
    if (!node.isMesh) return;
    node.material=Array.isArray(node.material) ? node.material.map(matteFinish) : matteFinish(node.material);
    node.castShadow=true;
    node.receiveShadow=true;
  });
  return copy;
}

async function mountBench(rig, index) {
  const scene=new Scene();
  scene.background=new Color(SCALE.paper);
  const mat=new HemisphereLight(0xeaf4f8,0xa4ada9,1.95);
  const key=new DirectionalLight(0xfff4e8,1.22);
  const fill=new DirectionalLight(0xe4f2ff,.64);
  key.position.set(.10,-1.24,1.85);
  key.target.position.set(-.28,.02,0);
  fill.position.set(-.8,.95,.8);
  key.castShadow=true;
  key.shadow.mapSize.set(1024,1024);
  Object.assign(key.shadow.camera,{left:-.78,right:.78,top:.78,bottom:-.78,near:.05,far:4});
  key.shadow.bias=-.00018;
  key.shadow.normalBias=.008;
  key.shadow.radius=4;
  scene.add(mat,key,key.target,fill);
  const floor=new Mesh(floorGeometry,floorFinish);
  floor.position.z=rig.table.position[2]-.013;
  floor.receiveShadow=true;
  scene.add(floor);
  const table=new Group();
  table.position.set(...rig.table.position);
  table.rotation.z=rig.table.yaw;
  table.scale.setScalar(rig.table.scale);
  const tableMesh=(await asset(rig.table.asset)).clone(true);
  tableMesh.traverse(node=>{
    if(!node.isMesh)return;
    node.material=tableFinish;
    node.receiveShadow=true;
    node.material=Array.isArray(node.material) ? node.material.map(matteFinish) : matteFinish(node.material);
    node.castShadow=true;
  });
  table.add(tableMesh);
  const arm=rig.arm.map(()=>new Group());
  const fingers=rig.fingers.map(()=>new Group());
  const source=new Mesh(cubeGeometry,sourceFinish);
  const target=new Mesh(cubeGeometry,targetFinish);
  for(const cube of [source,target]) {
    cube.castShadow=true;
    cube.receiveShadow=true;
  }
  const path=new Line(new BufferGeometry(),traces[index]);
  path.frustumCulled=false;
  scene.add(table,...arm,...fingers,source,target,path);
  const attach=async(node,{asset:name,xyz,rpy,scale})=>{
    const mesh=polishedRobot(await asset(name));
    mesh.position.set(...xyz);
    mesh.rotation.set(...rpy,'ZYX');
    mesh.scale.set(...scale);
    node.add(mesh);
  };
  await Promise.all([
    ...arm.flatMap((link,i)=>rig.arm[i].map(visual=>attach(link,visual))),
    ...fingers.flatMap((finger,i)=>rig.fingers[i].map(visual=>attach(finger,visual)))
  ]);
  return {scene,arm,fingers,source,target,path,key};
}
function setTrace(bench, run) {
  if (bench.pathKey===run.method) return;
  bench.pathKey=run.method;
  bench.path.geometry.dispose();
  bench.path.geometry=new BufferGeometry().setFromPoints(run.frames.map(f=>new Vector3(...f.source)));
}
function paint(bench,run,frame) {
  const pose=run.frames[frame];
  const rotation=pose.orientation_wxyz;
  bench.arm.forEach((node,i)=>place(node,pose.arm[i],rotation.arm[i]));
  bench.fingers.forEach((node,i)=>place(node,pose.fingers[i],rotation.fingers[i]));
  place(bench.source,pose.source,rotation.source);
  place(bench.target,pose.target,rotation.target);
  if(showPaths)setTrace(bench,run);
  bench.path.visible=showPaths&&frame>0;
  bench.path.geometry.setDrawRange(0,frame+1);
}
function configureCamera(hw,height) {
  const preset=detail?gripperCamera:benchCamera;
  lens.aspect=hw/height;
  const nominal=Math.tan(preset.vertical*Math.PI/360);
  lens.fov=Math.atan(nominal*Math.max(1,1.18/lens.aspect))*360/Math.PI;
  lens.position.set(...preset.eye);
  lens.up.copy(zUp);
  lens.lookAt(...preset.focus);
  lens.updateProjectionMatrix();
}
function draw() {
  drawing=0;
  if(terminal)return;
  const width=Math.max(2,Math.floor(grid.clientWidth));
  const height=Math.max(2,Math.floor(grid.clientHeight));
  if (benchSize?.[0]!==width || benchSize?.[1]!==height) {
    benchSize=[width,height];
    engine.setSize(width,height,false);
  }
  const split=Math.floor(width/2);
  for(const [i,bench] of rigs.entries()) {
    const run=runs[i===0?'no_recovery':pick.value];
    paint(bench,run,Math.min(take,run.controls));
    const w=i===0?split:width-split;
    const left=i===0?0:split;
    configureCamera(w,height);
    engine.setViewport(left,0,w,height);
    engine.setScissor(left,0,w,height);
    engine.render(bench.scene,lens);
  }
}
function render() {
  if (!drawing && !terminal) drawing=requestAnimationFrame(draw);
}
function describe(run,t) {
  const f=run.task_states[t];
  const attempt=run.carry_attempt;
  if (f.success) return [t<take?'Stacked · terminal frame held':'Stack complete','success'];
  if (t===run.controls) return ['Control limit · no stack','failure'];
  if (attempt && t>=attempt.start_step && t<attempt.end_step){
    const phases=[['raise','Recovery · raising'],['carry','Recovery · transporting'],['lower','Recovery · lowering'],['release','Recovery · release command']];
    return [phases.filter(([phase])=>t>=attempt.stages[phase]).at(-1)[1],'recovery'];
  }
  if(f.grasped)return [t>=run.first_lift_frame?'Lifted · target pending':'Cube grasped','motion'];
  if(t===22) return ['Push applied on this control','motion'];
  return ['Approaching source','motion'];
}
function annotate(run, textId, gapId, countId) {
  const t=Math.min(take,run.controls);
  const [description,kind]=describe(run,t);
  const label=query(textId);
  label.textContent=description;
  label.dataset.kind=kind;
  const gap=journey.method_summaries[run.method].observed_gap_cm[t];
  query(gapId).textContent=gap.toFixed(1)+' cm to target';
  query(countId).textContent='Frame '+t+' / '+run.controls;
}
function plot(other) {
  const px = i => 42+i*2.51;
  const py = y => 115-y*1.86;
  const line = (run,stroke,dash) => {
    const data=journey.method_summaries[run.method].observed_gap_cm;
    const points=data.slice(0,Math.min(take,run.controls)+1).map((n,i)=>
      px(i).toFixed(1)+','+py(n).toFixed(1)).join(' ');
    return '<polyline fill="none" stroke="'+stroke+'" stroke-width="2.2" stroke-dasharray="'+dash+'" points="'+points+'"/>';
  };
  query('plot').innerHTML=[0,15,30,45,55].map(n=>
    '<path d="M41 '+py(n)+'H544" stroke="#53636a" stroke-width="1"/><text x="5" y="'+(py(n)+4)+'">'+n+'</text>').join('')+
    [0,50,100,150,200].map(i=>'<text x="'+px(i)+'" y="135" text-anchor="middle">'+(i/20)+'s</text>').join('')+
    '<path d="M'+px(take)+' 9V116" stroke="#becbd0" stroke-width="1"/>'+
    line(runs.no_recovery,'#f4f5f1','')+line(other,'#99c5ea','5 3');
}
function setControl(index) {
  take=index;
  const other=runs[pick.value];
  slider.value=String(take);
  const seconds=(take/20).toFixed(2);
  query('time').textContent=seconds+' / 10.00 s';
  slider.setAttribute('aria-valuetext',seconds+' seconds, frame '+take);
  query('title-other').textContent=labels[other.method];
  query('other-key').textContent='┄ '+labels[other.method];
  annotate(runs.no_recovery,'status-base','base-gap','base-count');
  annotate(other,'status-other','other-gap','other-count');
  for (const e of query('events').children) {
    if (+e.dataset.jump===take)e.setAttribute('aria-current','true');else e.removeAttribute('aria-current');
  }
  plot(other);
  render();
}
function stop() {
  if (request) cancelAnimationFrame(request);
  request=0;
  query('play').textContent='Play';
}
function jump(n) {
  stop();
  setControl(n);
}
function play() {
  if(request)return stop();
  if(take===BOUND)setControl(0);
  pausedStart=take;
  query('play').textContent='Pause';
  let start;
  const update=now=>{
    start??=now;
    const next=Math.min(BOUND, pausedStart+Math.floor((now-start)/50));
    if(next!==take)setControl(next);
    if(next===BOUND)stop(); else request=requestAnimationFrame(update);
  };
  request=requestAnimationFrame(update);
}
async function init() {
  const [raw, setup, derived]=await Promise.all([read('/owner-run.json'),read('/api/cube-placement/setup'),read('/journey.json')]);
  if(raw.run_id!=='9d1eda29c669'||raw.run_id!==derived.run_id||raw.control_hz!==20||raw.control_limit!==BOUND)throw new Error('Unexpected saved run identity');
  journey=derived;
  runs=Object.fromEntries(raw.surfaces[0].runs.map(run=>[run.method,run]));
  engine=new WebGLRenderer({canvas:stage,antialias:true,alpha:false,powerPreference:'high-performance'});
  engine.setPixelRatio(1);
  engine.setScissorTest(true);
  engine.toneMapping=ACESFilmicToneMapping;
  engine.toneMappingExposure=1;
  engine.shadowMap.enabled=true;
  engine.shadowMap.type=PCFShadowMap;
  rigs=await Promise.all([mountBench(setup.panda_rig,0),mountBench(setup.panda_rig,1)]);
  const stopOnHide=()=>{if(document.hidden)stop();};
  document.addEventListener('visibilitychange',stopOnHide);
  const resize=new ResizeObserver(render);
  resize.observe(grid);
  stage.addEventListener('webglcontextlost',()=>{
    terminal=true;stop();query('load').hidden=false;
    query('load').textContent='3D context lost. Download the saved run or reload the replay.';
  });
  window.addEventListener('pagehide',()=>{
    terminal=true;
    stop();
    cancelAnimationFrame(drawing);
    resize.disconnect();
    document.removeEventListener('visibilitychange',stopOnHide);
    const assets=new Set();
    for (const bench of rigs) {
      bench.scene.traverse(node=>{
        if(node.geometry)assets.add(node.geometry);
        for(const material of [node.material].flat().filter(Boolean)){
          assets.add(material);
          for(const v of Object.values(material))if(v?.isTexture)assets.add(v);
        }
      });
      bench.key.shadow.dispose();
    }
    const bitmaps=new Set();
    for(const resource of assets){
      if(resource.isTexture&&resource.source?.data instanceof ImageBitmap)bitmaps.add(resource.source.data);
      resource.dispose();
    }
    for(const bitmap of bitmaps)bitmap.close();
    models.clear();
    engine.dispose();
    engine.forceContextLoss();
  },{once:true});
  query('experiment').hidden=false;
  query('load').hidden=true;
  function buildEvents() {
    const matches = pick.value === 'carry_and_place';
    const other = runs[pick.value];
    const slots = journey.milestones.filter(([frame]) => matches || frame <= 58);
    if (other.alerts.length) slots.push([other.alerts[0], 'First detector alert']);
    slots.sort(([a],[b])=>a-b);
    query('events').replaceChildren();
    for(const [value,name] of slots) {
    const e=document.createElement('button');
    e.type='button';
    e.dataset.jump=value;
    e.textContent=name+' ';
    const time=document.createElement('small');
    time.textContent=(value/20).toFixed(2)+'s';
    e.append(time);
    e.addEventListener('click',()=>jump(value));
    query('events').append(e);
  }
  }
  buildEvents();
  slider.addEventListener('input',()=>jump(+slider.value));
  query('restart').addEventListener('click',()=>jump(0));
  query('play').addEventListener('click',play);
  pick.addEventListener('change',()=>{
    buildEvents();
    query('intro-copy').textContent=pick.value==='fixed_retry' ? 'In this run, fixed retry follows the same trajectory as no recovery.' : 'Both branches lift the cube. One switches to a recovery action and completes the stack.';
    setControl(take);
  });
  query('detail').addEventListener('click',event=>{
    detail=!detail;
    event.currentTarget.setAttribute('aria-pressed',String(detail));
    query('camera-caption').textContent=detail?'Matched gripper camera · close view':'Matched bench camera';
    render();
  });
  query('trails').addEventListener('click',event=>{
    showPaths=!showPaths;
    event.currentTarget.setAttribute('aria-pressed',String(showPaths));
    render();
  });
  setControl(0);
  window.replayState=()=>[['no_recovery',take],[pick.value,Math.min(take,runs[pick.value].controls)]];
}
init().catch(error=>{query('load').textContent='Replay unavailable. The saved run can still be downloaded.'; console.error(error);});

