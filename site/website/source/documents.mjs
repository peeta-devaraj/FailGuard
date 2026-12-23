// Renders the Markdown in ../dist/reference as pages. Supports the syntax those files use and fails on anything else it can detect.
import {existsSync,readdirSync,readFileSync,writeFileSync} from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

const folder=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../dist/reference');
const escape=text=>text.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');

function target(href){
  if(/^(https:|\/)/.test(href))return href;
  const name=path.posix.basename(href);
  if(name.endsWith('.md')&&existsSync(path.join(folder,name)))return name.replace(/\.md$/,'.html');
  if(name==='milestone9.json')return name;
  return null;
}

function inline(text){
  return text.split(/(`[^`]+`)/).map(part=>{
    if(/^`[^`]+`$/.test(part))return `<code>${escape(part.slice(1,-1))}</code>`;
    return escape(part)
      .replace(/\[([^\]]*)\]\(([^)]*)\)/g,(_,label,href)=>{
        const link=target(href);
        // Files outside the site are named by their repository path instead of linking to a missing page.
        return link?`<a href="${link}">${label}</a>`
          :`${label} <span class="archived-path">(project file ${path.posix.normalize('docs/'+href)})</span>`;
      })
      .replace(/\*\*([^*]+)\*\*/g,'<strong>$1</strong>');
  }).join('');
}

function render(source){
  const lines=source.replace(/\r\n/g,'\n').split('\n');
  const out=[];
  for(let i=0;i<lines.length;){
    const line=lines[i];
    if(!line.trim()){i++;continue;}
    const heading=/^(#{1,4}) (.+)$/.exec(line);
    if(heading){
      const level=heading[1].length;
      out.push(`<h${level}>${inline(heading[2])}</h${level}>`);
      i++;
    }else if(line.startsWith('```')){
      const end=lines.indexOf('```',i+1);
      if(end<0)throw new Error('Unclosed code block');
      out.push(`<pre tabindex="0"><code>${escape(lines.slice(i+1,end).join('\n'))}</code></pre>`);
      i=end+1;
    }else if(line.startsWith('|')){
      const rows=[];
      while(lines[i]?.startsWith('|'))rows.push(lines[i++].split('|').slice(1,-1).map(cell=>cell.trim()));
      const [head,rule,...body]=rows;
      if(!rule?.every(cell=>/^:?-+:?$/.test(cell)))throw new Error('Unsupported table');
      out.push('<div class="document-table" tabindex="0" role="region" aria-label="Data table"><table><thead><tr>'
        +head.map(cell=>`<th scope="col">${inline(cell)}</th>`).join('')+'</tr></thead><tbody>'
        +body.map(row=>'<tr>'+row.map(cell=>`<td>${inline(cell)}</td>`).join('')+'</tr>').join('')+'</tbody></table></div>');
    }else if(/^(- |\d+\. )/.test(line)){
      const kind=line.startsWith('- ')?'ul':'ol';
      const mark=kind==='ul'?/^- /:/^\d+\. /;
      const items=[];
      while(mark.test(lines[i]??''))items.push(`<li>${inline(lines[i++].replace(mark,''))}</li>`);
      out.push(`<${kind}>${items.join('')}</${kind}>`);
    }else{
      if(/^(\s|>|<|!\[|[*+] )/.test(line))throw new Error('Unsupported syntax: '+line.slice(0,60));
      const text=[];
      while(lines[i]?.trim()&&!/^(#{1,4} |```|\||- |\d+\. )/.test(lines[i]))text.push(lines[i++]);
      out.push(`<p>${inline(text.join(' '))}</p>`);
    }
  }
  return out.join('\n');
}

const nav=`<a href="/decide.html">You decide</a>
    <a href="/film.html">Film</a>
    <a href="/live">Experimental Lab</a>
    <a href="/study.html">Study</a>
    <a href="/experiment.html">Placement Archive</a>
    <a href="/research.html">Methods</a>`;

for(const file of readdirSync(folder).filter(name=>name.endsWith('.md'))){
  const source=readFileSync(path.join(folder,file),'utf8');
  const title=/^# (.+)$/m.exec(source)?.[1];
  if(!title)throw new Error(file+' has no title');
  writeFileSync(path.join(folder,file.replace(/\.md$/,'.html')),`<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>${escape(title)} · FailGuard</title>
  <link rel="icon" href="/field/mark.svg">
  <link rel="stylesheet" href="/field/shared-clock/bench.css">
  <link rel="stylesheet" href="/field/shared-clock/pages.css">
  <link rel="stylesheet" href="/field/shared-clock/document.css">
</head>
<body>
<a class="skip-link" href="#main">Skip to content</a>
<header class="mast">
  <a class="brand" href="/"><img src="/field/mark.svg" width="21" height="21" alt="">FailGuard</a>
  <button class="btn menu-button" type="button" popovertarget="site-nav">Menu</button>
  <nav class="site-nav" id="site-nav" popover aria-label="Main navigation">
    ${nav}
  </nav>
</header>
<main id="main" tabindex="-1" class="wrap document">
<p class="document-source"><a href="/research.html">Methods</a> · Project document · <a href="${file}">View source text</a></p>
${render(source)}
</main>
</body>
</html>
`);
  console.log(file);
}
