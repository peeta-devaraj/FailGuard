"""Read-only M9 evidence export for Rescue Lab. No simulator or policy imports."""

from collections import defaultdict
from datetime import datetime, timezone
import gzip
import hashlib
import json
from pathlib import Path
import shutil
import imageio.v2 as imageio

METHODS = ('no_recovery', 'fixed_retry', 'dqn_seed_1')
SIGNALS = ('ensemble_score', 'volatility_score', 'failure_classifier_score', 'combined')
PHYSICAL = ('grasp_failure', 'object_drop', 'placement_failure')
NAMES = {'no_recovery':'No recovery', 'fixed_retry':'Fixed retry', 'dqn_seed_1':'Frozen DQN'}


def read(path):
    path=Path(path)
    if path.suffix=='.gz':
        with gzip.open(path,'rt',encoding='utf-8') as stream: return json.load(stream)
    return json.loads(path.read_text(encoding='utf-8-sig'))


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write(path, value):
    Path(path).write_text(json.dumps(value,indent=2,allow_nan=False),encoding='utf-8')


def observation_time(frame, hz=20):
    if not isinstance(frame,int) or frame<1: raise ValueError('Observation frames start at one')
    return (frame-1)/hz


def decision_time(step, hz=20):
    if not isinstance(step,int) or step<0: raise ValueError('Decision steps start at zero')
    return step/hz


def video_metadata(path, frames, hz=20):
    with imageio.get_reader(path) as reader:
        meta=reader.get_meta_data(); decoded=reader.count_frames()
    if decoded!=frames or abs(meta['fps']-hz)>1e-8 or abs(meta['duration']-frames/hz)>1/hz:
        raise ValueError(f'Video timing differs from the physical record: {path}')
    return {'frames':decoded,'fps':meta['fps'],'duration_s':frames/hz,'width':meta['size'][0],'height':meta['size'][1]}


def study_metrics(report, records, independent):
    if report['selected_seed']!=1: raise ValueError('Frozen primary selector changed')
    groups={}
    for group in ('full/core/disturbed','full/core/clean','full/nominal/clean','full/geometry/clean'):
        _,population,condition=group.split('/')
        groups[group]={}
        for method in METHODS:
            rows=[r for r in records if r['protocol']=='full' and r['population']==population and r['method']==method
                  and (r['family']=='none')==(condition=='clean')]
            saved=report['methods'][group][method]
            if len(rows)!=saved['episodes'] or sum(r['success'] for r in rows)!=saved['successes']:
                raise ValueError('Study headline does not match episode records')
            groups[group][method]={'successes':saved['successes'],'episodes':saved['episodes'],
                'success_ci95':saved['seed_cluster_bootstrap']['percentile_95']['success_rate'],
                'mean_controls':saved['estimates']['mean_controls'],
                'mean_interventions':saved['estimates']['mean_interventions'],
                'conditional_recovery_success':saved['estimates']['conditional_recovery_success'],
                'conditional_recovery_n':saved['denominators']['conditional_recovery_success']}
    paired={}
    for method in ('no_recovery','fixed_retry'):
        saved=report['paired_selected_dqn']['full/core/disturbed'][method]
        checked=independent['independent_primary_metrics']['full/core/disturbed'][method]
        if saved['estimates']['success_lift']!=checked['success_lift'] or saved['seed_cluster_bootstrap']['percentile_95']['success_lift']!=checked['interval_95']:
            raise ValueError('Paired study interval differs from independent recomputation')
        paired[method]={'difference':checked['success_lift'],'ci95':checked['interval_95']}
    detection=report['passive_baseline']['core']['combined']['calibrated']
    return {'groups':groups,'paired_dqn':paired,'core_seed_groups':6,
            'physical_failure_episodes':detection['physical_episodes'],'missed_advance_alerts':detection['missed_physical_episodes'],
            'median_detected_lead_s':detection['median_lead_controls_detected_only']*.05,
            'scope':'36 disturbed core scenarios; six environment-seed groups. Nominal and geometry populations are separate.',
            'qualification':'DQN generalizable improvement remains unproven. Fixed retry is stronger in this held-out sample. Percentile intervals can degenerate with limited samples.'}


def recording_timeline(data, thresholds):
    s=data['summary']; rows=data['controls']; events=[]; points=[]
    if len(rows)!=s['controls'] or not 1<=len(rows)<=200: raise ValueError('Invalid episode length')
    for i,row in enumerate(rows):
        if row['step']!=i: raise ValueError('Noncontiguous recording controls')
        normalized=row['scores']['detector_scores']
        points.append({'step':i,'video_s':decision_time(i),'observation_frame':i+1,
            'scores':{signal:normalized[signal] for signal in SIGNALS},
            'ratios':{signal:normalized[signal]/thresholds[signal] if normalized[signal] is not None else None for signal in SIGNALS},
            'phase':row['phase'],'recovery':row['recovery']['name'] if row['recovery'] else None})
        for event in row['disturbance_event']:
            if event['type'] in ('source_impulse','grasp_disruption'):
                events.append({'kind':'disturbance','label':'Disturbance applied','at_s':decision_time(i),'step':i,'timing':'before control','detail':event['type']})
        if row['used_alert']['alert']:
            events.append({'kind':'alert','label':'Combined detector alert','at_s':decision_time(i),'step':i,'timing':'before control'})
        if row['decision'] and row['decision']['action']!='continue':
            events.append({'kind':'recovery','label':row['decision']['action'].capitalize()+' starts','at_s':decision_time(i),'step':i,'timing':'before control'})
        if row['primitive_result'] and row['primitive_result']['name'] in ('realign','regrasp'):
            result=row['primitive_result']
            events.append({'kind':'primitive','label':'Physical action '+('completed' if result['primitive_completed'] else 'incomplete'),
                'at_s':observation_time(result['end_step']),'frame':result['end_step'],'timing':'after control',
                'detail':result['name'],'completed':result['primitive_completed'],'task_success_at_that_frame':row['success']})
    for event in s['experiment']['failure_events']:
        if event['type'] in PHYSICAL:
            events.append({'kind':'failure','label':event['type'].replace('_',' ').capitalize()+' onset',
                'at_s':observation_time(event['onset_frame']),'frame':event['onset_frame'],'timing':'after control',
                'confirmation_s':observation_time(event['confirmation_frame']),
                'detail':'Retrospective evaluator annotation; not a selector input'})
    events.append({'kind':'outcome','label':'Task '+('completed' if s['success'] else 'not completed'),
                   'at_s':observation_time(s['controls']),'frame':s['controls'],'timing':'after control'})
    events.sort(key=lambda e:e['at_s'])
    physical=[p for p in s['primitive_outcomes'] if p['name'] in ('realign','regrasp')]
    return {'points':points,'events':events,'outcome':{'task_success':s['success'],'controls':s['controls'],
        'duration_s':s['controls']/20,'aborted':s['aborted'],'interventions':s['interventions'],
        'physical_primitives_completed':sum(p['primitive_completed'] for p in physical),
        'physical_primitives_attempted':len(physical)},
        'source':{'job_id':s['job_id'],'initial_physical_sha256':s['initial_physical_sha256'],
                  'contract_id':s['contract_id'],'partition':'test','protocol':s['protocol']}}


def export(output, source='experiments/evaluation/m9-v1'):
    output=Path(output); source=Path(source)
    if output.exists(): raise FileExistsError('Export requires a new M10 output directory')
    # Only M9 files are consumed. Simulator/model code is deliberately not imported.
    receipts=read('experiments/results/milestone9-recordings.json')
    report=read('experiments/results/milestone9.json')
    independent=read('experiments/results/milestone9-recomputed.json')
    records=[json.loads(line) for line in (source/'records.jsonl').read_text().splitlines()]
    pointer=read('configs/detector_v1.json'); bundle=read(pointer['detector'])
    if sha(pointer['detector'])!=pointer['sha256']: raise ValueError('Frozen detector changed')
    study=study_metrics(report,records,independent)
    output.mkdir(parents=True); (output/'media').mkdir(); (output/'scenarios').mkdir(); (output/'demo').mkdir()
    grouped=defaultdict(dict); provenance={}
    for recording in receipts['records']:
        if not recording['trace_exact']: raise ValueError('Unverified source footage')
        job=recording['job_id']; episode=source/'episodes'/f'{job}.json.gz'
        data=read(episode); s=data['summary']; method=s['method']
        if method not in METHODS or s['protocol']!='full': continue
        video=Path(recording['video'])
        if sha(video)!=recording['video_sha256']: raise ValueError('M9 footage changed')
        meta=video_metadata(video,s['controls'])
        name=f'{job}.mp4'; shutil.copyfile(video,output/'media'/name)
        with imageio.get_reader(video) as reader: imageio.imwrite(output/'media'/f'{job}.jpg',reader.get_data(0))
        exported={**recording_timeline(data,bundle['thresholds']),'method':method,'label':NAMES[method],
                  'video':f'media/{name}','poster':f'media/{job}.jpg','video_metadata':meta,
                  'source_sha256':{'episode':sha(episode),'video':sha(video)}}
        grouped[s['case_id']][method]=exported
        provenance[episode.as_posix()]=sha(episode); provenance[video.as_posix()]=sha(video)
    scenarios=[]
    # Lead with a genuine fixed-retry success and a DQN failure, not the easiest DQN example.
    for case_id in sorted(grouped,key=lambda c:('source_impulse' not in c,c)):
        recordings=grouped[case_id]
        if set(recordings)!=set(METHODS): raise ValueError('Each exported case requires all three recorded methods')
        hashes={v['source']['initial_physical_sha256'] for v in recordings.values()}
        if len(hashes)!=1: raise ValueError('Paired recordings differ in initial physical state')
        s=next(r for r in records if r['job_id']==recordings['no_recovery']['source']['job_id'])
        baseline=recordings['no_recovery']; failures=[e for e in baseline['events'] if e['kind']=='failure']
        first_frame=min((e['frame'] for e in failures),default=None)
        onset=s['experiment']['onset_step']
        alert_steps=s['alerts']
        pre=[t for t in alert_steps if (onset or 0)<=t<first_frame] if first_frame else []
        case={'id':case_id,'family':s['family'],'severity':s['severity'],'seed':s['seed'],
            'title':'A retry finishes the stack' if 'source_impulse' in case_id else 'Recovering after a dropped grasp',
            'description':'Fixed retry completes the task; the DQN completes physical actions but times out.' if 'source_impulse' in case_id else 'Both recovery methods finish this case; the unprotected policy times out.',
            'max_duration_s':max(v['video_metadata']['duration_s'] for v in recordings.values()),
            'baseline_detection':{'physical_event':first_frame is not None,'advance_alert':bool(pre),
                'first_onset_frame':first_frame,'first_alert_step':min(alert_steps,default=None),
                'lead_controls':first_frame-min(pre) if pre else None},
            'recordings':recordings}
        write(output/'scenarios'/f'{case_id}.json',case)
        scenarios.append({k:case[k] for k in ('id','family','severity','seed','title','description','max_duration_s','baseline_detection')})
    for path in ('experiments/results/milestone9.json','experiments/results/milestone9-recomputed.json',
                 'experiments/results/milestone9-recordings.json',pointer['detector']): provenance[path]=sha(path)
    manifest={'version':1,'exported_at_utc':datetime.now(timezone.utc).isoformat(),'control_hz':20,
        'source':'Frozen M9 full-episode recordings; no new simulation or outcome footage',
        'thresholds':bundle['thresholds'],'signals':list(SIGNALS),'methods':NAMES,'scenarios':scenarios,'study':study,
        'timing':{'video_frame':'Video frame index t shows observation frame t+1, after control t',
            'score':'Score t is causal and measured before control t; plotted at video PTS t/20',
            'post_control_events':'Evaluator onset frame f and primitive end frame f appear at video PTS (f-1)/20',
            'finished_recordings':'The shorter recording holds its last real frame; no additional physics is implied'},
        'demo':{'video':'demo/rescue-lab-60s.mp4','captions':'demo/en.vtt','transcript':'demo/transcript.txt'},
        'source_sha256':provenance,
        'limitations':['Only two M9 scenarios have all three verified recordings; low-severity footage is unavailable',
            'Inspection examples are outcome-selected and do not estimate their population frequency',
            'Primitive completion is a geometry proxy, distinct from native task success',
            'Six core seed groups make intervals coarse; no DQN generalizable-learning or superiority claim']}
    write(output/'manifest.json',manifest)
    write(output/'export-receipt.json',{'status':'passed','recordings':sum(len(r) for r in grouped.values()),
        'scenarios':len(scenarios),'frames_checked':sum(r['video_metadata']['frames'] for g in grouped.values() for r in g.values()),
        'source_sha256':provenance,'manifest_sha256':sha(output/'manifest.json')})
    return manifest
