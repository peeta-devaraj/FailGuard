"""Matched M8 development comparison and development-only policy freeze."""

import argparse
import json
from pathlib import Path
import numpy as np
import torch
from failguard.recovery_dqn import DQN
from failguard.recovery_mdp import RecoveryMDP,ACTIONS
from failguard.runtime import write_json
from failguard.simulation import json_value
from failguard.demonstrations import file_hash
from train_recovery_rl import episode


def summarize(rows):
    def values(sample):
        success=[r for r in sample if r['success']]
        return {'success_rate':float(np.mean([r['success'] for r in sample])),
                'mean_return':float(np.mean([r['return'] for r in sample])),
                'mean_controls':float(np.mean([r['controls'] for r in sample])),
                'mean_interventions':float(np.mean([r['interventions'] for r in sample])),
                'mean_success_completion_controls':float(np.mean([r['controls'] for r in success])) if success else None}
    result=values(rows); seeds=sorted(set(r['seed'] for r in rows)); rng=np.random.default_rng(20261119)
    draws={k:[] for k in result}
    for _ in range(1000):
        sample=[r for seed in rng.choice(seeds,size=len(seeds)) for r in rows if r['seed']==seed]
        for k,v in values(sample).items():
            if v is not None: draws[k].append(v)
    result.update(episodes=len(rows),successes=sum(r['success'] for r in rows),aborts=sum(r['aborted'] for r in rows),
        seed_cluster_bootstrap={'groups':len(seeds),'requested':1000,'defined':{k:len(v) for k,v in draws.items()},
                               'percentile_95':{k:np.percentile(v,[2.5,97.5]).tolist() if v else None for k,v in draws.items()}})
    return result


def run(settings_path,root,output):
    settings=json.loads(Path(settings_path).read_text()); output=Path(output); output.mkdir(parents=True,exist_ok=False)
    summaries=[json.loads((Path(root)/f'm8-v1-seed-{s}'/'summary.json').read_text()) for s in settings['training_seeds']]
    extension=(any(r['return_last_four']-r['return_first_four']>.1 for r in summaries)
        and all(r['updates']>=20 for r in summaries)
        and all(r['throughput']['end_to_end_training_controls_per_second']>=20 for r in summaries))
    fallback=not any(r['development']['mean_return']>r['initial_development']['mean_return'] for r in summaries) and not any(r['return_last_four']>r['return_first_four'] for r in summaries)
    write_json(output/'budget-decision.json',{'extension_justified':extension,'fallback_needed':fallback,'training_summaries':summaries,
        'decision':'Stop at 12 episodes per seed; training-return extension criterion not met' if not extension else 'Extension permitted by predeclared rule'})
    if extension or fallback: raise ValueError('Pilot requires the declared extension/fallback before final freeze')
    env=RecoveryMDP(settings); methods={}; all_rows={}
    try:
        for method in ('no_recovery','fixed_retry','random_valid',*[f'dqn_seed_{s}' for s in settings['training_seeds']]):
            agent=None
            if method.startswith('dqn'):
                seed=int(method.rsplit('_',1)[-1]); agent=DQN(settings,seed)
                saved=torch.load(Path(root)/f'm8-v1-seed-{seed}'/'best.pt',map_location='cpu',weights_only=False)
                agent.load_state_dict(saved['agent'])
            rows=[]
            for scene in settings['development_environment_seeds']:
                for family in settings['families']:
                    env.session.rng=np.random.default_rng(731)
                    def choose(state,mask):
                        if agent is not None: return agent.act(state,mask)
                        if method=='no_recovery': return 0
                        choice=env.session.choose(method,env.executor.eligibility(env.observation,env.step_index))
                        return ACTIONS.index(choice)
                    with (output/f'{method}-{scene}-{family}-transitions.jsonl').open('x') as trace:
                        r=episode(env,scene,family,'development',choose,transition_stream=trace)
                    write_json(output/f'{method}-{scene}-{family}.json',{'summary':r,'controls':env.rows})
                    rows.append(r)
            methods[method]=summarize(rows); all_rows[method]=rows
            print(method,json.dumps(methods[method]),flush=True)
        for i in range(len(all_rows['no_recovery'])):
            assert len({rows[i]['initial_physical_sha256'] for rows in all_rows.values()})==1
        criterion=lambda s:(methods[f'dqn_seed_{s}']['successes'],methods[f'dqn_seed_{s}']['mean_return'],
                            -methods[f'dqn_seed_{s}']['mean_interventions'],-s)
        selected=max(settings['training_seeds'],key=criterion)
        path=Path(root)/f'm8-v1-seed-{selected}'/'best.pt'
        paired={}
        for baseline in ('no_recovery','fixed_retry','random_valid'):
            a=all_rows[f'dqn_seed_{selected}']; b=all_rows[baseline]; rng=np.random.default_rng(20261119); seeds=settings['development_environment_seeds']
            draws=[]
            for _ in range(1000):
                sampled=rng.choice(seeds,size=len(seeds)); indices=[i for seed in sampled for i,r in enumerate(a) if r['seed']==seed]
                draws.append(np.mean([int(a[i]['success'])-int(b[i]['success']) for i in indices]))
            paired[baseline]={'success_rate_difference':methods[f'dqn_seed_{selected}']['success_rate']-methods[baseline]['success_rate'],
                              'seed_cluster_percentile_95':np.percentile(draws,[2.5,97.5]).tolist()}
        report={'status':'passed','partition':'development','settings_sha256':file_hash(settings_path),'methods':methods,
                'episodes':all_rows,'selected_seed':selected,'paired_comparisons':paired,
                'limits':['Three environment-seed groups and six matched scenarios; bootstrap intervals are coarse and can degenerate',
                          'Development selection makes these optimistic for final generalization; no held-out efficacy claim',
                          'M8 baselines use SMDP completion boundaries; M7 alert-only schedule results remain separate',
                          'One random-baseline seed; unsuccessful exploratory returns and seed variability retained']}
        write_json(output/'metrics.json',report)
        pointer={'algorithm':'double_dqn','checkpoint':str(path).replace('\\','/'),'sha256':file_hash(path),
                 'settings':settings_path,'settings_sha256':file_hash(settings_path),'selected_seed':selected,
                 'development_report':str(output/'metrics.json').replace('\\','/'),'development_sha256':file_hash(output/'metrics.json'),
                 'smdp_identity':env.identity,'selection_partition':'development','frozen':True}
        if Path('configs/recovery_selector_v1.json').exists(): raise FileExistsError('Frozen RL selector already exists')
        write_json(Path('configs/recovery_selector_v1.json'),pointer)
        return report
    finally: env.close()


if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--settings',default='configs/recovery_rl_v1.json')
    p.add_argument('--root',default='experiments/recovery-rl'); p.add_argument('--output',required=True)
    a=p.parse_args(); torch.set_num_threads(1); run(a.settings,a.root,a.output)
