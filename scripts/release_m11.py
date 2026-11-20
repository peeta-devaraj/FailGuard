"""Prepare and verify M11 review artifacts without modifying frozen evidence."""

import argparse
from collections import Counter
import hashlib
import importlib.metadata as metadata
import json
import os
from pathlib import Path
import re
import shutil
import zipfile

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'releases/m11'
MACHINE=re.compile(r'(?:[A-Za-z]:[/\\]+Users[/\\]+[^\s"\'<>]+|/mnt/[a-z]/Users/[^\s"\'<>]+|/home/[A-Za-z0-9_-]+[^\s"\'<>]*)')
SECRETS=[re.compile(p) for p in (r'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----',
    r'gh[pousr]_[A-Za-z0-9]{30,}',r'github_pat_[A-Za-z0-9_]{40,}',r'AKIA[0-9A-Z]{16}',
    r'sk-(?:proj-)?[A-Za-z0-9_-]{32,}',r'(?i)(?:api_key|password|secret|access_token)\s*[:=]\s*["\'][^"\'\s]{12,}["\']')]
TEXT={'.py','.ps1','.sh','.md','.txt','.json','.jsonl','.yaml','.yml','.toml','.lock','.js','.jsx','.mjs','.css','.html','.vtt','.cff'}


def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()


def read(path):return json.loads(Path(path).read_text(encoding='utf-8'))
def write(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,indent=2,ensure_ascii=True)+'\n',encoding='utf-8')


def files(root):
    for directory,dirs,names in os.walk(root):
        dirs[:]=sorted(d for d in dirs if d not in ('node_modules','__pycache__','.pytest_cache','.git'))
        for name in sorted(names):yield Path(directory)/name


def freeze():
    OUT.mkdir(parents=True,exist_ok=False)
    protected={}
    for base in ('configs','data','experiments','src','scripts','tests','docs','rescue-lab'):
        for p in files(ROOT/base):protected[p.relative_to(ROOT).as_posix()]={'sha256':sha(p),'bytes':p.stat().st_size}
    for name in ('pyproject.toml','uv.lock','.python-version','.gitattributes'):
        p=ROOT/name;protected[name]={'sha256':sha(p),'bytes':p.stat().st_size}
    # Only these explicitly authorized publication documents may change.
    originals={}
    for name in ('README.md','PROJECT_PLAN.md','.gitignore'):
        target=OUT/'internal/original-documents'/name;target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(ROOT/name,target);originals[name]=sha(target)
    write(OUT/'internal/protected.json',protected)
    write(OUT/'internal/original-documents.json',originals)
    frontend=ROOT/'.setup/m11/frontend';frontend.mkdir(parents=True,exist_ok=False)
    for p in files(ROOT/'rescue-lab'):
        relative=p.relative_to(ROOT/'rescue-lab')
        if relative.parts[0]=='dist':continue
        target=frontend/relative;target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,target)
    print(json.dumps({'protected_files':len(protected),'frontend':'.setup/m11/frontend'}))


def sanitize(text):
    # Publication copies only. Original evidence remains in the private archive.
    return MACHINE.sub('<LOCAL_PATH>',text)


def security_text(text):
    return {'machine_paths':len(MACHINE.findall(text)),
            'secret_patterns':sum(len(p.findall(text)) for p in SECRETS)}


def licenses():
    target=OUT/'licenses';target.mkdir(exist_ok=True)
    python=[]
    for d in sorted(metadata.distributions(),key=lambda d:d.metadata.get('Name','')):
        name=d.metadata.get('Name','unknown')
        if name=='failguard':continue
        paths=[p for p in (d.files or []) if ('license' in str(p).lower() or 'copying' in str(p).lower())
               and '.dist-info/' in str(p).replace('\\','/') and d.locate_file(p).is_file()]
        copied=[]
        for i,p in enumerate(paths):
            destination=target/'python'/name/f'{i}-{Path(p).name}'
            destination.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(d.locate_file(p),destination)
            copied.append(destination.relative_to(OUT).as_posix())
        declared=d.metadata.get('License-Expression') or d.metadata.get('License') or ''
        classifiers=[c for c in d.metadata.get_all('Classifier',[]) if c.startswith('License ::')]
        python.append({'name':name,'version':d.version,'declared':declared,'classifiers':classifiers,
                       'license_files':copied,'evidence_present':bool(declared or classifiers or copied)})
    npm=[];modules=ROOT/'.setup/m11/frontend/node_modules'
    lock=read(ROOT/'rescue-lab/package-lock.json')
    for path,item in lock['packages'].items():
        if not path:continue
        package=ROOT/'.setup/m11/frontend'/path
        copied=[]
        if package.exists():
            for p in package.iterdir():
                if p.is_file() and any(s in p.name.lower() for s in ('license','copying','notice')):
                    dest=target/'npm'/path.removeprefix('node_modules/')/p.name
                    dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,dest)
                    copied.append(dest.relative_to(OUT).as_posix())
        npm.append({'name':path.removeprefix('node_modules/'),'version':item['version'],
                    'declared':item.get('license'),'optional':item.get('optional',False),
                    'installed':package.exists(),'license_files':copied,
                    'evidence_present':bool(item.get('license') or copied)})
    write(OUT/'dependency-inventory.json',{'python_observed_windows':python,'npm_locked':npm,
        'scope':'Installed metadata and lock licenses, not a legal opinion or vulnerability database. OS libraries and downloaded simulator assets are not redistributed.'})
    return python,npm


def zip_paths(destination,entries):
    with zipfile.ZipFile(destination,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=4,allowZip64=True) as z:
        for path,relative in entries:z.write(path,relative)


def package():
    protected=read(OUT/'internal/protected.json')
    changed=[p for p,v in protected.items() if not (ROOT/p).is_file() or sha(ROOT/p)!=v['sha256']]
    assert not changed,changed
    python,npm=licenses()
    source=OUT/'source';source.mkdir(exist_ok=False);derived=[]
    selected=[]
    for base in ('src','scripts','tests','configs','docs'):
        selected.extend(files(ROOT/base))
    selected.extend(ROOT/p for p in ('README.md','PROJECT_PLAN.md','pyproject.toml','uv.lock','.python-version',
        '.gitattributes','LICENSE','NOTICE','THIRD_PARTY_NOTICES.md','SECURITY.md','CITATION.cff'))
    for p in files(ROOT/'rescue-lab'):
        if p.relative_to(ROOT/'rescue-lab').parts[0]!='dist':selected.append(p)
    # Original summary receipts remain available verbatim in the evidence archive.
    selected.extend(files(ROOT/'experiments/results'))
    for p in sorted(set(selected)):
        rel=p.relative_to(ROOT);dest=source/rel;dest.parent.mkdir(parents=True,exist_ok=True)
        if p.suffix in TEXT:
            old=p.read_text(encoding='utf-8-sig');new=sanitize(old)
            if new!=old:
                dest.write_text(new,encoding='utf-8')
                derived.append({'path':rel.as_posix(),'original_sha256':sha(p),'copy_sha256':sha(dest),
                    'change':'Only historical local-machine path strings replaced with <LOCAL_PATH>. Measurements and original archives are unchanged.'})
            else:shutil.copy2(p,dest)
        else:shutil.copy2(p,dest)
    shutil.copytree(OUT/'licenses',source/'licenses')
    shutil.copy2(OUT/'dependency-inventory.json',source/'dependency-inventory.json')
    write(source/'publication-copies.json',derived)
    # Exclusion rules live only in the release copy. Keep data and raw experiments
    # out of Git, while all review-source files are eligible to be committed.
    (source/'.gitignore').write_text('.venv/\n.setup/\n__pycache__/\n.pytest_cache/\nnode_modules/\nrescue-lab/dist/\ndata/\nexperiments/evaluation/\nexperiments/v2/\nexperiments/recovery-rl/\nreleases/\n*.egg-info/\n',encoding='utf-8')
    source_entries=[(p,p.relative_to(source).as_posix()) for p in files(source)]
    zip_paths(OUT/'failguard-source-review.zip',source_entries)
    # Ship the authentic final M10 bundle, rather than replacing it with a rebuild.
    site=OUT/'site';shutil.copytree(ROOT/'rescue-lab/dist',site)
    shutil.copytree(OUT/'licenses/npm',site/'licenses/npm')
    for name in ('LICENSE','NOTICE','THIRD_PARTY_NOTICES.md'):shutil.copy2(ROOT/name,site/name)
    zip_paths(OUT/'rescue-lab-static.zip',[(p,p.relative_to(site).as_posix()) for p in files(site)])
    # Intentional evidence assets are separate from the source repository. Every
    # original record, failed attempt and registration is retained byte-for-byte.
    v2=[(p,p.relative_to(ROOT).as_posix()) for p in files(ROOT/'experiments/v2')]
    v2.extend((p,p.relative_to(ROOT).as_posix()) for p in files(ROOT/'configs') if p.name.startswith('v2_'))
    v2.extend((p,p.relative_to(ROOT).as_posix()) for p in files(ROOT/'docs') if p.name.startswith('v2_'))
    zip_paths(OUT/'failguard-v2-original-archive.zip',v2)
    evidence=[]
    for base in ('experiments','data/checkpoints','data/monitors','data/processed','data/rollouts','data/audits'):
        evidence.extend((p,p.relative_to(ROOT).as_posix()) for p in files(ROOT/base)
                        if 'experiments/v2/' not in p.relative_to(ROOT).as_posix())
    # No PDFs, official upstream source tree, environments, wheel caches or .git.
    zip_paths(OUT/'failguard-v1-evidence-private.zip',evidence)
    manifests={}
    for name in ('failguard-source-review.zip','rescue-lab-static.zip','failguard-v2-original-archive.zip','failguard-v1-evidence-private.zip'):
        p=OUT/name
        with zipfile.ZipFile(p) as z:
            assert z.testzip() is None
            members={i.filename:{'bytes':i.file_size,'sha256':hashlib.sha256(z.read(i)).hexdigest()} for i in z.infolist()}
        write(OUT/(name+'.manifest.json'),members)
        manifests[name]={'sha256':sha(p),'bytes':p.stat().st_size,'files':len(members),
            'privacy':'review-before-publication' if 'archive' in name or 'private' in name else 'publication-copy'}
    write(OUT/'artifacts.json',{'status':'prepared_not_published','artifacts':manifests,
        'original_evidence':'Original archives contain historical local paths. Never publish them as a source-tree commit or silently sanitize their signed contents.',
        'source_derivations':len(derived),'dependency_missing_license_evidence':[
            p['name'] for p in python+npm if not p['evidence_present']]})
    print(json.dumps({'archives':manifests,'publication_derivations':len(derived)},indent=2))


def check():
    protected=read(OUT/'internal/protected.json')
    changes=[p for p,v in protected.items() if not (ROOT/p).is_file() or sha(ROOT/p)!=v['sha256']]
    assert not changes,changes
    scan={};large=[]
    for folder in ('source','site'):
        paths=[];secrets=[]
        for p in files(OUT/folder):
            if p.stat().st_size>50*1024*1024:large.append(p.relative_to(OUT).as_posix())
            if p.suffix in TEXT or p.name in ('LICENSE','NOTICE'):
                s=security_text(p.read_text(encoding='utf-8-sig',errors='replace'))
                if s['machine_paths']:paths.append(p.relative_to(OUT).as_posix())
                if s['secret_patterns']:secrets.append(p.relative_to(OUT).as_posix())
        scan[folder]={'machine_path_files':paths,'secret_pattern_files':secrets}
        assert not paths and not secrets,scan
    assert not large,large
    for p in files(ROOT/'rescue-lab/dist'):
        assert sha(p)==sha(OUT/'site'/p.relative_to(ROOT/'rescue-lab/dist'))
    artifacts=read(OUT/'artifacts.json')
    for name,value in artifacts['artifacts'].items():
        assert sha(OUT/name)==value['sha256']
        with zipfile.ZipFile(OUT/name) as z:
            expected=read(OUT/(name+'.manifest.json'));assert set(z.namelist())==set(expected)
            for name,h in expected.items():
                assert not name.startswith('/') and '..' not in Path(name).parts
                assert hashlib.sha256(z.read(name)).hexdigest()==h['sha256']
    assert not artifacts['dependency_missing_license_evidence']
    write(OUT/'verification.json',{'status':'PASS','protected_files':len(protected),'changed_files':changes,
        'publication_scan':scan,'unexpected_files_over_50_MiB':large,'archive_checksums':'all verified',
        'site_original_bytes':'all M10 production assets unchanged','license_metadata':'all inventoried dependencies have evidence',
        'scope':'Pattern scan of current release copies, not a historical Git secret scan or an exhaustive vulnerability assessment.'})
    print(json.dumps(read(OUT/'verification.json'),indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('phase',choices=('freeze','package','check'))
    args=parser.parse_args();os.chdir(ROOT);globals()[args.phase]()
