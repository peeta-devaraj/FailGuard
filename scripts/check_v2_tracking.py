"""Reconstruct V2-03 diagnostic measurements and preservation without physics."""

import argparse
from collections import defaultdict
import csv
import gzip
import hashlib
import json
from pathlib import Path

import numpy as np


def read(path): return json.loads(Path(path).read_text())
def lines(path): return [json.loads(x) for x in Path(path).read_text().splitlines()]
def load(root,path):
    with gzip.open(root/path,'rt') as f: return json.load(f)
def sha(path):
    value=hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''): value.update(block)
    return value.hexdigest()
def canonical(value):
    if isinstance(value,dict):
        return {k:(sorted((canonical(x) for x in v),key=lambda x:json.dumps(x,sort_keys=True))
                   if k=='contacts' else canonical(v)) for k,v in value.items()}
    if isinstance(value,list): return [canonical(x) for x in value]
    return value
def digest(value): return hashlib.sha256(json.dumps(value,sort_keys=True,allow_nan=False).encode()).hexdigest()


def check(root):
    root=Path(root); manifest=read(root/'manifest.json'); p=manifest['protocol']; run=read(root/'run.json')
    records=lines(root/'records.jsonl'); primary={(r['state_id'],r['magnitude']):r for r in records if not r['repeat']}
    attempts=lines(root/'attempts.jsonl'); reproduction=lines(root/'reproductions.jsonl')
    assert run['status']=='complete' and len(records)==len(attempts)==24
    assert len(primary)==18 and len(reproduction)==3
    starts={}; rows=[]; grouped=defaultdict(list); cold_warm=[]; repeats=[]; active_contacts=defaultdict(int)
    maximum_measurement_error=0.; fk_errors=[]; margins=[]; joint_error=[]; joint_path=[]; total_probe=0
    for r in records:
        samples=load(root,r['trace']); assert len(samples)==r['controls']<=3
        assert digest(samples)==r['trace_sha256']
        starts.setdefault(r['state_id'],r['pairing']); assert starts[r['state_id']]==r['pairing']
        assert r['physical_restore_max_difference']<=1e-6
        total_probe+=len(samples)
        if r['repeat']:
            old=load(root,primary[r['state_id'],r['magnitude']]['trace'])
            assert canonical(samples)==canonical(old)
            repeats.append({'job':r['job'],'raw_equal':samples==old,'all_values_equal_after_contact_sort':True})
        initial_xy=np.asarray(samples[0]['physics'][0]['tcp'])[:2]
        path_error=0.
        for i,s in enumerate(samples):
            assert s['action']==[0.,0.,r['magnitude'] if i==0 else 0.,-1.] or np.allclose(
                s['action'],[0,0,r['magnitude'] if i==0 else 0,-1],rtol=0,atol=1e-8)
            before=np.asarray(s['physics'][0]['tcp']); after=np.asarray(s['post']['tcp']); command=s['command']
            target=np.asarray(command['target_world']); observed=after-before; requested=target-before
            for key,actual in (('requested_xyz_metres',requested),('observed_xyz_metres',observed),('error_xyz_metres',after-target)):
                assert np.max(abs(np.asarray(s['measurements'][key])-actual))<1e-12
            maximum_measurement_error=max(maximum_measurement_error,
                float(np.max(abs(np.asarray(s['observation_before']).reshape(-1)[18:21]-before))),
                float(np.max(abs(np.asarray(s['observation_after']).reshape(-1)[18:21]-after))))
            assert maximum_measurement_error<=1e-6
            assert np.max(abs(np.asarray(command['scaled_arm_action'])-.1*np.asarray(command['normalized_arm_action'])))<1e-8
            assert not command['ik_none']
            fk_error=float(np.linalg.norm(np.asarray(command['fk_target_world'])-target))
            fk_errors.append(fk_error); margins.append(command['minimum_target_arm_margin'])
            assert command['minimum_target_arm_margin']>0
            for sample in s['physics']+[s['post']]:
                assert np.max(abs(np.asarray(sample['tcp'])-sample['arm_link_tcp']))<=1e-6
                path_error=max(path_error,float(np.linalg.norm(np.asarray(sample['tcp'])[:2]-initial_xy)))
                # First cold pre-physics contact cache may refer to reset, not restored poses.
                if sample['phase']=='before_physics' and sample['physics_index']==1: continue
                for contact in sample['contacts']:
                    if np.linalg.norm(contact['impulse'])<=1e-10: continue
                    names=contact['bodies']; robot=any('panda' in n for n in names)
                    if robot and any('cubeA' in n for n in names): active_contacts['robot_source']+=1
                    if robot and any('cubeB' in n for n in names): active_contacts['robot_target']+=1
                    if robot and any('table' in n for n in names): active_contacts['robot_table']+=1
                    if any('cubeA' in n for n in names) and any('cubeB' in n for n in names): active_contacts['source_target']+=1
        first=samples[0]; c=first['command']; idx=c['arm_joint_indices']
        desired=np.asarray(c['target_qpos'])[idx]-np.asarray(c['initial_qpos'])[idx]
        actual=np.asarray(first['post']['qpos'])[idx]-np.asarray(c['initial_qpos'])[idx]
        mask=abs(desired)>.001
        fraction=(actual[mask]/desired[mask]).tolist()
        goal_error=float(np.linalg.norm(np.asarray(c['target_qpos'])[idx]-np.asarray(first['post']['qpos'])[idx]))
        modeled=max(float(np.linalg.norm(np.asarray(x['tcp'])[:2]-c['joint_linear_path'][0]['tcp'][:2])) for x in c['joint_linear_path'])
        record={'state_id':r['state_id'],'magnitude':r['magnitude'],'repeat':r['repeat'],'controls':len(samples),
            'stop':r['stop'],'requested_xyz_mm':(1000*np.asarray(first['measurements']['requested_xyz_metres'])).tolist(),
            'observed_xyz_mm':(1000*np.asarray(first['measurements']['observed_xyz_metres'])).tolist(),
            'error_xyz_mm':(1000*np.asarray(first['measurements']['error_xyz_metres'])).tolist(),
            'first_lateral_mm':1000*first['measurements']['lateral_metres'],
            'maximum_path_lateral_mm':1000*path_error,'final_column_mm':1000*r['final_column_error'],
            'ik_fk_error_mm':1000*float(np.linalg.norm(np.asarray(c['fk_target_world'])-c['target_world'])),
            'target_arm_margin_radians':c['minimum_target_arm_margin'],'joint_tracking_error_radians':goal_error,
            'joint_progress_fractions':fraction,'uniform_joint_path_lateral_mm':1000*modeled}
        rows.append(record)
        if not r['repeat']: grouped[r['magnitude']].append(record)
        if not r['repeat'] and r['magnitude']==-.5:
            joint_error.append(goal_error); joint_path.append(1000*modeled)
    for reproduction_row in reproduction:
        warm=load(root,reproduction_row['warm_trace']); sid=reproduction_row['state_id']; row=warm['row']
        original=load(Path(p['source']),f'episodes/{sid}--near_then_fixed.json.gz')['controls'][row['step']]
        assert row==original and reproduction_row['exact_original_trace']
        cold=load(root,primary[sid,-.5]['trace'])[0]
        warm_delta=np.asarray(warm['post']['tcp'])-np.asarray(row['observation']).reshape(-1)[18:21]
        cold_delta=np.asarray(cold['measurements']['observed_xyz_metres'])
        cold_warm.append({'state_id':sid,'warm_xyz_mm':(1000*warm_delta).tolist(),
            'cold_xyz_mm':(1000*cold_delta).tolist(),'maximum_warm_cold_delta_mm':float(1000*np.max(abs(warm_delta-cold_delta)))})
    computed_controls=3*(p['boundary_option_controls']+1)+total_probe
    assert computed_controls==run['actual_controls']<=160
    summary=[]
    for magnitude in p['magnitudes']:
        rr=grouped[magnitude]; assert len(rr)==3
        summary.append({'magnitude':magnitude,'requested_z_mm':100*magnitude,
            'first_lateral_mm_range':[min(x['first_lateral_mm'] for x in rr),max(x['first_lateral_mm'] for x in rr)],
            'observed_z_mm_range':[min(x['observed_xyz_mm'][2] for x in rr),max(x['observed_xyz_mm'][2] for x in rr)],
            'maximum_path_lateral_mm':max(x['maximum_path_lateral_mm'] for x in rr),
            'guard_stops':sum(x['stop']!='fixed_diagnostic_horizon' for x in rr)})
    fk_check=read(root/'fk-post-check.json'); assert fk_check['status']=='passed'
    changed=[path for path,h in manifest['protected_sha256'].items() if not Path(path).is_file() or sha(path)!=h]
    assert not changed,changed
    result={'status':'passed','compute':run,'probe_matrix':summary,'warm_cold':cold_warm,
        'repeats':repeats,'protected_files':len(manifest['protected_sha256']),'changed_files':changed,
        'maximum_observation_link_difference_mm':maximum_measurement_error*1000,
        'maximum_ik_fk_target_error_mm':max(fk_errors)*1000,
        'minimum_target_arm_joint_margin_radians':min(margins),
        'maximum_fk_post_difference_mm':fk_check['maximum_position_error_metres']*1000,
        'large_pulse_joint_tracking_error_radians':joint_error,
        'large_pulse_uniform_joint_path_lateral_mm':joint_path,'nonzero_contact_samples':dict(active_contacts),
        'rows':rows,'qualification':'Three fixed diagnostic states, one pulse and at most two holds. No recovery task outcomes or new parameters selected.'}
    (root/'analysis.json').write_text(json.dumps(result,indent=2)+'\n')
    with (root/'measurements.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,list(rows[0])); writer.writeheader(); writer.writerows(rows)
    print(json.dumps({k:v for k,v in result.items() if k!='rows'},indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('--root',default='experiments/v2/tracking-diagnosis-03')
    check(parser.parse_args().root)
