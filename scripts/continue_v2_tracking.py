"""Finish V2-03 after an annotation-order-only comparison interruption."""

import argparse
import gzip
import json
from pathlib import Path
import time

import numpy as np
import torch

import diagnose_v2_tracking as original


def ordered_contacts(value):
    if isinstance(value,dict):
        return {k:(sorted((ordered_contacts(c) for c in v),key=lambda x:json.dumps(x,sort_keys=True))
                   if k=='contacts' else ordered_contacts(v)) for k,v in value.items()}
    if isinstance(value,list): return [ordered_contacts(v) for v in value]
    return value


def trace(root,path):
    with gzip.open(root/path,'rt') as f: return json.load(f)


def prepare(root):
    root=Path(root); manifest=original.read(root/'manifest.json'); p=manifest['protocol']
    run=original.read(root/'run.json')
    assert run['status']=='failed' and run['error']=='Diagnostic repeat differs' and run['attempts']==8
    a=trace(root,'traces/near_target_drop-211000---0.5.json.gz')
    b=trace(root,'traces/near_target_drop-211000---0.5--repeat.json.gz')
    assert a!=b and ordered_contacts(a)==ordered_contacts(b)
    plan={'reason':'Only unordered contact manifold entries differ. All numeric values and non-contact fields match exactly.',
          'original_run':run,'original_run_sha256':original.sha(root/'run.json'),
          'original_protocol_sha256':original.digest(p),'completed_states':p['states'][:1],
          'remaining_states':p['states'][1:],'already_consumed_controls':run['actual_controls'],
          'comparison':'Sort contact entry lists by full serialized contents. Preserve multiplicities, body orientation, impulses and every numeric value exactly. No physical or numerical tolerance changes.',
          'source_sha256':original.sha('scripts/continue_v2_tracking.py')}
    original.write_json(root/'continuation-plan.json',plan)
    original.write_json(root/'interrupted-run.json',run)
    print(json.dumps(plan,indent=2))


def execute(root):
    root=Path(root); manifest=original.read(root/'manifest.json'); p=manifest['protocol']
    plan=original.read(root/'continuation-plan.json')
    assert plan['source_sha256']==original.sha('scripts/continue_v2_tracking.py')
    assert original.digest(p)==plan['original_protocol_sha256']
    assert original.sha(root/'run.json')==plan['original_run_sha256']
    for path,expected in manifest['input_sha256'].items(): assert original.sha(path)==expected
    records=[json.loads(x) for x in (root/'records.jsonl').read_text().splitlines()]
    assert len(records)==7
    ref=next(r for r in records if r['magnitude']==-.5 and not r['repeat'])
    recovered_path='traces/near_target_drop-211000---0.5--repeat.json.gz'
    completed=trace(root,recovered_path)
    assert ordered_contacts(completed)==ordered_contacts(trace(root,ref['trace']))
    recovered={**ref,'job':ref['job']+'--repeat','repeat':True,'trace':recovered_path,
               'trace_sha256':original.digest(completed),
               'recovered_from_completed_trace':True,
               'contact_order_normalized_sha256':original.digest(ordered_contacts(completed))}
    original.append(root/'records.jsonl',recovered)
    total=plan['already_consumed_controls']; attempts=8; started=time.perf_counter()
    source=Path(p['source'])
    states={s['id']:s for s in (json.loads(x) for x in (source/'states.jsonl').read_text().splitlines())}
    old_records=[json.loads(x) for x in (source/'records.jsonl').read_text().splitlines()]
    runner=original.v202.Runner(original.read('configs/v2_near_target_pilot.json'))
    def consume():
        nonlocal total
        if total>=p['maximum_total_controls']: raise ValueError('Original diagnostic cap exhausted')
        total+=1
    try:
        for sid in plan['remaining_states']:
            case=states[sid]; saved=original.snapshot.load(source/case['state']); runner.restore(saved,case)
            old=next(r for r in old_records if r['state_id']==sid and r['method']=='near_then_fixed' and not r['repeat_of'])
            with gzip.open(source/old['episode'],'rt') as f: old_rows=json.load(f)['controls']
            for _ in range(p['boundary_option_controls']): consume(); runner.tick('near_then_fixed')
            assert runner.rows==old_rows[:runner.step]
            assert runner.executor.active['stage']=='lower' and runner.executor.active['stage_controls']==0
            boundary=runner.capture(); original.snapshot.save(root/'boundaries'/f'{sid}.pt',boundary)
            original.write_json(root/'boundaries'/f'{sid}.json',{'step':runner.step,'replayed_controls':24,
                'source_trace_exact':True,'captured_hashes':original.v202.hashes(boundary)})
            with original.Telemetry(runner) as telemetry:
                consume(); runner.tick('near_then_fixed'); assert runner.rows==old_rows[:runner.step]
                warm={'command':telemetry.command,'physics':telemetry.rows,
                      'post':telemetry.sample('post_control'),'row':runner.rows[-1]}
            warm_path=original.write_trace(root,f'{sid}--warm-original',warm)
            original.append(root/'reproductions.jsonl',{'state_id':sid,'warm_trace':warm_path,'exact_original_trace':True})
            starts=None; primary={}
            for magnitude,repeat in [(m,False) for m in p['magnitudes']]+[(m,True) for m in p['repeat_magnitudes']]:
                attempts+=1; job=f'{sid}--{magnitude:g}'+('--repeat' if repeat else '')
                original.append(root/'attempts.jsonl',{'attempt':attempts,'job':job,'magnitude':magnitude})
                runner.restore(boundary,case); actual=runner.capture(); components=original.v202.hashes(actual)
                drift=original.v202.previous.max_difference(actual['snapshot']['physical_state'],boundary['snapshot']['physical_state'])
                assert drift<=1e-6
                if starts is not None: assert components==starts
                starts=components
                samples=[]; stop='fixed_diagnostic_horizon'
                for index in range(p['maximum_probe_controls']):
                    action=np.array([0.,0.,magnitude if index==0 else 0.,-1.],np.float32)
                    runner.prepare(); before=original.array(runner.env.unwrapped.agent.tcp.pose.p)[0]
                    with original.Telemetry(runner) as telemetry:
                        consume(); following,_,term,trunc,info=runner.env.step(action)
                        runner.experiment.after_step(following,action,info,runner.step,bool(trunc))
                        option=runner.executor.after_step(following,runner.step,bool(term or trunc))
                        post=telemetry.sample('post_control'); after=np.asarray(post['tcp'])
                        assert np.max(abs(original.geometry(following)['tcp']-after))<=1e-6
                        samples.append({'step':runner.step,'action':action.tolist(),
                            'observation_before':original.json_value(runner.observation),
                            'observation_after':original.json_value(following),'command':telemetry.command,
                            'physics':telemetry.rows,'post':post,'option_result':original.json_value(option),
                            'native_info':original.json_value(info),
                            'measurements':original.motion(before,after,telemetry.command['target_world'])})
                    runner.step+=1; runner.observation=following; runner.pending=None
                    if option or term or trunc or runner.step>=200:
                        stop=option['reason'] if option else 'native_end'; break
                path=original.write_trace(root,job,samples); normalized=original.digest(ordered_contacts(samples))
                if repeat: assert normalized==primary[magnitude], 'Actual diagnostic repeat differs'
                else: primary[magnitude]=normalized
                result={'job':job,'state_id':sid,'magnitude':magnitude,'repeat':repeat,'controls':len(samples),
                    'stop':stop,'trace':path,'trace_sha256':original.digest(samples),
                    'contact_order_normalized_sha256':normalized,'pairing':components,
                    'physical_restore_max_difference':drift,'first_control':samples[0]['measurements'],
                    'final_column_error':float(np.linalg.norm(np.asarray(samples[-1]['post']['tcp'])[:2]-boundary['snapshot']['policy_state']['executor']['active']['column_xy']))}
                original.append(root/'records.jsonl',result)
                print(json.dumps({k:result[k] for k in ('job','controls','stop','first_control')}),flush=True)
        original.write_json(root/'run.json',{'status':'complete','attempts':attempts,'actual_controls':total,
            'maximum_controls':p['maximum_total_controls'],'resumed_runner_seconds':time.perf_counter()-started,
            'annotation_order_interruption_retained':True})
    except Exception as error:
        original.append(root/'errors.jsonl',{'type':type(error).__name__,'message':str(error),'controls':total,'attempts':attempts})
        original.write_json(root/'run.json',{'status':'failed','actual_controls':total,'attempts':attempts,'error':str(error)})
        raise
    finally: runner.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('command',choices=('prepare','run'))
    parser.add_argument('--root',default='experiments/v2/tracking-diagnosis-03')
    args=parser.parse_args(); torch.set_num_threads(1)
    if args.command=='prepare': prepare(args.root)
    else: execute(args.root)
