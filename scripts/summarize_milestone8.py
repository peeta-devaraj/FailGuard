"""Assemble actual M8 training, selection, uncertainty and verification evidence."""

import argparse
import json
from pathlib import Path
from failguard.demonstrations import file_hash
from failguard.runtime import write_json


def run(verification):
    read=lambda p:json.loads(Path(p).read_text())
    pointer=read('configs/recovery_selector_v1.json'); development=read(pointer['development_report'])
    training=[read(f'experiments/recovery-rl/m8-v1-seed-{s}/summary.json') for s in (0,1,2)]
    receipt=read(verification)
    assert receipt['status']=='passed' and receipt['selector_artifacts']==receipt['selector_physics']=='passed'
    m7=read('experiments/results/milestone7.json')
    preserved={p:file_hash(p)==h for p,h in m7['source_sha256'].items() if p!='scripts/verify.ps1'}
    assert all(preserved.values())
    result={'status':'implemented_and_verified','scope':'M8 FG-041 through FG-045; no M9 evaluation',
        'frozen_selector':pointer,'training':training,'budget_decision':read('experiments/recovery-rl/m8-development-v1/budget-decision.json'),
        'total_training':{'episodes':sum(t['episodes'] for t in training),'transitions':sum(t['transitions'] for t in training),
            'updates':sum(t['updates'] for t in training),'controls':sum(t['environment_controls'] for t in training),
            'training_loop_seconds':sum(t['training_seconds'] for t in training),
            'warning':'Recorded loop time excludes model startup, evaluation, episode JSON and checkpoint writes; profiled first episodes are included in cost but excluded from reported throughput'},
        'development':development,'time_seconds':{m:{'mean_episode':v['mean_controls']*.05,
            'mean_success_completion':v['mean_success_completion_controls']*.05 if v['mean_success_completion_controls'] is not None else None}
                for m,v in development['methods'].items()},
        'verification':receipt,'recomputed':read('experiments/results/milestone8-recomputed.json'),
        'physics':read('experiments/results/milestone8-physics.json'),
        'preserved_m7_sources_and_settings':preserved,'preservation':read('experiments/results/milestone8-preservation.json'),
        'source_sha256':{str(p).replace('\\','/'):file_hash(p) for pattern in ('src/failguard/recovery_mdp.py',
            'src/failguard/recovery_dqn.py','src/failguard/recovery_selector.py','scripts/*recovery_rl.py',
            'scripts/summarize_milestone8.py','tests/test_recovery_rl.py','configs/recovery_rl_v1.json',
            'configs/recovery_selector_v1.json','scripts/verify.ps1') for p in Path('.').glob(pattern)},
        'limitations':['Only 12 training episodes per seed, 84 transitions and three development environment-seed groups',
            'Exploratory returns did not improve; all six exploratory successes had no selector decisions; no successful triggered exploratory trajectory',
            'Greedy development improves for seeds 0/1, but seed 2 remains unsuccessful on five of six scenarios',
            'Selected policy is worse and more costly than fixed retry; no superiority or held-out generalization claim',
            'Development selection is optimistic; seed-bootstrap intervals with three groups are coarse and can degenerate',
            'No oracle trigger in RL; reward/termination use evaluator outcomes but selector features do not',
            'Feature state approximates a partially observed physical SMDP; hidden contacts and queued future commands are not fully observed',
            'M6 false-alarm and M7 geometry/collision limitations remain unchanged; two physical attempts and 200 controls remain enforced',
            'No extension because the predeclared training-return criterion failed; no fallback because two seeds improved greedy development return and success']}
    write_json(Path('experiments/results/milestone8.json'),result)
    print(json.dumps({'status':result['status'],'training':result['total_training'],'selected_seed':pointer['selected_seed'],'tests':receipt['tests']}))


if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--verification',required=True); run(p.parse_args().verification)
