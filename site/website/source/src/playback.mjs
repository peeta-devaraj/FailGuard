export const METHODS = ['no_recovery','fixed_retry','dqn_seed_1'];
export const LABELS = {no_recovery:'No recovery',fixed_retry:'Fixed retry',dqn_seed_1:'Frozen DQN · seed 1'};
export const SIGNALS = [
  {key:'ensemble_score',label:'Ensemble',color:'#527fc0'},
  {key:'volatility_score',label:'Volatility',color:'#b96a34'},
  {key:'failure_classifier_score',label:'Classifier',color:'#8c6ab6'},
  {key:'combined',label:'Combined alert score',color:'#167b70'},
];
export function frameAt(seconds, frames, hz=20) {
  return Math.max(0,Math.min(frames-1,Math.floor((seconds+1e-6)*hz)));
}
export function mediaTarget(seconds,duration,hz=20) {
  return Math.max(0,Math.min(seconds,Math.max(0,duration-1/hz)));
}
export function replaceMethod(pair,index,value) {
  if(!METHODS.includes(value)) throw new Error('Unknown recorded method');
  const next=[...pair];
  if(next[1-index]===value) next[1-index]=next[index];
  next[index]=value; return next;
}
export function filterCases(cases,family='all',severity='all') {
  return cases.filter(c=>(family==='all'||c.family===family)&&(severity==='all'||c.severity===severity));
}
export function causalPath(points,key,seconds,width=900,height=120,cap=4) {
  let path='',open=false;
  for(const p of points) {
    if(p.video_s>seconds+1e-6) break;
    const value=p.ratios[key];
    if(value===null||!Number.isFinite(value)){open=false;continue;}
    const x=p.video_s/10*width,y=height-Math.min(cap,Math.max(0,value))/cap*height;
    path+=`${open?'L':'M'}${x.toFixed(2)},${y.toFixed(2)} `;open=true;
  }
  return path.trim();
}
export function formatTime(time) { return `${Math.max(0,time).toFixed(2)}s`; }
export function percentage(value) { return `${(value*100).toFixed(1)}%`; }
