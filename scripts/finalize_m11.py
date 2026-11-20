"""Close M11 packaging with documented qualifications; never publish or run physics."""

import ast
import gzip
import hashlib
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import shutil
import threading
import urllib.request
import xml.etree.ElementTree as ET
import zipfile

from release_m11 import ROOT,OUT,files,read,write,sha,sanitize,security_text,zip_paths


def refresh_source():
    inventory=read(OUT/'dependency-inventory.json')
    inventory['python_observed_wsl']=read(OUT/'wsl-dependency-inventory.json')
    write(OUT/'dependency-inventory.json',inventory)
    # Final M11 documents and checks are not part of the frozen V1/V2 set.
    for base in ('docs','scripts','tests'):
        for p in files(ROOT/base):
            if p.relative_to(ROOT).as_posix() in read(OUT/'internal/protected.json'):continue
            dest=OUT/'source'/p.relative_to(ROOT);dest.parent.mkdir(parents=True,exist_ok=True)
            if p.suffix in ('.md','.py'):dest.write_text(sanitize(p.read_text(encoding='utf-8')),encoding='utf-8')
            else:shutil.copy2(p,dest)
    for name in ('README.md','PROJECT_PLAN.md'):
        (OUT/'source'/name).write_text(sanitize((ROOT/name).read_text(encoding='utf-8')),encoding='utf-8')
    shutil.copytree(OUT/'licenses/wsl',OUT/'source/licenses/wsl',dirs_exist_ok=True)
    shutil.copy2(OUT/'dependency-inventory.json',OUT/'source/dependency-inventory.json')
    name='failguard-source-review.zip';old=OUT/name
    old.rename(OUT/'internal/initial-source-review.zip')
    (OUT/(name+'.manifest.json')).rename(OUT/'internal/initial-source-review.manifest.json')
    zip_paths(old,[(p,p.relative_to(OUT/'source').as_posix()) for p in files(OUT/'source')])
    with zipfile.ZipFile(old) as z:
        members={i.filename:{'bytes':i.file_size,'sha256':hashlib.sha256(z.read(i)).hexdigest()} for i in z.infolist()}
    write(OUT/(name+'.manifest.json'),members)
    artifacts=read(OUT/'artifacts.json')
    artifacts['artifacts'][name].update(sha256=sha(old),bytes=old.stat().st_size,files=len(members))
    write(OUT/'artifacts.json',artifacts)


def documentation():
    docs=['README.md','THIRD_PARTY_NOTICES.md','SECURITY.md','docs/architecture.md','docs/final_results.md',
          'docs/robotics_report.md','docs/rl_report.md','docs/reproduction.md','docs/v2_archive.md',
          'docs/release.md','docs/release_blockers.md']
    checked=0
    for name in docs:
        path=ROOT/name;text=path.read_text(encoding='utf-8')
        for target in re.findall(r'\]\(([^)]+)\)',text):
            if target.startswith(('https://','http://','#')):continue
            target=target.split('#')[0].split('?')[0]
            assert (path.parent/target).exists(),(name,target);checked+=1
    interfaces={
        'scripts/train_bc.py':('--dataset','--output','--demonstrations','--updates','--features','--chunk-size'),
        'scripts/train_failure_model.py':('--output','--seed','--updates'),
        'scripts/train_recovery_rl.py':('--seed','--episodes','--output'),
        'scripts/evaluate.py':('--output',),
        'scripts/check_evaluation.py':('--root','--receipt'),
        'scripts/verify_release_evidence.py':('--root','--output','--media')}
    for name,expected in interfaces.items():
        tree=ast.parse((ROOT/name).read_text())
        flags={a.value for n in ast.walk(tree) if isinstance(n,ast.Call) and
               isinstance(n.func,ast.Attribute) and n.func.attr=='add_argument'
               for a in n.args if isinstance(a,ast.Constant) and isinstance(a.value,str)}
        assert set(expected)<=flags,(name,set(expected)-flags)
    return {'documents':len(docs),'relative_links':checked,'CLI_interfaces_checked':len(interfaces),
        'qualification':'Setup and optional training interfaces inspected; no retraining or fresh-machine physics execution.'}


def http_check():
    # Keep listener and client in the same execution context. A temporary public-
    # only parent directory also tests a real static-host project subdirectory.
    directory=ROOT/'.setup/m11/http-root'
    shutil.copytree(OUT/'site',directory/'project',dirs_exist_ok=True)
    server=ThreadingHTTPServer(('127.0.0.1',0),partial(SimpleHTTPRequestHandler,directory=str(directory)))
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    base=f'http://127.0.0.1:{server.server_port}/project/'
    checks=[]
    try:
        html=urllib.request.urlopen(base,timeout=10).read().decode()
        resources=re.findall(r'(?:src|href)=["\'](\./[^"\']+)["\']',html)
        resources+=['lab/manifest.json','lab/demo/rescue-lab-60s.mp4','lab/demo/en.vtt','lab/demo/transcript.txt']
        resources+=['lab/media/'+p.name for p in (OUT/'site/lab/media').glob('*.mp4')]
        for url in resources:
            with urllib.request.urlopen(base+url.removeprefix('./'),timeout=10) as response:
                assert response.status==200;data=response.read();assert data
                checks.append({'path':url,'status':response.status,'content_type':response.headers.get_content_type()})
    finally:server.shutdown();server.server_close();thread.join()
    write(OUT/'http-check.json',{'status':'PASS','checks':checks,'scope':'Loopback static project-subdirectory serving, scripts/styles/data/media/captions/transcript. Listener stopped. Existing M10 browser and current six Node checks cover interactions.'})
    return len(checks)


def original_archive_scan():
    report={}
    for name in ('failguard-v1-evidence-private.zip','failguard-v2-original-archive.zip'):
        findings=[];path_files=0;count=0
        with zipfile.ZipFile(OUT/name) as z:
            for item in z.infolist():
                path=Path(item.filename)
                if path.suffix not in ('.json','.jsonl','.txt','.md','.yaml','.yml','.xml','.gz'):continue
                data=z.read(item)
                if path.suffix=='.gz':data=gzip.decompress(data)
                text=data.decode('utf-8',errors='replace');s=security_text(text);count+=1
                if s['secret_patterns']:findings.append(item.filename)
                path_files+=bool(s['machine_paths'])
        report[name]={'text_members_checked':count,'secret_pattern_files':findings,
            'historical_machine_path_files':path_files,'privacy_review_required':True}
        assert not findings,{'archive':name,'files':findings}
    write(OUT/'original-archive-scan.json',{'scope':'Original text metadata and compressed JSON. No unpickling or execution of binary models. Git history is excluded from the publication snapshot.','archives':report})
    return report


def close():
    assert read(OUT/'verification.json')['status']=='PASS'
    assert read(OUT/'evidence-check.json')['status']=='PASS'
    source_checks={}
    for name in ('milestone9','milestone10'):
        report=read(ROOT/f'experiments/results/{name}.json')
        for path,h in report['source_sha256'].items():assert sha(ROOT/path)==h,path
        source_checks[name]=len(report['source_sha256'])
    manifest=read(ROOT/'experiments/evaluation/m9-v1/manifest.json')
    correction=read(ROOT/'experiments/evaluation/m9-v1/runtime-correction.json')
    for path,h in manifest['input_sha256'].items():
        if path in correction['source_changes']:h=correction['source_changes'][path]['after']
        assert sha(ROOT/path)==h,path
    doc=documentation();http=http_check();scan=original_archive_scan()
    refresh_source()
    # All archive member hashes and scans must be rerun after the final source refresh.
    from release_m11 import check
    check()
    suites=list(ET.parse(OUT/'focused-tests.xml').getroot().iter('testsuite'))
    assert sum(int(s.get('tests','0')) for s in suites)==12
    assert not any(int(s.get('failures','0')) or int(s.get('errors','0')) for s in suites)
    vulnerabilities=read(OUT/'dependency-advisories.json')
    result={'status':'engineering_closeout_release_conditional','milestone':11,'published':False,'deployed':False,
        'tasks':{'FG-056':{'status':'PASS','evidence':['README.md','docs/architecture.md','docs/reproduction.md','docs/final_results.md']},
                 'FG-057':{'status':'PASS','evidence':['docs/robotics_report.md','docs/rl_report.md'],'qualification':'Prepared reports, not faculty submission approval.'},
                 'FG-058':{'status':'PARTIAL','qualification':'Artifacts packaged and checked. Fresh-machine physics bootstrap unverified; historical dependency advisory review remains.'},
                 'FG-059':{'status':'PARTIAL','qualification':'Source and static artifacts prepared. Python advisory, original-archive privacy and owner publication metadata review remain. No publication authorized.'}},
        'verification':{'python_tests':12,'node_tests':6,'clean_offline_npm_install':True,'production_builds':1,
            'npm_reported_vulnerabilities':0,'OSV_affected_package_versions':vulnerabilities['affected_package_versions'],
            'saved_M9_episodes_verified':828,'decoded_media':7,'frozen_source_files':source_checks,
            'frozen_M9_inputs':len(manifest['input_sha256']),'documentation':doc,'HTTP_resources':http,
            'preservation':read(OUT/'verification.json'),'original_archive_scan':scan},
        'results':{'M9_held_out_disturbed_core':{'fixed_retry':[36,36],'selected_DQN_seed1':[19,36],'no_recovery':[16,36]},
            'learning':'Engineering verified; generalizable RL improvement unproven. Fixed retry is strongest demonstrated baseline.',
            'V2':'Development investigations archived, original decisions retained, no promotion or generalization claim.'},
        'artifacts':read(OUT/'artifacts.json')['artifacts'],'research_archive':'docs/v2_archive.md',
        'release_blockers':'docs/release_blockers.md','deployment':'docs/release.md',
        'stopped_after':'M11. No publication, deployment, training, detector retuning, new recovery or held-out evaluation.'}
    write(OUT/'milestone11.json',result)
    print(json.dumps({k:result[k] for k in ('status','tasks','artifacts')},indent=2))


if __name__=='__main__':close()
