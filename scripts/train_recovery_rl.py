"""Bounded real-physics Double DQN training; checkpoints at episode boundaries."""

import argparse
import cProfile
import io
import json
import os
from pathlib import Path
import platform
import pstats
import time
import numpy as np
import torch
from failguard.recovery_mdp import RecoveryMDP,ACTIONS
from failguard.recovery_dqn import DQN
from failguard.demonstrations import file_hash
from failguard.simulation import json_value
from failguard.runtime import write_json


def provenance():
    paths=('configs/detector_v1.json','configs/recovery_v1.json','src/failguard/recovery.py',
           'src/failguard/recovery_mdp.py','src/failguard/recovery_dqn.py')
    return {'sha256':{p:file_hash(p) for p in paths},'torch':str(torch.__version__),'numpy':np.__version__}


def episode(env,seed,family,partition,choose,agent=None,transition_stream=None,update_stream=None):
    state,mask=env.reset(seed,family,partition)
    while not env.done:
        action=choose(state,mask)
        row=env.step(action)
        if transition_stream:
            transition_stream.write(json.dumps(json_value(row),allow_nan=False)+'\n')
        if agent is not None:
            agent.replay.add(row)
            if len(agent.replay.rows)>=agent.settings['warmup_transitions']:
                for _ in range(agent.settings['updates_per_transition']):
                    update=agent.update()
                    if update_stream: update_stream.write(json.dumps(update,allow_nan=False)+'\n')
        state,mask=row['next_state'],row['next_mask']
    return env.summary()


def evaluate(env,agent,settings):
    rows=[]
    for seed in settings['development_environment_seeds']:
        for family in settings['families']:
            rows.append(episode(env,seed,family,'development',lambda s,m:agent.act(s,m)))
    return {'episodes':rows,'successes':sum(r['success'] for r in rows),
            'mean_return':float(np.mean([r['return'] for r in rows])),
            'interventions':sum(r['interventions'] for r in rows)}


def train(settings_path,seed,episodes,output,resume=False):
    settings=json.loads(Path(settings_path).read_text())
    if seed not in settings['training_seeds'] or not 1<=episodes<=settings['maximum_episodes']:
        raise ValueError('Outside declared bounded training plan')
    output=Path(output); output.mkdir(parents=True,exist_ok=resume)
    identity={'settings':settings,'provenance':provenance()}
    agent=DQN(settings,seed); records=[]; first_episode=0; initial=None; accumulated_seconds=0.
    if resume:
        saved=torch.load(output/'last.pt',map_location='cpu',weights_only=False)
        if saved['identity']!=identity or saved['seed']!=seed: raise ValueError('Resume provenance/settings changed')
        first_episode=saved['episodes']; records=saved['records']; initial=saved['initial_development']
        if episodes<=first_episode: raise ValueError('Resume must extend the saved episode boundary')
        agent.load_state_dict(saved['agent']); accumulated_seconds=saved['training_seconds']
        if sum(1 for _ in (output/'learning.jsonl').open())!=agent.updates:
            raise ValueError('Learning log differs from saved checkpoint boundary')
    else:
        write_json(output/'config.json',{'seed':seed,**identity})
    startup=time.perf_counter(); env=RecoveryMDP(settings); startup_seconds=time.perf_counter()-startup
    initial_parameters=torch.cat([p.detach().flatten() for p in agent.online.parameters()]).clone() if not resume else saved['initial_parameters']
    try:
        if initial is None:
            initial=evaluate(env,agent,settings)
            torch.save({'agent':agent.state_dict(),'identity':identity,'seed':seed},output/'untrained.pt')
            write_json(output/'untrained-development.json',initial)
        mode='a' if resume else 'x'
        with (output/'transitions.jsonl').open(mode) as transitions,(output/'learning.jsonl').open(mode) as updates:
            for index in range(first_episode,episodes):
                scene=settings['train_environment_seeds'][(index//2)%len(settings['train_environment_seeds'])]
                family=settings['families'][index%len(settings['families'])]
                profiler=cProfile.Profile() if index==0 else None
                if profiler: profiler.enable()
                started=time.perf_counter()
                row=episode(env,scene,family,'train',lambda s,m:agent.act(s,m,True),agent,transitions,updates)
                wall=time.perf_counter()-started; accumulated_seconds+=wall
                if profiler:
                    profiler.disable(); stream=io.StringIO()
                    pstats.Stats(profiler,stream=stream).strip_dirs().sort_stats('cumulative').print_stats(20)
                    (output/'untimed-profile.txt').write_text(stream.getvalue())
                row.update(episode=index+1,training_seed=seed,wall_seconds=wall,profiled=profiler is not None,
                           updates=agent.updates,replay_transitions=len(agent.replay.rows),decisions_total=agent.decisions)
                records.append(row)
                write_json(output/f'episode-{index+1:03d}.json',{'summary':row,'controls':env.rows})
                transitions.flush(); updates.flush()
                checkpoint={'schema_version':1,'identity':identity,'seed':seed,'episodes':index+1,'agent':agent.state_dict(),
                    'records':records,'initial_development':initial,'initial_parameters':initial_parameters,
                    'training_seconds':accumulated_seconds,'boundary':'completed_episode'}
                temporary=output/'last.tmp'; torch.save(checkpoint,temporary); temporary.replace(output/'last.pt')
                print(json.dumps({k:row[k] for k in ('episode','success','return','controls','decisions','interventions','updates')}),flush=True)
        development=evaluate(env,agent,settings)
        stage={'episodes':episodes,'development':development}
        write_json(output/f'development-{episodes}.json',stage)
        candidate=(development['successes'],development['mean_return'],-development['interventions'])
        best_path=output/'best.json'
        previous=json.loads(best_path.read_text()) if best_path.exists() else None
        if previous is None or candidate>tuple(previous['criterion']):
            torch.save({'agent':agent.state_dict(),'identity':identity,'seed':seed,'episodes':episodes,'development':development},output/'best.pt')
            write_json(best_path,{'criterion':candidate,'episodes':episodes,'development':development})
        delta=float(torch.linalg.vector_norm(torch.cat([p.detach().flatten() for p in agent.online.parameters()])-initial_parameters))
        measured=[r for r in records if not r['profiled']]
        rates=[r['controls']/r['wall_seconds'] for r in measured]
        result={'status':'trained','seed':seed,'episodes':episodes,'updates':agent.updates,'transitions':agent.decisions,
            'environment_controls':sum(r['controls'] for r in records),'training_seconds':accumulated_seconds,
            'parameter_l2_change':delta,'records':records,'initial_development':initial,'development':development,
            'return_first_four':float(np.mean([r['return'] for r in records[:4]])),
            'return_last_four':float(np.mean([r['return'] for r in records[-4:]])),
            'throughput':{'machine':{'platform':platform.platform(),'cores':os.cpu_count(),'torch_threads':torch.get_num_threads(),
                          'load_average':os.getloadavg()},'startup_seconds':startup_seconds,'errors':0,
                          'measured_episodes':len(measured),'median_episode_controls_per_second':float(np.median(rates)) if rates else None,
                          'range_episode_controls_per_second':[min(rates),max(rates)] if rates else None,
                          'end_to_end_training_controls_per_second':sum(r['controls'] for r in measured)/sum(r['wall_seconds'] for r in measured) if measured else None,
                          'native_physics_controls_per_second':sum(r['controls'] for r in measured)/sum(r['physics_seconds'] for r in measured) if measured else None,
                          'scope':'Training reset, detector/policy/selector inference, physics, TD updates and streaming transition/update logs; excludes model startup, development evaluation, episode JSON/checkpoint writes; first profiled episode excluded'},
            'last_sha256':file_hash(output/'last.pt'),'best_sha256':file_hash(output/'best.pt')}
        write_json(output/'summary.json',result)
        return result
    finally: env.close()


if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--settings',default='configs/recovery_rl_v1.json')
    p.add_argument('--seed',type=int,required=True); p.add_argument('--episodes',type=int,required=True)
    p.add_argument('--output',required=True); p.add_argument('--resume',action='store_true')
    args=p.parse_args(); torch.set_num_threads(1)
    train(args.settings,args.seed,args.episodes,args.output,args.resume)
