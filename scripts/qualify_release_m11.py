"""Targeted, non-executing M11 release inspection and advisory retrieval."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import re
import subprocess
import urllib.request
import zipfile

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'releases/m11-qualification'


def read(path):return json.loads(Path(path).read_text(encoding='utf-8'))
def write(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,indent=2,ensure_ascii=True)+'\n',encoding='utf-8')
def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for b in iter(lambda:f.read(1048576),b''):h.update(b)
    return h.hexdigest()
def canonical(name):return re.sub(r'[-_.]+','-',name).lower()


def collect():
    OUT.mkdir(parents=True,exist_ok=False)
    # Protect the entire existing M11 review package. No experimental data scan.
    protected={p.relative_to(ROOT).as_posix():sha(p) for p in (ROOT/'releases/m11').rglob('*') if p.is_file()}
    write(OUT/'protected-m11.json',protected)
    report=read(ROOT/'releases/m11/dependency-advisories.json')
    ids=sorted({a['id'] for f in report['findings'] for a in f['advisories']})
    inventories=read(ROOT/'releases/m11/dependency-inventory.json')
    actual={}
    for environment,key in (('Windows analysis/build','python_observed_windows'),('WSL frozen physics','python_observed_wsl')):
        for p in inventories[key]:
            actual.setdefault((canonical(p['name']),p['version'].split('+')[0]),[]).append(
                {'environment':environment,'exact_version':p['version']})
    pairs=[{'name':f['name'],'version':f['version'],'original_environment_label':f['environment'],
            'observed_environments':actual.get((canonical(f['name']),f['version']),[]),
            'advisory_ids':[a['id'] for a in f['advisories']]} for f in report['findings']]
    write(OUT/'package-pairs.json',pairs)
    write(OUT/'requested-advisories.json',ids)
    print(json.dumps({'protected_M11_files':len(protected),'package_version_pairs':len(pairs),'unique_advisory_records':len(ids)}))


def fetch():
    ids=read(OUT/'requested-advisories.json')
    folder=OUT/'advisories';folder.mkdir(exist_ok=True)
    def get(aid):
        target=folder/(aid+'.json')
        if target.exists():return {'id':aid,'status':'saved'}
        try:
            url='https://api.osv.dev/v1/vulns/'+aid
            with urllib.request.urlopen(url,timeout=25) as response:data=json.load(response)
            assert data['id']==aid
            write(target,data)
            return {'id':aid,'status':'fetched','sha256':sha(target)}
        except Exception as e:return {'id':aid,'status':'unavailable','error':type(e).__name__}
    with ThreadPoolExecutor(max_workers=6) as pool:receipts=list(pool.map(get,ids))
    write(OUT/'advisory-fetch.json',{'source':'https://api.osv.dev/v1/vulns/','as_of':'2026-11-20','records':receipts})
    print(json.dumps({'requested':len(ids),'available':sum(r['status']!='unavailable' for r in receipts),
        'unavailable':[r['id'] for r in receipts if r['status']=='unavailable']}))


def inspect():
    from PIL import Image
    from release_m11 import security_text
    report={}
    for label in ('source','site'):
        folder=ROOT/'releases/m11'/label;findings=[];images=[];external=[];types={};xml=[]
        for p in sorted(folder.rglob('*')):
            if not p.is_file():continue
            rel=p.relative_to(folder).as_posix();types[p.suffix]=types.get(p.suffix,0)+1
            if p.suffix in ('.png','.jpg','.jpeg'):
                with Image.open(p) as im:
                    exif=im.getexif();tags={str(k):str(v) for k,v in exif.items()}
                    images.append({'file':rel,'format':im.format,'exif_fields':list(tags),'info_fields':list(im.info),
                        'private_exif':bool(set(exif)&{315,33432,34853,42032,42033,42035,42037})})
            if p.suffix in ('.py','.ps1','.sh','.md','.txt','.json','.jsonl','.xml','.js','.jsx','.mjs','.css','.html','.vtt','.cff','.toml','.lock') or p.name in ('LICENSE','NOTICE'):
                text=p.read_text(encoding='utf-8-sig',errors='replace')
                s=security_text(text)
                if s['machine_paths'] or s['secret_patterns']:findings.append({'file':rel,**s})
                if '/licenses/' not in '/'+rel and not rel.startswith('licenses/'):
                    hosts=re.findall(r'(?:LAPTOP|DESKTOP)-[A-Za-z0-9]+',text)
                    xml_hosts=re.findall(r'\bhostname=["\']([^"\']+)',text)
                    user_fields=re.findall(r'["\'](?:username|user_name|computer_name|hostname)["\']\s*:\s*["\']([^"\']+)',text,re.I)
                    if hosts or xml_hosts or user_fields:
                        findings.append({'file':rel,'machine_identifier_count':len(hosts)+len(xml_hosts)+len(user_fields),
                            'identifier_sha256':sorted({hashlib.sha256(v.encode()).hexdigest() for v in hosts+xml_hosts+user_fields})})
                    if p.suffix=='.xml' and xml_hosts:xml.append(rel)
                if label=='site' and p.suffix in ('.html','.js','.css'):
                    urls=sorted(set(re.findall(r'https?://[^\s"\'<>`\\)]+',text)))
                    if urls:external.append({'file':rel,'URL_literals':urls})
        report[label]={'files':sum(types.values()),'types':types,'findings':findings,'images':images,
            'external_URL_literals':external,'XML_hostnames':xml,
            'unsafe_executable_members':[p.relative_to(folder).as_posix() for p in folder.rglob('*')
                if p.is_file() and p.suffix.lower() in ('.exe','.dll','.so','.bat','.cmd','.pkl','.pickle','.pt','.wasm','.svg')]}
    # ZIP member paths and archive byte identities are checked without extraction.
    artifacts=read(ROOT/'releases/m11/artifacts.json')['artifacts']
    archive=[]
    for name,metadata in artifacts.items():
        p=ROOT/'releases/m11'/name;assert sha(p)==metadata['sha256']
        with zipfile.ZipFile(p) as z:
            bad=[n for n in z.namelist() if n.startswith(('/','\\')) or '..' in Path(n).parts]
            assert not bad
            archive.append({'file':name,'sha256':metadata['sha256'],'members':len(z.infolist()),'unsafe_paths':bad})
    report['archives']=archive
    write(OUT/'privacy-inspection.json',report)
    print(json.dumps({k:{'files':v['files'],'findings':v['findings'],'private_EXIF':[x['file'] for x in v['images'] if x['private_exif']]}
        for k,v in report.items() if k in ('source','site')},indent=2))


def media():
    import imageio_ffmpeg
    result=[]
    for p in sorted((ROOT/'releases/m11/site').rglob('*.mp4')):
        command=[imageio_ffmpeg.get_ffmpeg_exe(),'-hide_banner','-i',str(p)]
        process=subprocess.run(command,capture_output=True,text=True,check=False)
        assert 'Duration:' in process.stderr and 'Stream #' in process.stderr
        tags=[]
        for line in process.stderr.splitlines():
            m=re.match(r'^\s{4,}([A-Za-z_][A-Za-z_ ]+)\s*:\s*(.*)$',line)
            if m:tags.append({'key':m[1].strip(),'value':m[2].strip()})
        sensitive=[t for t in tags if re.search(r'location|latitude|longitude|artist|author|copyright|comment|description|title|creation_time',t['key'],re.I)]
        result.append({'file':p.relative_to(ROOT/'releases/m11/site').as_posix(),
            'sha256':sha(p),'metadata':tags,'review_fields':sensitive})
    write(OUT/'media-metadata.json',{'videos':result,'scope':'Read-only FFmpeg probe; no media write, edit, render or simulation. Software encoder/version tags are intentional provenance, not owner identity.'})
    print(json.dumps({'videos':len(result),'review_fields':[{r['file']:r['review_fields']} for r in result if r['review_fields']]}))


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('phase',choices=('collect','fetch','inspect','media'));args=p.parse_args()
    globals()[args.phase]()
