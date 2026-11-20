"""Isolated V2-02 development pilot. Freeze before collecting any outcomes."""

import argparse
from copy import deepcopy
from datetime import datetime, timezone
import math
import os
from pathlib import Path
import time

import numpy as np
import torch

import pilot_v2_decisions as previous
from failguard import snapshot
from failguard.decision_pilot import geometry_selected
from failguard.disturbances import DisturbanceConfig, DisturbanceExperiment, apply_logged_force
from failguard.near_target_recovery import NearTargetExecutor, progress_eligible
from failguard.phases import geometry
from failguard.recovery import RecoverySession
from failguard.runtime import write_json
from failguard.simulation import json_value

read=previous.read
append=previous.append
digest=previous.digest
file_hash=previous.file_hash
save_episode=previous.save_episode


def validate(p):
    seeds=[s for c in p['categories'] for s in c['seeds']]
    g=p['geometry_selection']; candidates=list(range(g['candidate_start'],g['candidate_start']+g['candidate_count']))
    if (p['partition']!='v2-development' or p['budget']!=200 or p['max_interventions']!=2
            or len(seeds)+g['take']>20 or p['max_states']!=20 or p['max_continuations']!=64
            or len(set(seeds+candidates))!=len(seeds+candidates)
            or any(not 211000<=s<=211999 for s in seeds+candidates)):
        raise ValueError('V2-02 split or cap is invalid')
    old=read('configs/v2_decision_pilot.json')
    old_seeds={s for c in old['categories'] for s in c['seeds']}
    old_seeds.update(range(old['geometry_selection']['candidate_start'],
                          old['geometry_selection']['candidate_start']+old['geometry_selection']['candidate_count']))
    if old_seeds.intersection(seeds+candidates): raise ValueError('V2-01 seed overlap')


def freeze(config):
    p=read(config); validate(p); root=Path(p['output']); root.mkdir(parents=True,exist_ok=False)
    protected={}
    for base in ('configs','data','experiments','src','scripts','tests','docs','rescue-lab'):
        for directory,dirs,files in os.walk(base):
            dirs[:]=sorted(d for d in dirs if d not in ('node_modules','__pycache__','.pytest_cache')
                           and not (Path(directory)/d).is_relative_to(root))
            for name in sorted(files):
                path=Path(directory)/name; protected[path.as_posix()]=file_hash(path)
    for name in ('PROJECT_PLAN.md','README.md','.gitignore'):
        if Path(name).exists(): protected[name]=file_hash(name)
    sources=('configs/v2_near_target_pilot.json','src/failguard/near_target_recovery.py',
             'scripts/pilot_v2_near_target.py','scripts/check_v2_near_target.py','scripts/pilot_v2_decisions.py')
    inputs=previous.frozen_inputs() | {s:protected[s] for s in sources}
    manifest={'status':'predeclared_before_collection','utc':datetime.now(timezone.utc).isoformat(),
              'protocol':p,'protocol_sha256':digest(p),'protected_sha256':protected,'input_sha256':inputs}
    write_json(root/'manifest.json',manifest)
    for name in ('states','prefixes','episodes'): (root/name).mkdir()
    print(previous.json.dumps({'frozen':str(root/'manifest.json'),'protected_files':len(protected)}),flush=True)


class ProgressExperiment(DisturbanceExperiment):
    def __init__(self,case):
        self.case=case
        super().__init__(DisturbanceConfig(family=case['family'],severity=case['severity'],seed=case['seed']))

    def reset(self,observation):
        DisturbanceExperiment.__init__(self,self.config); self.phases.update(observation,0)

    def mark(self,observation,step):
        g=geometry(observation); self.onset=step; self.start_position=g['source'].copy()
        event={'type':'progress_marker' if self.config.family=='none' else self.config.family,
               'step_index':step,'phase':self.phases.phase,'schedule':self.case['trigger'],
               'source_position':g['source'].tolist(),'protocol':'v2-near-target-02',
               'severity':self.config.severity}
        self.events.append(event)
        return event

    def before_step(self,env,observation,action,step):
        emitted=[]; level=('low','medium','high').index(self.config.severity)
        if self.onset is None and progress_eligible(self.case,observation,self.phases,action):
            event=self.mark(observation,step)
            if self.config.family=='source_impulse':
                g=geometry(observation); radial=g['source'][:2]-np.array([-.615,0.])
                direction=np.array([-radial[1],radial[0]])/np.linalg.norm(radial)
                toward=np.dot(direction,(g['source']-g['target'])[:2])
                direction*=np.sign(toward) if abs(toward)>1e-8 else self.rng.choice([-1,1])
                mass=float(env.unwrapped.cubeA._bodies[0].mass); dt=1/env.unwrapped.sim_freq
                distance=self.config.slide_distances[level]
                force=np.r_[direction*mass*(math.sqrt(2*.5*9.81*distance)+.5*9.81*dt)/dt,0.]
                event.update(force_newtons=force.tolist(),nominal_slide_metres=distance,
                             force_physics_steps=1,physics_dt=dt,mass_kg=mass)
                apply_logged_force(env,event)
            elif self.config.family=='grasp_disruption':
                event.update(duration_steps=self.config.disruption_steps[level],override_action=[0.,0.,0.,1.])
            emitted.append(deepcopy(event))
        executed=np.asarray(action).copy()
        if (self.config.family=='grasp_disruption' and self.onset is not None
                and 0<=step-self.onset<self.config.disruption_steps[level]):
            executed[:]=[0.,0.,0.,1.]
            emitted.append({'type':'control_override','step_index':step,'executed_action':executed.tolist()})
        return executed,emitted


class Runner(previous.PilotRunner):
    def __init__(self,p):
        super().__init__(); self.protocol=p
        self.executor=NearTargetExecutor(read('configs/recovery_v1.json'),p['behavior'])
        self.session=RecoverySession(self.policy,self.executor)

    def reset(self,case):
        self.settings={'policy_seed':0,'selector_seed':731}
        previous.EvaluationRunner.reset(self,case)
        self.experiment=ProgressExperiment(case); self.experiment.reset(self.observation)
        self.new_decided=False

    def capture(self):
        state=super().capture(); state['new_decided']=self.new_decided
        return state

    def restore(self,state,case):
        self.experiment=ProgressExperiment(case)
        self.observation=snapshot.restore(self.env,self.contract,self.generator,state['snapshot'],
            self.session,experiment=self.experiment,monitor=self.detector)
        self.restore_observation_delta=0.
        if state['rows']:
            original=np.asarray(state['rows'][-1]['next_observation'],dtype=np.float32)
            self.restore_observation_delta=float(np.max(abs(self.observation.cpu().numpy()-original)))
            if self.restore_observation_delta>1e-6: raise ValueError('Restored observation drift')
            self.observation=torch.as_tensor(original).clone()
        self.step=state['step']; self.pending=deepcopy(state['pending']); self.rows=deepcopy(state['rows'])
        self.timing=deepcopy(state['timing']); self.done=state['done']; self.new_decided=state['new_decided']

    def tick(self,method):
        self.prepare(); base,scores=self.pending; decision=None
        if self.executor.active is None and method in ('fixed_retry','near_then_fixed'):
            choices=self.executor.eligibility(self.observation,self.step)
            if method=='near_then_fixed' and not self.new_decided and choices['lift_place']['eligible']:
                action='lift_place'
            else: action=self.session.choose('fixed_retry',choices)
            self.new_decided=True
            self.executor.start(action,self.observation,self.step,'v2_02_diagnostic')
            decision={'action':action,'eligibility':choices}
        selected=self.executor.command(self.observation,base,self.step)
        active=deepcopy(self.executor.active)
        if active and active['name']=='lift_place':
            g=geometry(self.observation)
            if np.linalg.norm(selected[:3])>.500001 or abs(selected[3])>1: raise ValueError('Command bound violation')
            if active['stage']!='align' and np.linalg.norm(selected[:2])>1e-8:
                raise ValueError('Forbidden lateral placement command')
            if (active['stage']=='align' and np.linalg.norm(selected[:2])>1e-8
                    and min(g['source'][2],g['tcp'][2])-g['target'][2]<.10):
                raise ValueError('Forbidden low transport command')
        executed,event=self.experiment.before_step(self.env,self.observation,selected,self.step)
        following,_,term,trunc,info=self.env.step(executed)
        failures=self.experiment.after_step(following,selected,info,self.step,bool(trunc))
        result=self.executor.after_step(following,self.step,bool(term or trunc))
        if result and result['return_to_policy']: self.policy.reset()
        self.done=bool(term or trunc or self.executor.aborted or self.step+1>=200)
        self.rows.append(json_value({'step':self.step,'observation':self.observation,'base_action':base,
            'selected_action':selected,'executed_action':executed,'next_observation':following,
            'success':bool(info['success']) and not self.executor.aborted,'native_info':info,
            'terminated':bool(term),'truncated':bool(trunc),'aborted':self.executor.aborted,
            'scores':scores,'decision':decision,'recovery':active,'primitive_result':result,
            'failure_event':failures,'disturbance_event':event,'interventions':self.executor.interventions}))
        self.step+=1; self.observation=following; self.pending=None


def hashes(state):
    return previous.component_hashes(state) | {'new_decided':digest(state['new_decided'])}


def collect_cases(runner,p,root):
    cases=[]; screening=[]
    for category in p['categories']:
        seeds=list(category['seeds'])
        if category['name']=='geometry_near_target':
            rule=p['geometry_selection']
            for seed in range(rule['candidate_start'],rule['candidate_start']+rule['candidate_count']):
                runner.reset({**category,'seed':seed})
                accepted=geometry_selected(runner.observation,rule)
                screening.append({'seed':seed,'accepted':accepted,'geometry':json_value(geometry(runner.observation))})
                if accepted: seeds.append(seed)
                if len(seeds)==rule['take']: break
        cases.extend({**category,'seed':seed,'id':f"{category['name']}-{seed}",
                      'category':category['name'],'partition':'v2-development'} for seed in seeds)
    write_json(root/'cases.json',cases); write_json(root/'geometry-screening.json',screening)
    return cases


def execute(root):
    root=Path(root); manifest=read(root/'manifest.json'); p=manifest['protocol']
    if (root/'attempts.jsonl').exists(): raise FileExistsError('One fixed batch; preserve all attempts')
    for path,expected in manifest['input_sha256'].items():
        if file_hash(path)!=expected: raise ValueError(f'Frozen input changed: {path}')
    started=time.perf_counter(); runner=Runner(p); states=[]; records=[]; attempts=0
    prefix_controls=0; continuation_controls=0; pairings={}; mid=None
    try:
        write_json(root/'environment.json',runner.contract)
        cases=collect_cases(runner,p,root)
        for case in cases:
            runner.reset(case); reached=False
            while not runner.done:
                runner.prepare()
                if (case['family']=='none' and runner.experiment.onset is None
                        and progress_eligible(case,runner.observation,runner.experiment.phases,runner.pending[0])):
                    runner.experiment.mark(runner.observation,runner.step)
                if runner.experiment.onset is not None and runner.step>=runner.experiment.onset+case['capture_delay']:
                    reached=True; break
                runner.tick('prefix')
            prefix_controls+=runner.step
            entry={**case,'reached':reached,'step':runner.step,'trigger_step':runner.experiment.onset,
                'prefix_success':bool(runner.rows and runner.rows[-1]['success']),
                'reason':'scheduled_boundary' if reached else 'unreached_trigger' if runner.experiment.onset is None else 'ended_before_boundary',
                'experiment':runner.experiment.summary()}
            if reached:
                entry.update(eligibility=runner.executor.eligibility(runner.observation,runner.step),
                    observation=json_value(runner.observation),state=f"states/{case['id']}.pt")
                snapshot.save(root/entry['state'],runner.capture())
            save_episode(root/'prefixes'/f"{case['id']}.json.gz",{'state':entry,'controls':runner.rows})
            append(root/'states.jsonl',entry); states.append(entry)
            print(previous.json.dumps({'collected':case['id'],'reached':reached,'step':runner.step,
                                      'new_eligible':entry.get('eligibility',{}).get('lift_place')}),flush=True)
        write_json(root/'collection-complete.json',{'states':len(states),'before_continuations':True,
                   'utc':datetime.now(timezone.utc).isoformat()})
        def branch(state_entry,method,repeat_of=None):
            nonlocal attempts,continuation_controls,mid
            if attempts>=p['max_continuations']: raise ValueError('Continuation cap exhausted')
            attempts+=1; job=f"{state_entry['id']}--{method}"+('--repeat' if repeat_of else '')
            append(root/'attempts.jsonl',{'attempt':attempts,'job':job,'status':'started'})
            state=snapshot.load(root/state_entry['state']); runner.restore(state,state_entry)
            actual=runner.capture(); components=hashes(actual)
            drift=previous.max_difference(actual['snapshot']['physical_state'],state['snapshot']['physical_state'])
            if drift>1e-6: raise ValueError('Physical restore drift')
            key=state_entry['id']
            if key in pairings and pairings[key]!=components: raise ValueError('Restored components differ')
            pairings[key]=components
            while not runner.done:
                runner.tick(method)
                if (mid is None and not repeat_of and method=='near_then_fixed' and runner.executor.active
                        and runner.executor.active['name']=='lift_place' and runner.executor.active['duration']==6):
                    mid=(state_entry,runner.capture()); snapshot.save(root/'mid-option.pt',mid[1])
            primitives=runner.executor.completed
            result={'job':job,'attempt':attempts,'state_id':key,'category':state_entry['category'],
                'seed':state_entry['seed'],'method':method,'repeat_of':repeat_of,'branch_step':state['step'],
                'success':runner.rows[-1]['success'],'controls':runner.step,
                'continuation_controls':runner.step-state['step'],'interventions':runner.executor.interventions,
                'cost':.001*(runner.step-state['step'])+.05*runner.executor.interventions,
                'primitive_outcomes':json_value(primitives),'pairing':components,
                'physical_restore_max_difference':drift,'observation_restore_max_difference':runner.restore_observation_delta,
                'trace_sha256':digest(runner.rows),'experiment':runner.experiment.summary(),
                'episode':f'episodes/{job}.json.gz'}
            assert runner.step<=200 and runner.executor.interventions<=2
            save_episode(root/result['episode'],{'summary':result,'controls':runner.rows})
            append(root/'records.jsonl',result); records.append(result)
            continuation_controls+=result['continuation_controls']
            if repeat_of:
                original=next(r for r in records if r['job']==repeat_of)
                if original['trace_sha256']!=result['trace_sha256']: raise ValueError('Reproduction drift')
            print(previous.json.dumps({'attempt':attempts,'state':key,'method':method,'success':result['success'],
                'options':[(o['name'],o['primitive_completed'],o['reason']) for o in primitives if o['name']!='continue']}),flush=True)
        for state in states:
            if state['reached']:
                for method in p['methods']: branch(state,method)
        for category in p['categories'][:2]:
            state=next(s for s in states if s['seed']==category['seeds'][0])
            if state['reached']:
                for method in ('no_recovery','near_then_fixed'):
                    branch(state,method,f"{state['id']}--{method}")
        audit={'passed':False,'reason':'no_new_option_reached_six_controls'}
        if mid:
            state_entry,state=mid; actuals=[]; drifts=[]
            for _ in range(2):
                runner.restore(state,state_entry); restored=runner.capture(); actuals.append(hashes(restored))
                assert runner.executor.active==state['snapshot']['policy_state']['executor']['active']
                assert runner.executor.interventions==state['snapshot']['policy_state']['executor']['interventions']
                assert runner.executor.next_step==state['step']
                drifts.append(previous.max_difference(restored['snapshot']['physical_state'],state['snapshot']['physical_state']))
            assert actuals[0]==actuals[1] and max(drifts)<=1e-6
            audit={'passed':True,'cold_restores':2,'advanced_controls':0,'state_id':state_entry['id'],
                   'components':actuals[0],'maximum_physical_difference':max(drifts)}
        write_json(root/'mid-option-audit.json',audit)
        write_json(root/'run.json',{'status':'complete','attempts':attempts,'states':len(states),
            'prefix_controls':prefix_controls,'continuation_controls':continuation_controls,
            'total_controls':prefix_controls+continuation_controls,'runner_seconds':time.perf_counter()-started})
    except Exception as error:
        append(root/'errors.jsonl',{'attempt':attempts,'type':type(error).__name__,'message':str(error)})
        write_json(root/'run.json',{'status':'failed','attempts':attempts,'error':str(error),
                                  'runner_seconds':time.perf_counter()-started})
        raise
    finally: runner.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('command',choices=('freeze','run'))
    parser.add_argument('--config',default='configs/v2_near_target_pilot.json')
    parser.add_argument('--root',default='experiments/v2/near-target-02')
    args=parser.parse_args(); torch.set_num_threads(1)
    if args.command=='freeze': freeze(args.config)
    else: execute(args.root)
