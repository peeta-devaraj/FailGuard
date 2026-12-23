// Copies a finished Vite build (./build) into the served site, then checks every asset reference.
import {cpSync,existsSync,readdirSync,readFileSync,rmSync} from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

const here=path.dirname(fileURLToPath(import.meta.url));
const build=path.resolve(process.argv[2]??path.join(here,'build'));
const site=path.resolve(here,'../dist');
if(!existsSync(path.join(build,'lab.html')))throw new Error('Run the Vite build first.');

// dist/assets is generated in full. The other pages are written by hand in dist and load nothing from it.
rmSync(path.join(site,'assets'),{recursive:true});
cpSync(path.join(build,'assets'),path.join(site,'assets'),{recursive:true});
for(const page of ['lab.html','experiment.html'])cpSync(path.join(build,page),path.join(site,page));

const missing=[];
const check=(file,text)=>{
  for(const [,name] of text.matchAll(/assets\/([\w.-]+\.(?:js|css|woff2))/g))
    if(!existsSync(path.join(site,'assets',name)))missing.push(`${file} -> ${name}`);
};
for(const page of readdirSync(site).filter(name=>name.endsWith('.html')))check(page,readFileSync(path.join(site,page),'utf8'));
for(const asset of readdirSync(path.join(site,'assets')).filter(name=>name.endsWith('.js')))check(asset,readFileSync(path.join(site,'assets',asset),'utf8'));
if(missing.length)throw new Error('Missing assets: '+missing.join(', '));
console.log('Published '+readdirSync(path.join(site,'assets')).length+' assets and 2 pages.');
