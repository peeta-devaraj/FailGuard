import {
  ACESFilmicToneMapping, BoxGeometry, BufferGeometry, CanvasTexture, Color, DirectionalLight, Group, HemisphereLight, Line,
  DoubleSide, LineBasicMaterial, Mesh, MeshBasicMaterial, MeshStandardMaterial, PCFShadowMap, PerspectiveCamera, PlaneGeometry, RingGeometry, Scene,
  Vector3, WebGLRenderer
} from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';

const SCALE = {paper:'#a4aeb1',bench:'#525e62',floor:'#77878c',source:'#dd4d29',target:'#45a6a3',baseline:'#e36735',compare:'#67c8dd'};
const lens = new PerspectiveCamera(32,1,.03,12);
lens.up.set(0,0,1);
const models=new Map();
const finishes=new Map();
const place=(object, pos, q) => {
  object.position.set(...pos);
  object.quaternion.set(q[1],q[2],q[3],q[0]).normalize();
};
const loader = new GLTFLoader();
function asset(name) {
  if(!models.has(name))models.set(name,loader.loadAsync('/api/cube-placement/'+name).then(x=>x.scene));
  return models.get(name);
}
function item(color,roughness=.71,metalness=0) {
  return new MeshStandardMaterial({color,roughness,metalness});
}
const tableFinish=item(SCALE.bench,.62,.19);
const floorFinish=item(SCALE.floor,.96);
const cubeGeometry=new BoxGeometry(.04,.04,.04);
const sourceFinish=item(SCALE.source,.47);
const targetFinish=item(SCALE.target,.57);
const floorGeometry=new PlaneGeometry(20,20);
const contactGeometry=new PlaneGeometry(.14,.14);
const traces = [new LineBasicMaterial({color:SCALE.baseline,transparent:true,opacity:.82}),new LineBasicMaterial({color:SCALE.compare,transparent:true,opacity:.82})];
const benchCamera={eye:[.88,-.91,.73],focus:[-.21,.076,.223],vertical:35.3};
const zUp=new Vector3(0,0,1);
const inspectionFocus=new Vector3();
const inspectionEye=new Vector3();

function shadowTexture() {
  const tile=document.createElement('canvas');
  tile.width=tile.height=64;
  const ctx=tile.getContext('2d');
  const fade=ctx.createRadialGradient(32,32,4,32,32,31);
  fade.addColorStop(0,'rgba(8,18,22,.72)');
  fade.addColorStop(.5,'rgba(8,18,22,.32)');
  fade.addColorStop(1,'rgba(8,18,22,0)');
  ctx.fillStyle=fade;
  ctx.fillRect(0,0,64,64);
  return new CanvasTexture(tile);
}

function matteFinish(material) {
  if(!material.isMeshStandardMaterial)return material;
  if(!finishes.has(material)) {
    const matte=material.clone();
    matte.roughness=Math.max(.43,material.roughness*.82);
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

async function mountBench(rig, index, contactMap) {
  const scene=new Scene();
  scene.background=new Color(SCALE.paper);
  const mat=new HemisphereLight(0xe8f1f4,0xa4ada9,1.65);
  const key=new DirectionalLight(0xffecd9,1.32);
  const fill=new DirectionalLight(0xd7ebff,.91);
  key.position.set(.02,-.68,2.45);
  key.target.position.set(-.28,.02,0);
  fill.position.set(-.8,.95,.8);
  key.castShadow=true;
  key.shadow.mapSize.set(1536,1536);
  Object.assign(key.shadow.camera,{left:-.78,right:.78,top:.78,bottom:-.78,near:.05,far:4});
  key.shadow.bias=-.00018;
  key.shadow.normalBias=.004;
  key.shadow.radius=3;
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
  const contacts=[source,target].map(() => new Mesh(contactGeometry,
    new MeshBasicMaterial({map:contactMap,transparent:true,depthWrite:false,opacity:.78})));
  const path=new Line(new BufferGeometry(),traces[index]);
  path.frustumCulled=false;
  const eventRing=new Mesh(new RingGeometry(.033,.035,48),
    new MeshBasicMaterial({color:'#ffcc73',side:DoubleSide,transparent:true,opacity:.94}));
  scene.add(table,...arm,...fingers,source,target,path,eventRing,...contacts);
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
  return {scene,arm,fingers,source,target,path,key,contacts,eventRing};
}
function setTrace(bench, run) {
  if (bench.pathKey===run.id) return;
  bench.pathKey=run.id;
  bench.path.geometry.dispose();
  bench.path.geometry=new BufferGeometry().setFromPoints(run.frames.map(f=>new Vector3(...f.source)));
}
function paint(bench,run,frame,showPaths,eventCues) {
  const pose=run.frames[frame];
  const rotation=pose.orientation_wxyz;
  bench.arm.forEach((node,i)=>place(node,pose.arm[i],rotation.arm[i]));
  bench.fingers.forEach((node,i)=>place(node,pose.fingers[i],rotation.fingers[i]));
  place(bench.source,pose.source,rotation.source);
  place(bench.target,pose.target,rotation.target);
  for (const [i,position] of [pose.source,pose.target].entries()) {
    const mesh=bench.contacts[i];
    mesh.position.set(position[0],position[1],.0017+i*.0001);
    const height=Math.max(0,position[2]-.02);
    mesh.material.opacity=Math.max(0,.60-height*7.5);
    mesh.scale.setScalar(.78+height);
  }
  if(showPaths)setTrace(bench,run);
  bench.path.visible=showPaths&&frame>0;
  bench.path.geometry.setDrawRange(0,frame+1);
  const eventFrame=run.attempt?.frame+1;
  bench.eventRing.visible=Boolean(eventCues&&(run.attempt?.applied_substeps||run.attempt?.applied_controls)
    &&frame>=eventFrame&&frame<=eventFrame+9);
  if(bench.eventRing.visible)bench.eventRing.position.set(pose.source[0],pose.source[1],pose.source[2]-.018);
}
function configureCamera(hw,height,pose) {
  lens.aspect=hw/height;
  const nominal=Math.tan((pose?33:benchCamera.vertical)*Math.PI/360);
  lens.fov=Math.atan(nominal*Math.max(1,1.18/lens.aspect))*360/Math.PI;
  lens.up.copy(zUp);
  if(pose){
    const [x,y,z]=pose.source;
    const [a,b]=pose.fingers;
    const side=a[1]-b[1]>0?1:-1;
    const axisX=side*(a[1]-b[1]);
    const axisY=side*(b[0]-a[0]);
    const length=Math.hypot(axisX,axisY)||1;
    inspectionFocus.set(x,y,z+.027);
    inspectionEye.set(.26*axisX/length,.26*axisY/length-.065,.11).add(inspectionFocus);
    lens.position.copy(inspectionEye);
    lens.lookAt(inspectionFocus);
  }else{
    lens.position.set(...benchCamera.eye);
    lens.lookAt(...benchCamera.focus);
  }
  lens.updateProjectionMatrix();
}

export async function createBench(canvas, container, rig, {single=false}={}) {
  const engine = new WebGLRenderer({canvas, antialias:true, powerPreference:'high-performance'});
  engine.setPixelRatio(1);
  engine.toneMapping = ACESFilmicToneMapping;
  engine.shadowMap.enabled = true;
  engine.shadowMap.type = PCFShadowMap;
  const contactMap=shadowTexture();
  let benches;
  try {
    benches=single?[await mountBench(rig,0,contactMap)]
      :await Promise.all([mountBench(rig,0,contactMap), mountBench(rig,1,contactMap)]);
  } catch (error) {
    contactMap.dispose();
    engine.dispose();
    engine.forceContextLoss();
    models.clear();
    throw error;
  }
  let size = [];
  let disposed = false;
  const context=engine.getContext();
  const limit=context.getParameter(context.MAX_VIEWPORT_DIMS);
  const renderLimit=context.getParameter(context.MAX_RENDERBUFFER_SIZE);
  let metrics;
  const samples=[];
  const requests=new Vector3();
  const supported=1920<=Math.min(limit[0],renderLimit)&&1080<=Math.min(limit[1],renderLimit);
  return {
    draw(pair, frame, detail, paths, quality='balanced', fullscreen=false, eventCues=true) {
      if (disposed) return;
      const begin=performance.now();
      const css=canvas.getBoundingClientRect();
      const cssW=Math.max(2,Math.round(css.width));
      const cssH=Math.max(2,Math.round(css.height));
      const fullHD=fullscreen&&quality==='high'&&supported;
      const desired=quality==='high'?Math.min(2,Math.max(1.5,devicePixelRatio)):1;
      const scale=Math.min(desired,1920/cssW,1080/cssH,limit[0]/cssW,limit[1]/cssH,
        renderLimit/cssW,renderLimit/cssH);
      const w=fullHD?1920:Math.max(2,Math.floor(cssW*scale));
      const h=fullHD?1080:Math.max(2,Math.floor(cssH*scale));
      if (size[0] !== w || size[1] !== h) {
        size = [w, h];
        engine.setSize(w, h, false);
      }
      const split=Math.floor(w/2);
      engine.setScissorTest(true);
      for (const [i,bench] of benches.entries()){
        const run=pair.runs[i];
        const data={...run,id:pair.id+'-'+run.id};
        const local=Math.min(frame,run.frames.length-1);
        paint(bench,data,local,paths,eventCues&&frame===local);
        const view=single?[0,0,w,h]:[i===0?0:split,0,i===0?split:w-split,h];
        configureCamera(view[2],view[3],detail?data.frames[local]:null);
        engine.setViewport(...view);
        engine.setScissor(...view);
        engine.render(bench.scene,lens);
      }
      engine.getDrawingBufferSize(requests);
      metrics={quality,fullscreen,fullHDSupported:supported,css:[cssW,cssH],
        buffer:[context.drawingBufferWidth,context.drawingBufferHeight],engineBuffer:[requests.x,requests.y],
        browserDpr:devicePixelRatio,rendererPixelRatio:engine.getPixelRatio(),
        antialias:context.getContextAttributes()?.antialias??false,msaaSamples:context.getParameter(context.SAMPLES),
        webgl2:context instanceof WebGL2RenderingContext,meshes:engine.info.memory.geometries,
        textures:engine.info.memory.textures};
      samples.push(performance.now()-begin);
      if(samples.length>240)samples.shift();
    },
    metrics(){return {...metrics,submitMs:[...samples]};},
    resetSampling(){samples.length=0;},
    gpu() {
      const gl = engine.getContext();
      const driver = gl.getExtension('WEBGL_debug_renderer_info');
      return driver ? gl.getParameter(driver.UNMASKED_RENDERER_WEBGL) : '';
    },
    dispose() {
      if (disposed) return;
      disposed=true;
      const resources = new Set();
      for(const bench of benches){
        bench.scene.traverse(node => {
          if (node.geometry) resources.add(node.geometry);
          for (const material of [node.material].flat().filter(Boolean)) {
            resources.add(material);
            for (const value of Object.values(material)) if (value?.isTexture) resources.add(value);
          }
        });
        bench.key.shadow.dispose();
      }
      const bitmaps = new Set();
      for (const resource of resources) {
        if (resource.isTexture && resource.source?.data instanceof ImageBitmap) bitmaps.add(resource.source.data);
        resource.dispose();
      }
      for (const bitmap of bitmaps) bitmap.close();
      models.clear();
      finishes.clear();
      engine.dispose();
      engine.forceContextLoss();
      canvas.width = canvas.height = 1;
    }
  };
}
