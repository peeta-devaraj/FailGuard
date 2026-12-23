import {createReadStream, statSync} from 'node:fs';
import path from 'node:path';

const types={
  '.html':'text/html; charset=utf-8','.js':'text/javascript','.mjs':'text/javascript',
  '.css':'text/css','.json':'application/json','.png':'image/png','.jpg':'image/jpeg',
  '.svg':'image/svg+xml','.woff2':'font/woff2','.mp4':'video/mp4','.vtt':'text/vtt',
  '.txt':'text/plain; charset=utf-8','.md':'text/plain; charset=utf-8',
};

export function serveWebsite(req,res,root,name){
  const file=path.resolve(root,name||'index.html');
  if(!file.startsWith(root+path.sep))return false;
  let info;
  try{info=statSync(file);}catch(error){
    if(error.code==='ENOENT'||error.code==='ENOTDIR')return false;
    throw error;
  }
  if(!info.isFile())return false;
  const size=info.size;
  const headers={'Content-Type':types[path.extname(file)]??'application/octet-stream',
    'Accept-Ranges':'bytes','Cache-Control':'no-cache'};
  let start=0,end=size-1,status=200;
  if(req.headers.range){
    const range=/^bytes=(\d*)-(\d*)$/.exec(req.headers.range);
    if(range&&(range[1]||range[2])){
      start=range[1]?Number(range[1]):Math.max(0,size-Number(range[2]));
      end=range[1]&&range[2]?Math.min(end,Number(range[2])):end;
    }
    if(!range||!range[1]&&!range[2]||(!range[1]&&Number(range[2])===0)||
      !Number.isSafeInteger(start)||!Number.isSafeInteger(end)||start>end||start>=size){
      res.writeHead(416,{'Content-Range':'bytes */'+size}).end();
      return true;
    }
    status=206;
    headers['Content-Range']='bytes '+start+'-'+end+'/'+size;
  }
  headers['Content-Length']=end-start+1;
  res.writeHead(status,headers);
  if(req.method==='HEAD'||!size)res.end();
  else {
    const stream=createReadStream(file,{start,end});
    res.once('close',()=>stream.destroy());
    stream.on('error',()=>res.destroy()).pipe(res);
  }
  return true;
}
