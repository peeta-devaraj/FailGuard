"""Collect license metadata from the existing physics environment without imports."""
import importlib.metadata as metadata
import json
from pathlib import Path
import shutil

root=Path(__file__).resolve().parents[1]/'releases/m11'
records=[]
for d in sorted(metadata.distributions(),key=lambda d:d.metadata.get('Name','')):
    name=d.metadata.get('Name','unknown');copied=[]
    if name=='failguard':continue
    for i,p in enumerate(d.files or []):
        if (('license' in str(p).lower() or 'copying' in str(p).lower()) and
            '.dist-info/' in str(p) and d.locate_file(p).is_file()):
            dest=root/'licenses/wsl'/name/f'{i}-{Path(p).name}'
            dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(d.locate_file(p),dest)
            copied.append(dest.relative_to(root).as_posix())
    declared=d.metadata.get('License-Expression') or d.metadata.get('License') or ''
    classifiers=[c for c in d.metadata.get_all('Classifier',[]) if c.startswith('License ::')]
    records.append({'name':name,'version':d.version,'declared':declared,'classifiers':classifiers,
        'license_files':copied,'evidence_present':bool(declared or classifiers or copied)})
assert all(r['evidence_present'] for r in records),[r['name'] for r in records if not r['evidence_present']]
(root/'wsl-dependency-inventory.json').write_text(json.dumps(records,indent=2)+'\n')
print(json.dumps({'status':'PASS','distributions':len(records),'physics_controls':0}))
