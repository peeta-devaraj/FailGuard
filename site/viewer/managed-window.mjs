const storageKey='failguard-lab-window';
const locationKey=new URLSearchParams(location.hash.slice(1)).get('failguard-window');
if(locationKey!==null){
  if(/^[0-9a-f]{64}$/.test(locationKey))sessionStorage.setItem(storageKey,locationKey);
  history.replaceState(null,'',location.pathname+location.search);
}
const key=sessionStorage.getItem(storageKey);
export const managedHeaders=()=>key?{'X-FailGuard-Window-Key':key}:{};
