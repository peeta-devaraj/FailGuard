"""Query OSV for observed Python and historical WSL pins without installing code."""

import importlib.metadata as metadata
import json
from pathlib import Path
import re
import urllib.request

ROOT=Path(__file__).resolve().parents[1]
packages={}
for d in metadata.distributions():
    name=d.metadata.get('Name')
    if name and name!='failguard':packages[(name,d.version.split('+')[0])]='windows-observed'
for line in (ROOT/'scripts/requirements-wsl.txt').read_text().splitlines():
    match=re.fullmatch(r'([A-Za-z0-9_.-]+)==(.+)',line.strip())
    if match:packages[(match[1],match[2].split('+')[0])]='wsl-historical'
keys=sorted(packages)
queries=[{'package':{'name':n,'ecosystem':'PyPI'},'version':v} for n,v in keys]
request=urllib.request.Request('https://api.osv.dev/v1/querybatch',
    data=json.dumps({'queries':queries}).encode(),headers={'Content-Type':'application/json'})
out=ROOT/'releases/m11/dependency-advisories.json'
if out.exists():raise FileExistsError('Retain previous advisory query')
try:
    with urllib.request.urlopen(request,timeout=45) as response:result=json.load(response)
    findings=[{'name':n,'version':v,'environment':packages[(n,v)],'advisories':r.get('vulns',[])}
              for (n,v),r in zip(keys,result['results']) if r.get('vulns')]
    report={'status':'queried','source':'https://api.osv.dev/v1/querybatch','queries':len(keys),
        'affected_package_versions':len(findings),'findings':findings,
        'qualification':'Database matches for pinned versions. Absence of matches is not a security certification. No dependency was changed.'}
except Exception as e:
    report={'status':'unavailable','error_type':type(e).__name__,'queries':len(keys),
        'qualification':'No clean vulnerability claim is made. No dependency was changed.'}
out.write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report,indent=2))
