export const TRACE_CLIP_MM=50;

const vector=value=>Array.isArray(value)&&value.length===3&&value.every(Number.isFinite);
const separation=(a,b)=>vector(a)&&vector(b)?1000*Math.hypot(...a.map((point,i)=>point-b[i])):null;

export function sample(run,index){
  if(index<0||index>run.controls)return null;
  const frame=run.frames[index];
  if(!frame)return null;
  const grasp=frame.native?.is_cubeA_grasped;
  const before=run.frames[index-1];
  return {
    distance:separation(frame.tcp,frame.source),
    jawGap:separation(frame.fingers?.[0],frame.fingers?.[1]),
    grasp:typeof grasp==='boolean'?grasp:null,
    drop:vector(frame.source)&&vector(before?.source)?1000*(before.source[2]-frame.source[2]):null,
    below:vector(frame.tcp)&&vector(frame.source)?1000*(frame.tcp[2]-frame.source[2]):null,
    static:typeof frame.native?.is_cubeA_static==='boolean'?frame.native.is_cubeA_static:null,
    stage:run.stage_events.findLast(event=>event.frame<=index)?.stage??null
  };
}

export function gapText(value){
  return value===null?'unavailable':value.toFixed(1)+' mm';
}

