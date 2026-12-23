// Shows one control path at a time. Without this script, both are on the page.
const picker=document.querySelector('#path-switch');
const buttons=[...picker.querySelectorAll('button')];
function show(path){
  for(const button of buttons){
    const chosen=button.dataset.path===path;
    button.setAttribute('aria-pressed',chosen);
    document.querySelector(`#path-${button.dataset.path}`).hidden=!chosen;
  }
}
for(const button of buttons)button.addEventListener('click',()=>show(button.dataset.path));
function follow(){
  const path=/^#path-(research|controller)$/.exec(location.hash)?.[1];
  if(!path)return false;
  show(path);
  document.querySelector(location.hash).scrollIntoView();
  return true;
}
if(!follow())show('controller');
addEventListener('hashchange',follow);
picker.hidden=false;
