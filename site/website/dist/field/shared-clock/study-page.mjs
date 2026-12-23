// Lets the reader switch population. The counts come from the frozen export; without it, the page keeps its static disturbed-core figures.
const populations=[
  ['full/core/disturbed','Disturbed core',document.querySelector('#population-note').textContent],
  ['full/core/clean','Clean core','The same core seeds with no disturbance. Every method completes these trials.'],
  ['full/nominal/clean','Nominal clean','A separate population of nominal starts with no disturbance. It is not pooled with the core trials.'],
  ['full/geometry/clean','Geometry clean','A separate population of changed geometry with no disturbance. It is not pooled with the core trials.'],
];
const picker=document.querySelector('#populations');
const note=document.querySelector('#population-note');
const rows=[...document.querySelectorAll('#results [data-method]')];

async function start(){
  const response=await fetch('/lab/manifest.json');
  if(!response.ok)return;
  const {study:{groups}}=await response.json();
  const show=chosen=>{
    const [key,,text]=populations[chosen];
    note.textContent=text;
    for(const row of rows){
      const {successes,episodes,success_ci95}=groups[key][row.dataset.method];
      const dots=row.querySelector('.dots');
      dots.style.setProperty('--n',episodes);
      dots.style.setProperty('--k',successes);
      dots.replaceChildren(...Array.from({length:episodes},(_,index)=>{
        const square=document.createElement('span');
        if(index<successes)square.className='on';
        return square;
      }));
      row.querySelector('.count').innerHTML=`${successes}<span>/${episodes}</span>`;
      row.querySelector('.interval').innerHTML=`95% interval<br> ${success_ci95.map(value=>Math.round(value*100)+'%').join('–')}`;
    }
    [...picker.children].forEach((button,index)=>button.setAttribute('aria-pressed',index===chosen));
  };
  populations.forEach(([key,name],index)=>{
    const button=document.createElement('button');
    button.type='button';
    button.className='btn';
    button.textContent=`${name} · ${groups[key].fixed_retry.episodes}`;
    button.addEventListener('click',()=>show(index));
    picker.append(button);
  });
  show(0);
  picker.hidden=false;
}
start().catch(()=>{});
