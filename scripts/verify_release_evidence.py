"""Verify saved M9/M10 evidence and V2 decisions without starting a simulator."""

import argparse
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path


def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()


def read(path):return json.loads(Path(path).read_text(encoding='utf-8'))


def native(value):
    while isinstance(value,list):
        assert len(value)==1;value=value[0]
    assert isinstance(value,bool)
    return value


def check(root,media=False):
    root=Path(root);m9=read(root/'experiments/results/milestone9.json')
    records_path=root/'experiments/evaluation/m9-v1/records.jsonl'
    records=[json.loads(x) for x in records_path.read_text().splitlines()]
    assert len(records)==828 and len({r['job_id'] for r in records})==828
    assert sha(records_path)==m9['records_sha256']
    groups={};verified=0
    for r in records:
        path=root/r['record'];assert sha(path)==r['record_sha256']
        with gzip.open(path,'rt') as f:data=json.load(f)
        rows=data['controls'];last=rows[-1]
        assert r['success']==(native(last['evaluator_info']['success']) and not last['aborted'])
        assert r['controls']==len(rows)<=200 and r['interventions']<=2
        assert [x['step'] for x in rows]==list(range(len(rows)))
        verified+=1
        if r['protocol']=='full' and r['method'] in ('no_recovery','fixed_retry','dqn_seed_1'):
            condition='clean' if r['family']=='none' else 'disturbed'
            k=f"full/{r['population']}/{condition}/{r['method']}"
            groups.setdefault(k,Counter(episodes=0,successes=0))
            groups[k].update(episodes=1,successes=int(r['success']))
    for key,counts in groups.items():
        group,method=key.rsplit('/',1);saved=m9['methods'][group][method]
        assert dict(counts)=={k:saved[k] for k in ('episodes','successes')}
    core={m:groups['full/core/disturbed/'+m]['successes'] for m in ('fixed_retry','dqn_seed_1','no_recovery')}
    assert core=={'fixed_retry':36,'dqn_seed_1':19,'no_recovery':16}
    # Check frozen pointers as bytes. Do not unpickle models to verify identity.
    pointers={}
    for name,key in (('configs/recovery_selector_v1.json','checkpoint'),('configs/detector_v1.json','detector')):
        p=read(root/name);assert sha(root/p[key])==p['sha256'];pointers[name]=p['sha256']
    m10=read(root/'experiments/results/milestone10.json')
    for p,h in m10['export']['source_sha256'].items():assert sha(root/p)==h,p
    for p,h in m10['dist_sha256'].items():assert sha(root/p)==h,p
    public=root/'rescue-lab/public/lab';manifest=read(public/'manifest.json')
    assert sha(public/'manifest.json')==m10['export']['manifest_sha256']
    videos=[]
    for r in read(root/'experiments/results/milestone9-recordings.json')['records']:
        assert sha(root/r['video'])==r['video_sha256']
        exported=public/'media'/Path(r['video']).name
        assert sha(exported)==r['video_sha256']
        if media:
            import imageio.v2 as imageio
            with imageio.get_reader(exported) as reader:
                meta=reader.get_meta_data();frames=reader.count_frames()
            assert frames==r['frames'] and abs(meta['fps']-20)<1e-8
            videos.append({'file':exported.name,'frames':frames,'fps':meta['fps']})
    demo=read(public/'demo/receipt.json');assert sha(public/'demo/rescue-lab-60s.mp4')==demo['video_sha256']
    if media:
        import imageio.v2 as imageio
        with imageio.get_reader(public/'demo/rescue-lab-60s.mp4') as reader:
            meta=reader.get_meta_data();frames=reader.count_frames()
        assert frames==1200 and abs(meta['duration']-60)<.05 and abs(meta['fps']-20)<1e-8
        videos.append({'file':'rescue-lab-60s.mp4','frames':frames,'fps':meta['fps'],'seconds':meta['duration']})
    v2={}
    for directory,field in (('decision-pilot-01','decision'),('near-target-02','decision'),
                             ('incremental-descent-04','stage_a'),('opportunity-window-05/experiment','research_decision')):
        a=read(root/'experiments/v2'/directory/'analysis.json');assert a[field]=='NO-GO';v2[directory]=a[field]
    diagnosis=read(root/'experiments/v2/tracking-diagnosis-03/analysis.json')
    v2['tracking-diagnosis-03']={'status':diagnosis['status'],'scope':'Diagnosis only; GO for separate command-profile study, no V1 controller change or promotion'}
    return {'status':'PASS','episodes_verified':verified,'core_successes':core,'populations':groups,
        'frozen_pointers':pointers,'media_hashes':'six authentic source/export clips and M10 production files verified',
        'decoded_media':videos,'v2_original_decisions':v2,
        'scope':'Saved native outcomes and provenance; no training, physics rerun or changed frozen output.'}


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',default='.');p.add_argument('--output',required=True)
    p.add_argument('--media',action='store_true');args=p.parse_args()
    output=Path(args.output)
    if output.exists():raise FileExistsError('Use a new verification receipt')
    result=check(args.root,args.media);output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({k:result[k] for k in ('status','episodes_verified','core_successes','v2_original_decisions')},indent=2))
