"""Independently reconstruct physical accounting and paired M9 success metrics."""

import argparse
import json
from pathlib import Path
from types import SimpleNamespace
import numpy as np
import torch
from failguard.demonstrations import file_hash
from failguard.disturbances import DisturbanceConfig, DisturbanceExperiment
from failguard.evaluation import read_json, validate_episode, verify_pair, PHYSICAL
from failguard.evaluation_runtime import verify_frozen
from failguard.recovery import RecoveryExecutor
from failguard.simulation import json_value
from failguard.runtime import write_json


def same(a,b):
    if isinstance(a,dict):
        assert a.keys()==b.keys()
        for k in a: same(a[k],b[k])
    elif isinstance(a,list):
        assert len(a)==len(b)
        for x,y in zip(a,b): same(x,y)
    elif isinstance(a,(float,int)) and not isinstance(a,bool):
        np.testing.assert_allclose(a,b,rtol=1e-6,atol=1e-8)
    else: assert a==b,(a,b)


def check(root, receipt):
    root=Path(root); manifest=read_json(root/'manifest.json'); verify_frozen(manifest,root)
    metrics=read_json(root/'metrics.json'); records=[]; pairs=[]; baselines={}
    config=read_json('configs/recovery_v1.json'); controls=0
    for job in manifest['jobs']:
        data=read_json(root/'episodes'/f"{job['id']}.json.gz"); s=validate_episode(data); records.append(s)
        rows=data['controls']; controls+=len(rows)
        mass=next((e.get('mass_kg',.064) for e in s['experiment']['disturbances']),.064)
        env=SimpleNamespace(unwrapped=SimpleNamespace(sim_freq=100,cubeA=SimpleNamespace(
            _bodies=[SimpleNamespace(mass=mass)],apply_force=lambda force:None)))
        experiment=DisturbanceExperiment(DisturbanceConfig(**s['experiment']['config']))
        experiment.reset(np.asarray(rows[0]['observation'],dtype=np.float32))
        executor=RecoveryExecutor(config)
        for i,row in enumerate(rows):
            obs=np.asarray(row['observation'],dtype=np.float32)
            following=np.asarray(row['next_observation'],dtype=np.float32)
            for key in ('base_action','selected_action','executed_action'):
                action=np.asarray(row[key]); assert action.shape==(4,) and np.isfinite(action).all() and np.max(abs(action))<=1
            assert obs.shape==following.shape==(1,48) and np.isfinite(obs).all() and np.isfinite(following).all()
            if row['decision']:
                action=row['decision']['action']; assert row['decision']['mask'][('continue','abort','realign','regrasp').index(action)]
                executor.start(action,obs,i,row['decision']['trigger'])
            selected=executor.command(obs,row['base_action'],i)
            np.testing.assert_array_equal(selected,np.asarray(row['selected_action'],dtype=np.float32))
            assert row['phase']==experiment.phases.phase
            executed,events=experiment.before_step(env,obs,selected,i)
            np.testing.assert_array_equal(executed,np.asarray(row['executed_action'],dtype=np.float32))
            same(json_value(events),row['disturbance_event'])
            failures=experiment.after_step(following,selected,row['evaluator_info'],i,row['truncated'])
            same(json_value(failures),row['failure_event'])
            completed=executor.after_step(following,i,row['terminated'] or row['truncated'])
            same(json_value(completed),row['primitive_result'])
        same(json_value(experiment.summary()),s['experiment'])
        assert executor.interventions==s['interventions'] and executor.aborted==s['aborted']
        same(json_value(executor.completed),s['primitive_outcomes'])
        if s['method']=='no_recovery': baselines[(s['case_id'],s['protocol'])]=data
        if s['protocol']!='oracle':
            pairs.append(verify_pair(baselines[(s['case_id'],s['protocol'])],data,s['protocol']=='strict'))
    # Separate implementation of point estimates and paired seed bootstrap.
    selected=[r for r in records if r['protocol']=='full' and r['method']=='dqn_seed_1']
    independently_recomputed={}
    for population in ('core','nominal','geometry'):
        for condition in ('clean','disturbed'):
            group=[r for r in selected if r['population']==population and (r['family']=='none')==(condition=='clean')]
            if not group: continue
            key=f'full/{population}/{condition}'; independently_recomputed[key]={}
            for method in manifest['settings']['methods']:
                sample=[r for r in records if r['protocol']=='full' and r['method']==method and r['population']==population
                        and (r['family']=='none')==(condition=='clean')]
                actual=metrics['methods'][key][method]
                assert actual['episodes']==len(sample) and actual['successes']==sum(r['success'] for r in sample)
                expected={'success_rate':sum(r['success'] for r in sample)/len(sample),
                    'mean_controls':sum(r['controls'] for r in sample)/len(sample),
                    'mean_interventions':sum(r['interventions'] for r in sample)/len(sample)}
                intervention=[r for r in sample if r['interventions']>0]
                expected['conditional_recovery_success']=sum(r['success'] for r in intervention)/len(intervention) if intervention else None
                for k,v in expected.items(): assert v==actual['estimates'][k],(key,method,k)
            for baseline in ('no_recovery','fixed_retry','random_valid'):
                reference={r['case_id']:r for r in records if r['protocol']=='full' and r['method']==baseline}
                seeds=sorted({r['seed'] for r in group}); per_seed={seed:[] for seed in seeds}
                for r in group: per_seed[r['seed']].append(int(r['success'])-int(reference[r['case_id']]['success']))
                rng=np.random.default_rng(manifest['settings']['bootstrap_seed']); draws=[]
                for _ in range(manifest['settings']['bootstrap_repetitions']):
                    sample=[v for seed in rng.choice(seeds,size=len(seeds)) for v in per_seed[seed]]
                    draws.append(sum(sample)/len(sample))
                estimate=sum(v for rows in per_seed.values() for v in rows)/len(group)
                interval=np.percentile(draws,[2.5,97.5]).tolist()
                saved=metrics['paired_selected_dqn'][key][baseline]
                assert estimate==saved['estimates']['success_lift']
                assert interval==saved['seed_cluster_bootstrap']['percentile_95']['success_lift']
                independently_recomputed[key][baseline]={'success_lift':estimate,'interval_95':interval}
    for p,digest in manifest['protected_sha256'].items(): assert file_hash(p)==digest,p
    assert len(records)==metrics['episodes']==len(manifest['jobs'])
    result={'status':'passed','episodes':len(records),'controls_reconstructed':controls,'pairs_checked':len(pairs),
        'independent_primary_metrics':independently_recomputed,'protected_artifacts_unchanged':len(manifest['protected_sha256']),
        'reconstructed':'Frozen physical executor, bounds, option durations, intervention counts, phase scheduling, disturbance execution, evaluator events, terminal outcomes and paired success intervals'}
    write_json(Path(receipt),result)
    print(json.dumps(result),flush=True)
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--root',default='experiments/evaluation/m9-v1')
    p.add_argument('--receipt',default='experiments/results/milestone9-recomputed.json')
    a=p.parse_args(); torch.set_num_threads(1); check(a.root,a.receipt)
