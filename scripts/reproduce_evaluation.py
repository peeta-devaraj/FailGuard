"""Cold-repeat a fixed subset and render deterministic outcome-stratified audit cases."""

import argparse
import json
from pathlib import Path
import imageio.v2 as imageio
import numpy as np
from PIL import Image, ImageDraw
import torch
from failguard import snapshot
from failguard.demonstrations import file_hash
from failguard.evaluation import read_json, passive_detection
from failguard.evaluation_runtime import EvaluationRunner, verify_frozen
from failguard.runtime import write_json


def compare(expected, actual):
    assert len(expected['controls'])==len(actual['controls'])
    for a,b in zip(expected['controls'],actual['controls']):
        for key in ('executed_action','next_observation','decision','disturbance_event','failure_event','primitive_result'):
            assert a[key]==b[key],(key,a['step'])
    assert expected['summary']['success']==actual['summary']['success']


def reproduce(root, render=False):
    root=Path(root); manifest=read_json(root/'manifest.json'); verify_frozen(manifest,root)
    jobs={j['id']:j for j in manifest['jobs']}; cases={c['id']:c for c in manifest['cases']}
    summaries=[json.loads(s) for s in (root/'records.jsonl').read_text().splitlines()] if render else []
    destination=root/('videos' if render else 'reproduction'); destination.mkdir(exist_ok=False)
    chosen=[]
    if render:
        candidates=[r for r in summaries if r['protocol']=='full' and r['method']=='dqn_seed_1']
        predicates={
            'successful_task_after_intervention':lambda r:r['success'] and r['interventions']>0,
            'failed_task_after_intervention':lambda r:not r['success'] and r['interventions']>0,
            'primitive_complete_task_failed':lambda r:not r['success'] and any(p['primitive_completed'] for p in r['primitive_outcomes'] if p['name'] in ('realign','regrasp')),
        }
        selected_cases={}
        for label,predicate in predicates.items():
            available=[r for r in candidates if predicate(r)]
            if available: selected_cases.setdefault(available[0]['case_id'],[]).append(label)
        baselines=[r for r in summaries if r['protocol']=='full' and r['method']=='no_recovery']
        for r in baselines:
            detection=passive_detection(r,r['alerts'])
            if detection['physical'] and not detection['detected']:
                selected_cases.setdefault(r['case_id'],[]).append('missed_physical_detection'); break
        for case_id,labels in selected_cases.items():
            for method in ('no_recovery','fixed_retry','dqn_seed_1'):
                chosen.append((jobs[f'{case_id}--full--{method}'],labels))
    else:
        # Fixed scenario-prefix rule, independent of whether the recorded outcome is favorable.
        first=manifest['settings']['core_seeds'][0]
        core=next(c for c in manifest['cases'] if c['population']=='core' and c['seed']==first and c['family']=='source_impulse' and c['severity']=='medium')
        for protocol in ('full','strict'):
            for method in manifest['settings']['strict_methods']:
                chosen.append((jobs[f"{core['id']}--{protocol}--{method}"],['fixed_prefix_reproduction']))
        for population in ('nominal','geometry'):
            case=next(c for c in manifest['cases'] if c['population']==population)
            chosen.append((jobs[f"{case['id']}--full--dqn_seed_1"],['fixed_prefix_reproduction']))
    runner=EvaluationRunner(manifest['settings'],render=render); receipts=[]
    try:
        for job,labels in chosen:
            case=cases[job['case_id']]; expected=read_json(root/'episodes'/f"{job['id']}.json.gz")
            initial=snapshot.load(root/'states'/f"{case['id']}-initial.pt")
            branch=snapshot.load(root/'states'/f"{case['id']}-branch.pt") if job['protocol']=='strict' else None
            video=destination/f"{job['id']}.mp4"; writer=imageio.get_writer(video,fps=20) if render else None
            try: actual=runner.run(case,job,initial,branch,writer)
            finally:
                if writer: writer.close()
            compare(expected,actual)
            receipt={'job_id':job['id'],'labels':labels,'trace_exact':True,'success':actual['summary']['success'],
                     'controls':actual['summary']['controls'],'primitive_outcomes':actual['summary']['primitive_outcomes']}
            if render:
                with imageio.get_reader(video) as reader:
                    frames=reader.count_frames(); assert frames==actual['summary']['controls']
                    events=actual['summary']['experiment']['failure_events']
                    physical=[e for e in events if e['type'] in ('grasp_failure','object_drop','placement_failure')]
                    event=physical[0] if physical else None
                    control_points=[1,actual['summary']['controls']]
                    if event: control_points += [event['onset_frame'],event['confirmation_frame']]
                    control_points += [p['end_step'] for p in actual['summary']['primitive_outcomes'] if p['name'] in ('realign','regrasp')]
                    control_points=sorted(set(control_points))[:6]
                    strip=Image.new('RGB',(256*len(control_points),300),'white')
                    for column,frame in enumerate(control_points):
                        pixels=reader.get_data(frame-1); row=actual['controls'][frame-1]
                        tile=Image.fromarray(pixels).resize((256,256)); strip.paste(tile,(column*256,44))
                        width=sum(row['next_observation'][0][7:9]); z=row['next_observation'][0][27]
                        ImageDraw.Draw(strip).text((column*256+3,3),f"frame {frame}; z={z:.3f}; fingers={width:.3f}\nsuccess={row['success']}; grasped={row['evaluator_info']['is_cubeA_grasped'][0]}",fill='black')
                    png=destination/f"{job['id']}.png"; strip.save(png)
                receipt.update(video=video.as_posix(),video_sha256=file_hash(video),frames=frames,
                    frame_strip=png.as_posix(),review_frames=control_points,first_physical_event=event)
            receipts.append(receipt); print(json.dumps({'job':job['id'],'trace_exact':True,'rendered':render}),flush=True)
            write_json(destination/'receipt.json',{'status':'passed','selection':'First case per declared outcome category; all selected outcomes retained' if render else 'Fixed scenario prefixes and methods, declared in the reproduction script',
                'category_scope':'Categories describe the selected DQN outcome or baseline missed detection; same-case comparator clips retain their own outcomes',
                'records':receipts})
        return receipts
    finally: runner.close()


if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--root',default='experiments/evaluation/m9-v1'); p.add_argument('--render',action='store_true')
    a=p.parse_args(); torch.set_num_threads(1); reproduce(a.root,a.render)
