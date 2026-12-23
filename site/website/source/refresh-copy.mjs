// Writes the visible words of each page to tests/approved-copy. Run it only after reading the changed copy.
import {readFileSync,writeFileSync} from 'node:fs';
const words=file=>readFileSync(new URL(file,import.meta.url),'utf8').replace(/\r\n/g,'\n').split('<body')[1].replace(/<script[\s\S]*?<\/script>/g,' ').replace(/(alt|aria-label)="([^"]*)"[^>]*/g,'>$2<i ').replace(/<[^>]+>/g,' ').replace(/\s+/g,' ').replace(/^[^>]*>/,'').trim();
const pages={home:'../dist/index.html',decide:'../dist/decide.html',film:'../dist/film.html',study:'../dist/study.html',methods:'../dist/research.html',lab:'../../viewer/index.html'};
for(const [name,file] of Object.entries(pages))writeFileSync(new URL(`tests/approved-copy/${name}.txt`,import.meta.url),words(file)+'\n');
