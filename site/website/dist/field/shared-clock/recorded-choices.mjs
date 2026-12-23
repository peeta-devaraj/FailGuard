// The ten recorded choices of the 288-case study, in the order cases.json lists them.
export const CHOICES=[
  {key:'unprotected',name:'Leave it alone',how:'The policy carries on without help.'},
  {key:'reference',name:'Fixed rule, on the alarm',how:'Regrasp if it can, otherwise realign.'},
  {key:'alternate',name:'Geometry rule, on the alarm',how:'Picks a move from where the cube is.'},
  {key:'delay_0',name:'Fixed rule, at once',how:'No waiting for the alarm.'},
  {key:'delay_2',name:'Fixed rule, after 0.1 s',how:''},
  {key:'delay_5',name:'Fixed rule, after 0.25 s',how:''},
  {key:'delay_10',name:'Fixed rule, after 0.5 s',how:''},
  {key:'delay_20',name:'Fixed rule, after 1 s',how:''},
  {key:'force_regrasp',name:'Regrasp first',how:'The same moves as the fixed rule, which already regrasps when it can.'},
  {key:'force_realign',name:'Realign first',how:'Open the jaws, rise, then carry on.'},
];
export const FAULTS={shove:'cube shoved',grip:'gripper forced open'};
export const seconds=frame=>+(frame/20).toFixed(2)+' s';
const ENDINGS={stacked:'Stacked',holding:'Still holding it at the 10 s limit',dropped:'Picked it up, then lost it',missed:'Never picked it up'};
export const endingOf=([,,ending],last,{fault})=>ending==='stacked'?`Stacked at ${seconds(last)}`:ENDINGS[ending]+(ending==='missed'&&fault==='grip'?' again':'');
export const lastFrame=(item,choice)=>item.shared+item.frames[choice[1]]-1;
export const nothingStacked=item=>item.choices.every(([stacked])=>!stacked);
let study;
export const loadStudy=()=>study??=fetch('/study-288/cases.json').then(response=>{
  if(!response.ok)throw new Error('The recorded cases could not be loaded.');
  return response.json();
}).catch(error=>{study=undefined;throw error;});
