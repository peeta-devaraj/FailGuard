"""Recompute M7 accounting from physical traces and optionally run a physics smoke case."""

import argparse
import json
from pathlib import Path
import uuid
import numpy as np
import torch
from failguard.demonstrations import file_hash
from failguard.recovery import RecoveryExecutor
from failguard.runtime import write_json


def check():
    pointer=json.loads(Path('configs/recovery_pilot_v1.json').read_text())
    report=json.loads(Path(pointer['pilot']).read_text())
    config=json.loads(Path('configs/recovery_v1.json').read_text())
    assert report['status']=='passed' and report['config_sha256']==file_hash('configs/recovery_v1.json')
    assert file_hash(pointer['pilot'])==pointer['sha256']
    summaries=[]; groups={}; max_command_delta=0.
    for e in report['episodes']:
        rows=[json.loads(s) for s in (Path(e['output'])/'steps.jsonl').read_text().splitlines()]
        assert len(rows)==e['steps']<=200 and e['interventions']<=2
        assert e['seed'] in config['development_seeds']
        executor=RecoveryExecutor(config)
        attempts=0; completed=[]
        accepted={d['step']:d for d in e['decisions'] if d['accepted']}
        for t,row in enumerate(rows):
            observation=np.asarray(row['observation'],dtype=np.float32)
            following=np.asarray(row['next_observation'],dtype=np.float32)
            assert row['step_index']==t
            if t: assert rows[t-1]['next_observation']==row['observation']
            assert np.isfinite(row['executed_action']).all() and max(abs(x) for x in row['executed_action'])<=1
            if t in accepted:
                d=accepted[t]
                assert executor.eligibility(observation,t)==d['eligibility']
                executor.start(d['requested'],observation,t,e['trigger'])
                attempts+=d['requested'] in ('realign','regrasp')
            expected=executor.command(observation,row['base_action'],t)
            saved=np.asarray(row['selected_action'],dtype=np.float32)
            max_command_delta=max(max_command_delta,float(abs(expected-saved).max()))
            np.testing.assert_array_equal(expected,saved)
            if row['recovery'] and row['recovery']['name'] in ('realign','regrasp'):
                assert np.linalg.norm(expected[:3])<=.500001
            outcome=executor.after_step(following,t,row['native_terminated'] or row['truncated'])
            if outcome:
                assert outcome['name']==row['recovery_completed']['name']
                assert outcome['duration']==row['recovery_completed']['duration']
                assert outcome['primitive_completed']==row['recovery_completed']['primitive_completed']
                assert outcome['return_to_policy']==row['policy_queue_reset']
                assert outcome['duration']<=config['durations'][outcome['name']]
                completed.append(outcome)
        assert attempts==e['interventions']==executor.interventions
        assert e['success']==rows[-1]['task_success']
        assert e['intervention_cost']==attempts*.05
        assert e['aborted']==executor.aborted
        assert e['recovery_controls']==sum(r['recovery'] is not None and r['recovery']['name']!='continue' for r in rows)
        key=(e['seed'],e['family'])
        groups.setdefault(key,[]).append(e['initial_physical_sha256'])
        summaries.append({'seed':e['seed'],'family':e['family'],'trigger':e['trigger'],'method':e['comparison_method'],
            'success':e['success'],'steps':len(rows),'physical_attempts':attempts,
            'primitive_completed':sum(r['primitive_completed'] for r in completed if r['name'] in ('realign','regrasp'))})
    assert all(len(set(hashes))==1 for hashes in groups.values())
    # Compare each scenario's natural prefix up to its first recovery action.
    for seed,family in groups:
        episodes=[e for e in report['episodes'] if e['seed']==seed and e['family']==family]
        baseline=next(e for e in episodes if e['trigger']=='detector' and e['comparison_method']=='no_recovery')
        expected=[json.loads(s) for s in (Path(baseline['output'])/'steps.jsonl').read_text().splitlines()]
        for e in episodes:
            rows=[json.loads(s) for s in (Path(e['output'])/'steps.jsonl').read_text().splitlines()]
            for row,base in zip(rows,expected):
                if row['recovery'] is not None: break
                assert row['executed_action']==base['executed_action'] and row['next_observation']==base['next_observation']
    result={'status':'passed','episodes':len(summaries),'matched_initial_scenarios':len(groups),
            'cross_platform_command_atol':0,'max_recomputed_command_delta':max_command_delta,
            'recomputed':summaries,'aggregate':report['aggregate']}
    write_json(Path('experiments/results/milestone7-recomputed.json'),result)
    print(json.dumps({'status':'passed','episodes':len(summaries),'matched_scenarios':len(groups)}))


if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--physics',action='store_true'); args=p.parse_args()
    torch.set_num_threads(1)
    if args.physics:
        from failguard.recovery_runtime import run_recovery
        config=json.loads(Path('configs/recovery_v1.json').read_text())
        results=[]
        for primitive in ('realign','regrasp'):
            r=run_recovery(config,40000,'source_impulse','no_recovery','confirmed_failure',
                Path('experiments/recovery')/f'verify-{primitive}-{uuid.uuid4().hex[:10]}',controlled_action=primitive,snapshot_check=True)
            assert r['success'] and r['interventions']==1 and r['active_snapshot_two_cold_branches_exact']
            results.append(r)
        write_json(Path('experiments/results/milestone7-physics.json'),{'status':'passed','episodes':results})
        print(json.dumps({'status':'passed','primitives':2,'active_snapshots_exact':True}))
    else: check()
