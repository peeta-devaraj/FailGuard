// Rebuilds the arm from its recorded joint angles. The link offsets come from the robot's URDF.
const JOINTS=[[0,0,.333,0],[0,0,0,-1],[0,-.316,0,1],[.0825,0,0,1],[-.0825,.384,0,-1],[0,0,0,1],[.088,0,0,1]];
const S=Math.SQRT1_2;
const times=([w,x,y,z],[a,b,c,d])=>[w*a-x*b-y*c-z*d,w*b+x*a+y*d-z*c,w*c-x*d+y*a+z*b,w*d+x*c-y*b+z*a];
const add=(p,[w,x,y,z],[a,b,c])=>{
  const i=2*(y*c-z*b),j=2*(z*a-x*c),k=2*(x*b-y*a);
  return [p[0]+a+w*i+y*k-z*j,p[1]+b+w*j+z*i-x*k,p[2]+c+w*k+x*j-y*i];
};
const spin=angle=>[Math.cos(angle/2),0,0,Math.sin(angle/2)];

export function armPose(q){
  let at=[-.615,0,0],turn=[1,0,0,0];
  const arm=[at],facing=[turn];
  JOINTS.forEach(([x,y,z,roll],index)=>{
    at=add(at,turn,[x,y,z]);
    turn=times(times(turn,[roll?S:1,roll*S,0,0]),spin(q[index]));
    arm.push(at);facing.push(turn);
  });
  at=add(at,turn,[0,0,.107]);
  turn=times(turn,spin(-Math.PI/4));
  arm.push(at);facing.push(turn);
  return {arm,fingers:[add(at,turn,[0,q[7],.0584]),add(at,turn,[0,-q[8],.0584])],facing,jaws:[turn,turn]};
}

// One case file holds the frames every choice shares, then each distinct run's own frames.
export function readCase(buffer,{shared,frames},scale){
  const values=new Int16Array(buffer),wide=scale.length;
  const pose=row=>{
    const v=scale.map((by,index)=>values[row*wide+index]/by);
    const {arm,fingers,facing,jaws}=armPose(v);
    return {arm,fingers,source:v.slice(9,12),target:v.slice(16,19),
      orientation_wxyz:{arm:facing,fingers:jaws,source:v.slice(12,16),target:v.slice(19,23)}};
  };
  const start=Array.from({length:shared},(_,row)=>pose(row));
  let from=shared;
  return frames.map(count=>{
    const own=from;
    from+=count;
    let run;
    return ()=>run??=[...start,...Array.from({length:count},(_,row)=>pose(own+row))];
  });
}
