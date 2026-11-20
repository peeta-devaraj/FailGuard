"""Reconstruct M8 transitions/rewards and verify actual saved TD/resume evidence."""

import argparse
import json
from pathlib import Path
import numpy as np
import torch
from failguard.demonstrations import file_hash
from failguard.recovery_dqn import DQN
from failguard.recovery_mdp import ACTIONS,RecoveryMDP,selector_features
from failguard.recovery import RecoveryExecutor
from failguard.recovery_selector import load_selector
from failguard.runtime import write_json


def check():
    settings=json.loads(Path('configs/recovery_rl_v1.json').read_text())
    pointer=json.loads(Path('configs/recovery_selector_v1.json').read_text())
    report=json.loads(Path(pointer['development_report']).read_text())
    assert file_hash(pointer['development_report'])==pointer['development_sha256']
    assert not set(settings['train_environment_seeds']) & set(settings['development_environment_seeds'])
    results=[]
    for seed in settings['training_seeds']:
        root=Path(f'experiments/recovery-rl/m8-v1-seed-{seed}')
        summary=json.loads((root/'summary.json').read_text())
        saved=torch.load(root/'last.pt',map_location='cpu',weights_only=False)
        assert saved['boundary']=='completed_episode' and saved['episodes']==summary['episodes']==12
        agent=DQN(settings,seed); agent.load_state_dict(saved['agent'])
        assert agent.updates==summary['updates']>0 and agent.decisions==summary['transitions']
        delta=float(torch.linalg.vector_norm(torch.cat([p.detach().flatten() for p in agent.online.parameters()])-saved['initial_parameters']))
        assert abs(delta-summary['parameter_l2_change'])<1e-5 and delta>0
        transitions=[json.loads(s) for s in (root/'transitions.jsonl').read_text().splitlines()]
        updates=[json.loads(s) for s in (root/'learning.jsonl').read_text().splitlines()]
        assert len(transitions)==summary['transitions']==len(agent.replay.rows)
        assert len(updates)==summary['updates'] and [u['update'] for u in updates]==list(range(1,len(updates)+1))
        assert all(all(np.isfinite(v) for v in u.values()) and u['gradient_norm']>0 for u in updates)
        offset=0; controls=0; nonterminal=0; action_counts={a:0 for a in ACTIONS}
        for episode in summary['records']:
            evidence=json.loads((root/f"episode-{episode['episode']:03d}.json").read_text())
            rows=evidence['controls']; selected=transitions[offset:offset+episode['decisions']]; offset+=len(selected)
            assert len(rows)==episode['controls']<=200 and episode['interventions']<=2
            assert episode['seed'] in settings['train_environment_seeds'] and episode['partition']=='train'
            assert episode['prefix_controls']+sum(t['duration'] for t in selected)==len(rows)
            physical_starts={tr['start_step'] for tr in selected if tr['action'] in (2,3)}
            assert len(physical_starts)==episode['interventions']
            controls+=len(rows)
            total=0.
            for t,c in enumerate(rows):
                components=c['reward_components']
                physical=(components['intervention']<0)
                assert physical==(t in physical_starts)
                ended=t==len(rows)-1
                expected={'time':-.001,'intervention':-.05 if physical else 0.,
                    'terminal':(1. if c['success'] else -1.) if ended else 0.,'abort':-.5 if c['aborted'] else 0.}
                assert components==expected and abs(c['reward']-sum(expected.values()))<1e-12
                total+=c['reward']
            assert abs(total-episode['return'])<1e-10
            for i,tr in enumerate(selected):
                assert tr['mask'][tr['action']] and tr['end_step']-tr['start_step']==tr['duration']>0
                action_counts[ACTIONS[tr['action']]]+=1
                rewards=[r['reward'] for r in rows[tr['start_step']:tr['end_step']]]
                expected=sum(.98**(j/10)*v for j,v in enumerate(rewards))
                assert abs(expected-tr['reward'])<1e-10
                if not tr['done']:
                    nonterminal+=1
                    assert any(tr['next_mask']) and np.array_equal(tr['next_state'],selected[i+1]['state'])
                    assert tr['end_step']==selected[i+1]['start_step']
                else: assert i==len(selected)-1 and not any(tr['next_mask'])
                first=rows[tr['start_step']]
                executor=RecoveryExecutor(json.loads(Path('configs/recovery_v1.json').read_text()))
                executor.interventions=first['interventions']-int(tr['action'] in (2,3))
                expected_mask=[executor.eligibility(np.asarray(first['observation'],dtype=np.float32),tr['start_step'])[a]['eligible'] for a in ACTIONS]
                assert expected_mask==tr['mask']
        assert controls==summary['environment_controls'] and offset==len(transitions)
        state=agent.state_dict(); update=agent.update(); parameters={k:v.clone() for k,v in agent.online.state_dict().items()}
        agent.load_state_dict(state); assert agent.update()==update
        assert all(torch.equal(v,agent.online.state_dict()[k]) for k,v in parameters.items())
        results.append({'seed':seed,'transitions':len(transitions),'nonterminal_transitions':nonterminal,
            'td_updates':len(updates),'controls':controls,'parameter_l2_change':delta,'action_counts':action_counts,'resume_next_update_exact':True})
    for method,rows in report['episodes'].items():
        metrics=report['methods'][method]
        assert len(rows)==metrics['episodes']==6
        assert sum(r['success'] for r in rows)==metrics['successes']
        assert np.mean([r['controls'] for r in rows])==metrics['mean_controls']
        assert np.mean([r['interventions'] for r in rows])==metrics['mean_interventions']
        for r,baseline in zip(rows,report['episodes']['no_recovery']):
            assert r['initial_physical_sha256']==baseline['initial_physical_sha256']
            assert r['trigger_step']==baseline['trigger_step'] and r['prefix_controls']==baseline['prefix_controls']
            directory=Path(pointer['development_report']).parent
            current=json.loads((directory/f"{method}-{r['seed']}-{r['family']}.json").read_text())['controls']
            unprotected=json.loads((directory/f"no_recovery-{r['seed']}-{r['family']}.json").read_text())['controls']
            assert all(a['executed_action']==b['executed_action'] and a['next_observation']==b['next_observation']
                       for a,b in zip(current[:r['prefix_controls']],unprotected[:r['prefix_controls']]))
    model=load_selector(); assert not any(p.requires_grad for p in model.network.parameters())
    result={'status':'passed','seeds':results,'model_sha256':pointer['sha256'],'development_metrics_recomputed':True}
    write_json(Path('experiments/results/milestone8-recomputed.json'),result)
    print(json.dumps(result))


def physics():
    settings=json.loads(Path('configs/recovery_rl_v1.json').read_text()); pointer=json.loads(Path('configs/recovery_selector_v1.json').read_text())
    selector=load_selector(); env=RecoveryMDP(settings); state,mask=env.reset(50000,'grasp_disruption','development')
    try:
        while not env.done:
            row=env.step(selector.act(state,mask)); state,mask=row['next_state'],row['next_mask']
        path=Path(pointer['development_report']).parent/f"dqn_seed_{pointer['selected_seed']}-50000-grasp_disruption.json"
        expected=json.loads(path.read_text())
        assert len(env.rows)==len(expected['controls'])
        assert all(a['executed_action']==b['executed_action'] and a['next_observation']==b['next_observation'] for a,b in zip(env.rows,expected['controls']))
        assert env.summary()['success']==expected['summary']['success']
        write_json(Path('experiments/results/milestone8-physics.json'),{'status':'passed','trace_exact':True,'episode':env.summary()})
        print(json.dumps({'status':'passed','trace_exact':True,'controls':env.step_index}))
    finally: env.close()


if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--physics',action='store_true'); a=p.parse_args()
    torch.set_num_threads(1); physics() if a.physics else check()
