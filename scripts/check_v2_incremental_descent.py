"""Independently reconstruct the V2-04 Stage A gate from physical traces."""

import argparse
from collections import Counter
import csv
import gzip
import hashlib
import json
from pathlib import Path
import xml.etree.ElementTree as ET

import numpy as np


def read(path): return json.loads(Path(path).read_text())
def lines(path): return [json.loads(x) for x in Path(path).read_text().splitlines()]
def trace(root,path):
    with gzip.open(root/path,'rt') as f: return json.load(f)
def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''): h.update(block)
    return h.hexdigest()
def normalize(x):
    if isinstance(x,dict):
        return {k:(sorted((normalize(c) for c in v),key=lambda y:json.dumps(y,sort_keys=True))
                   if k=='contacts' else normalize(v)) for k,v in x.items()}
    if isinstance(x,list): return [normalize(v) for v in x]
    return x
def digest(x): return hashlib.sha256(json.dumps(x,sort_keys=True,allow_nan=False).encode()).hexdigest()
def native_flag(x):
    while isinstance(x,list):
        assert len(x)==1; x=x[0]
    assert isinstance(x,bool)
    return x


def check(root):
    root=Path(root); manifest=read(root/'manifest.json'); p=manifest['protocol']; run=read(root/'stage-a-run.json')
    records=lines(root/'records.jsonl'); attempts=lines(root/'attempts.jsonl'); audit=read(root/'snapshot-audit.json')
    primary={r['state_id']:r for r in records if not r['repeat']}
    assert run['status']=='complete' and len(records)==len(attempts)==6 and set(primary)==set(p['stage_a']['states'])
    assert sum(r['controls'] for r in records)==run['actual_controls']<=500
    assert not run['stage_b_registered'] and run['stage_b_continuations']==0
    summaries=[]; reasons=Counter(); table=[]; controller_checks=0
    for r in records:
        samples=trace(root,r['trace']); assert len(samples)==r['controls']<=82
        assert digest(samples)==r['trace_sha256']
        assert digest(normalize(samples))==r['contact_order_normalized_sha256']
        if r['repeat']:
            reference=primary[r['state_id']]
            assert r['pairing']==reference['pairing']
            assert normalize(samples)==normalize(trace(root,reference['trace']))
        assert r['physical_restore_max_difference']<=1e-6
        assert r['initial_step']+len(samples)==r['final_step']<=200
        assert r['full_option_elapsed_controls']==24+len(samples)<=106 and r['interventions']==1
        assert [s['row']['step'] for s in samples]==list(range(r['initial_step'],r['final_step']))
        first= samples[0]['physics'][0]; initial_z=first['tcp'][2]
        goal=samples[0]['row']['recovery']['lower_goal']; column=samples[0]['row']['recovery']['column_xy']
        peaks=Counter(); limits_seen=set(); transition=None
        for index,s in enumerate(samples):
            row=s['row']; option=row['recovery']; selected=np.asarray(row['selected_action'])
            assert row['executed_action']==row['selected_action'] and row['interventions']==1
            assert np.linalg.norm(selected[:2])<1e-8 and np.linalg.norm(selected[:3])<=.500001 and abs(selected[3])<=1
            if option['stage']=='lower':
                assert -.05000001<=selected[2]<=0
                z=np.asarray(row['observation']).reshape(-1)[20]
                expected=0 if option.get('guard_failure') else np.clip(8*(goal[2]-z),-.05,0)
                assert abs(selected[2]-expected)<1e-6
                assert option['stage_controls']<64
            assert option['duration']==24+index
            assert np.max(abs(np.asarray(s['command']['scaled_arm_action'])-.1*selected[:3]))<1e-8
            controller_checks+=1
            after=np.asarray(s['post']['tcp']); before=np.asarray(s['physics'][0]['tcp'])
            assert np.max(abs(np.asarray(s['metrics']['per_step_delta_xyz'])-(after-before)))<1e-12
            assert abs(s['metrics']['vertical_progress']-(initial_z-after[2]))<1e-12
            assert abs(s['metrics']['remaining_z']-(after[2]-goal[2]))<1e-12
            for x in s['physics']+[s['post']]:
                tcp=np.asarray(x['tcp']); source=np.asarray(x['source_pose'][:3]); target=np.asarray(x['target_pose'][:3])
                values={'tcp_column':np.linalg.norm(tcp[:2]-column),
                        'source_column':np.linalg.norm((source-target)[:2]),
                        'target_motion':np.linalg.norm(target-option['target_anchor']),
                        'carry_offset':np.linalg.norm(tcp-source-option['carry_offset']),
                        'tcp_source':np.linalg.norm(tcp-source),'width':sum(x['qpos'][7:9])}
                for name,value in values.items(): peaks[name]=max(peaks[name],float(value))
                if values['tcp_column']>.003 or values['source_column']>.012: limits_seen.add('placement_column_lost')
                if values['target_motion']>.003: limits_seen.add('target_moved')
                if any(np.any(v<[-.3,-.3,.012]) or np.any(v>[.3,.3,.3]) for v in (tcp,source,target)):
                    limits_seen.add('observation_outside_workspace')
                if option['stage']=='lower':
                    if values['carry_offset']>.025: limits_seen.add('carry_offset_lost')
                    if values['width']>=.07 or values['tcp_source']>.045: limits_seen.add('holding_proxy_lost')
                    for pose in (x['source_pose'],x['target_pose']):
                        q=np.asarray(pose[3:]); cosine=1-2*(q[1]**2+q[2]**2)
                        if abs(np.linalg.norm(q)-1)>.001 or cosine<.9781476007338057: limits_seen.add('pose_tilted')
                        peaks['tilt_degrees']=max(peaks['tilt_degrees'],float(np.degrees(np.arccos(np.clip(cosine,-1,1)))))
            # Physical observations and telemetry must describe the same state.
            a=np.asarray(row['next_observation']).reshape(-1)
            assert max(np.max(abs(a[18:21]-after)),np.max(abs(a[25:28]-s['post']['source_pose'][:3])),
                       np.max(abs(a[32:35]-s['post']['target_pose'][:3])))<1e-6
            next_active=s['active_after']; result=row['primitive_result']
            if option['stage']=='lower' and ((next_active and next_active['stage']=='release_retreat')
                    or (result and result['stage']=='release_retreat')):
                assert option['stage_controls']+1==64
                transition={'step':row['step']+1,'lower_controls':64,'remaining_z_metres':float(after[2]-goal[2]),
                            'within_5mm':abs(after[2]-goal[2])<=.005}
            table.append({'state':r['state_id'],'repeat':r['repeat'],'step':row['step'],'stage':option['stage'],
                'normalized_z':selected[2],'target_step_mm':.1*selected[2]*1000,
                'observed_dx_mm':1000*(after-before)[0],'observed_dy_mm':1000*(after-before)[1],
                'observed_dz_mm':1000*(after-before)[2],'tcp_column_mm':s['metrics']['tcp_column']*1000,
                'vertical_progress_mm':(initial_z-after[2])*1000,'remaining_z_mm':(after[2]-goal[2])*1000,
                'source_column_mm':s['metrics']['source_column']*1000,'target_motion_mm':s['metrics']['target_motion']*1000})
        assert transition==r['lower_transition'] and sorted(limits_seen)==r['observed_limit_failures']
        safe=bool(transition and transition['within_5mm'] and not limits_seen)
        assert safe==r['safe_full_descent']
        final=samples[-1]['row']; result=final['primitive_result']
        assert r['primitive_completed']==bool(result and result['primitive_completed'])
        assert r['native_task_success']==(native_flag(final['native_info']['success']) and not final['aborted'])
        if limits_seen: assert r['stop'] in limits_seen or r['stop']=='observed_limit_stop'
        if not r['repeat']:
            reasons[r['stop']]+=1
            summaries.append({'state_id':r['state_id'],'controls':r['controls'],'stop':r['stop'],
                'full_descent':safe,'primitive_completed':r['primitive_completed'],'native_task_success':r['native_task_success'],
                'vertical_progress_mm':r['vertical_progress_metres']*1000,'remaining_z_mm':r['remaining_z_metres']*1000,
                'maximum_tcp_column_mm':peaks['tcp_column']*1000,'maximum_source_column_mm':peaks['source_column']*1000,
                'maximum_target_motion_mm':peaks['target_motion']*1000,'maximum_tilt_degrees':peaks['tilt_degrees'],
                'maximum_gripper_width_mm':peaks['width']*1000,
                'maximum_tcp_source_distance_mm':peaks['tcp_source']*1000,'maximum_carry_offset_drift_mm':peaks['carry_offset']*1000})
    changed=[name for name,h in manifest['protected_sha256'].items() if not Path(name).is_file() or sha(name)!=h]
    assert not changed,changed
    xml=ET.parse('experiments/v2/incremental-descent-04-tests.xml').getroot()
    suites=list(xml.iter('testsuite')); assert all(int(x.get('failures','0'))==int(x.get('errors','0'))==0 for x in suites)
    tests=sum(int(x.get('tests','0')) for x in suites)
    passed=all(r['safe_full_descent'] for r in primary.values()) and audit['passed']
    result={'stage_a':'PASS' if passed else 'NO-GO','stage_b':{'status':'registration_required' if passed else 'not_run_stage_a_failed',
        'registered_scenarios':0,'continuations':0},'primary_attempts':3,'completed_descents':sum(s['full_descent'] for s in summaries),
        'failed_descents':sum(not s['full_descent'] for s in summaries),'primitive_completions':sum(s['primitive_completed'] for s in summaries),
        'native_task_successes':sum(s['native_task_success'] for s in summaries),'failure_reasons':dict(reasons),
        'physical_measurements':summaries,'compute':run,
        'checks':{'status':'passed','records':len(records),'exact_repeats_with_contact_order_normalized':3,
                  'controller_scaled_actions_checked':controller_checks,'mid_option_snapshot_audit':audit['passed'],
                  'focused_tests':tests,'protected_files':len(manifest['protected_sha256']),'changed_files':changed},
        'qualification':'Stage A is conditional physical feasibility from saved development boundaries; native flags are not substituted for descent or primitive completion.'}
    (root/'analysis.json').write_text(json.dumps(result,indent=2)+'\n')
    with (root/'tracking.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,list(table[0])); writer.writeheader(); writer.writerows(table)
    print(json.dumps(result,indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('--root',default='experiments/v2/incremental-descent-04')
    check(parser.parse_args().root)
