"""Freeze, run, and independently recompute the bounded V2 decision pilot."""

import argparse
from copy import deepcopy
from datetime import datetime, timezone
import gzip
import hashlib
import json
import math
import os
from pathlib import Path
import time

import numpy as np
import torch

from failguard import snapshot
from failguard.bc import policy_from_checkpoint
from failguard.config import EpisodeConfig
from failguard.decision_pilot import (ACTIONS, analyze, causal_summary, geometry_selected,
                                      outcome, rule_action, trigger_eligible, validate_protocol, verify_pairing)
from failguard.demonstrations import file_hash
from failguard.detector_runtime import load_detector
from failguard.disturbances import DisturbanceConfig, DisturbanceExperiment, apply_logged_force
from failguard.evaluation_runtime import EvaluationRunner, frozen_inputs
from failguard.phases import geometry
from failguard.recovery import RecoveryExecutor, RecoverySession
from failguard.runtime import write_json
from failguard.simulation import environment_contract, json_value, make_env, seed_everything


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def append(path, value):
    with Path(path).open('a', encoding='utf-8') as f:
        f.write(json.dumps(json_value(value), allow_nan=False) + '\n')


def canonical(value):
    if hasattr(value, 'raw_pose'):
        return canonical(value.raw_pose)
    if isinstance(value, torch.Tensor):
        return canonical(value.detach().cpu().numpy())
    if isinstance(value, np.ndarray):
        return {'dtype':str(value.dtype),'shape':list(value.shape),'values':value.tolist()}
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, dict):
        return {k:canonical(v) for k,v in value.items()}
    if isinstance(value, (tuple,list)):
        return [canonical(v) for v in value]
    if isinstance(value, (set,frozenset)):
        return {'set':sorted((canonical(v) for v in value),key=lambda x:json.dumps(x,sort_keys=True))}
    if value is None or isinstance(value, (str,int,float,bool)):
        return value
    raise TypeError(f'Unsupported state field: {type(value)}')


def digest(value):
    return hashlib.sha256(json.dumps(canonical(value),sort_keys=True,allow_nan=False).encode()).hexdigest()


def component_hashes(state):
    return {k:digest(v) for k,v in state['snapshot'].items()} | {
        'cached_prediction':digest(state['pending']), 'step':digest(state['step'])}


def max_difference(a,b):
    if isinstance(a,dict):
        return max((max_difference(a[k],b[k]) for k in a),default=0.)
    return float(np.max(abs(np.asarray(a)-np.asarray(b))))


def freeze(config):
    p=read(config); forbidden=set(range(1000))
    for filename in ('rollouts_v1.json','rollouts_nominal_supplement_v1.json','rollouts_geometry_stress_v1.json'):
        for partition in read(Path('configs')/filename)['partitions'].values():
            forbidden.update(partition.get('explicit_environment_seeds',
                range(partition['start_seed'],partition['start_seed']+partition['seed_count'])))
    for partition in read('configs/placement_geometry_rule_v1.json')['partitions'].values():
        forbidden.update(range(partition['candidate_start_seed'],partition['candidate_start_seed']+partition['candidate_budget']))
    validate_protocol(p,forbidden)
    root=Path(p['output']); root.mkdir(parents=True,exist_ok=False)
    protected={}
    for base in ('configs','data','experiments','src','scripts','tests','docs','rescue-lab'):
        for directory,dirs,files in os.walk(base):
            dirs[:]=sorted(d for d in dirs if d not in ('node_modules','__pycache__','.pytest_cache')
                           and not (Path(directory)/d).is_relative_to(root))
            for name in sorted(files):
                path=Path(directory)/name
                protected[path.as_posix()]=file_hash(path)
    for name in ('PROJECT_PLAN.md','README.md','.gitignore'):
        if Path(name).exists(): protected[name]=file_hash(name)
    manifest={'status':'predeclared_before_collection','utc':datetime.now(timezone.utc).isoformat(),
              'protocol':p,'protocol_sha256':digest(p),'protected_sha256':protected,
              'runtime_input_sha256':frozen_inputs(),
              'v1_forbidden_seed_count':len(forbidden),'v1_forbidden_seeds_sha256':digest(sorted(forbidden)),
              'source_sha256':{x:protected[x] for x in ('scripts/pilot_v2_decisions.py',
                                                       'src/failguard/decision_pilot.py')}}
    write_json(root/'manifest.json',manifest)
    for name in ('states','episodes','prefixes'): (root/name).mkdir()
    print(json.dumps({'frozen':str(root/'manifest.json'),'protected_files':len(protected)}),flush=True)


def correction_hashes(manifest):
    path=Path(manifest['protocol']['output'])/'runtime-correction.json'
    if not path.exists(): return {}
    correction=read(path)
    if (correction['path']!='scripts/pilot_v2_decisions.py'
            or correction['before']!=manifest['protected_sha256'][correction['path']]):
        raise ValueError('Correction may only change the isolated V2 runner')
    for name,expected in correction.get('collection_sha256',{}).items():
        if file_hash(Path(manifest['protocol']['output'])/name)!=expected:
            raise ValueError('Collected states changed during technical correction')
    return {correction['path']:correction['after']}


def preservation(manifest):
    corrections=correction_hashes(manifest)
    changed=[p for p,h in manifest['protected_sha256'].items()
             if not Path(p).is_file() or file_hash(p)!=corrections.get(p,h)]
    return {'passed':not changed,'files':len(manifest['protected_sha256']),'changed':changed,
            'isolated_v2_runtime_corrections':list(corrections),'v1_exceptions':[]}


class ScheduledDisturbance(DisturbanceExperiment):
    """V2 trigger scheduling; frozen V1 force magnitude and override mechanics."""
    def __init__(self,case):
        self.case=case
        super().__init__(DisturbanceConfig(family=case['family'],severity=case['severity'],seed=case['seed']))

    def reset(self,observation):
        DisturbanceExperiment.__init__(self,self.config)
        self.phases.update(observation,0)

    def before_step(self,env,observation,action,step):
        g=geometry(observation); emitted=[]
        level=('low','medium','high').index(self.config.severity)
        if self.onset is None and trigger_eligible(self.case,observation,self.phases,step):
            self.onset=step; self.start_position=g['source'].copy()
            event={'type':self.config.family,'step_index':step,'phase':self.phases.phase,
                   'severity':self.config.severity,'source_position':g['source'].tolist(),
                   'schedule':self.case['trigger'],'protocol':'v2-decision-pilot-01'}
            if self.config.family=='source_impulse':
                radial=g['source'][:2]-np.array([-.615,0.])
                direction=np.array([-radial[1],radial[0]])/np.linalg.norm(radial)
                toward=np.dot(direction,(g['source']-g['target'])[:2])
                direction*=np.sign(toward) if abs(toward)>1e-8 else self.rng.choice([-1,1])
                mass=float(env.unwrapped.cubeA._bodies[0].mass); dt=1/env.unwrapped.sim_freq
                distance=self.config.slide_distances[level]
                delta_v=math.sqrt(2*.5*9.81*distance)+.5*9.81*dt
                force=np.r_[direction*mass*delta_v/dt,0.]
                event.update(force_newtons=force.tolist(),nominal_slide_metres=distance,
                             mass_kg=mass,force_physics_steps=1,physics_dt=dt)
                apply_logged_force(env,event)
            else:
                event.update(duration_steps=self.config.disruption_steps[level],override_action=[0.,0.,0.,1.])
            self.events.append(event); emitted.append(event)
        executed=np.asarray(action).copy()
        if (self.config.family=='grasp_disruption' and self.onset is not None
                and 0<=step-self.onset<self.config.disruption_steps[level]):
            executed[:]=[0.,0.,0.,1.]
            emitted.append({'type':'control_override','step_index':step,'executed_action':executed.tolist()})
        return executed,emitted


class PilotRunner(EvaluationRunner):
    # Reuse frozen caching/capture primitives without changing or loading a selector.
    def __init__(self):
        saved=torch.load('data/checkpoints/stackcube-bc-v1/policy.pt',map_location='cpu',weights_only=False)
        self.policy=policy_from_checkpoint(saved); self.detector=load_detector('configs/detector_v1.json')
        self.executor=RecoveryExecutor(read('configs/recovery_v1.json'))
        self.session=RecoverySession(self.policy,self.executor)
        self.generator=np.random.default_rng(0)
        self.config=EpisodeConfig(task='StackCube-v1',controller='pd_ee_delta_pos')
        self.env=make_env(self.config); self.env.reset(seed=0,options={'reconfigure':True})
        self.contract=environment_contract(self.env,self.config)
        if self.contract['id']!=saved['settings']['contract']['id']:
            raise ValueError('Frozen environment/controller contract differs')

    def reset(self,case):
        self.settings={'policy_seed':0,'selector_seed':731}
        super().reset(case)
        self.experiment=ScheduledDisturbance(case); self.experiment.reset(self.observation)

    def restore(self,state,case):
        self.experiment=ScheduledDisturbance(case)
        self.observation=snapshot.restore(self.env,self.contract,self.generator,state['snapshot'],
            self.session,experiment=self.experiment,monitor=self.detector)
        self.restore_observation_delta=0.
        if state['rows']:
            original=np.asarray(state['rows'][-1]['next_observation'],dtype=np.float32)
            self.restore_observation_delta=float(np.max(abs(self.observation.cpu().numpy()-original)))
            if self.restore_observation_delta>1e-6: raise ValueError('Restored observation drift')
            self.observation=torch.as_tensor(original).clone()
        self.step=state['step']; self.pending=deepcopy(state['pending']); self.rows=deepcopy(state['rows'])
        self.timing=deepcopy(state['timing']); self.done=state['done']
        self.first_action_started=False

    def tick(self,method,reserve=90):
        self.prepare(); base,scores=self.pending; decision=None
        if self.executor.active is None:
            choices=self.executor.eligibility(self.observation,self.step)
            action=None
            if method in ('fixed_retry','budget_aware'):
                action=rule_action(method,choices,self.step,reserve)
            elif method in ACTIONS and not self.first_action_started:
                action=method; self.first_action_started=True
            if action:
                if not choices[action]['eligible']: raise ValueError('Ineligible action')
                decision={'action':action,'eligibility':choices}
                self.executor.start(action,self.observation,self.step,'v2_diagnostic_state')
        active=deepcopy(self.executor.active)
        selected=self.executor.command(self.observation,base,self.step)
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


def save_episode(path,data):
    with gzip.open(path,'wt',encoding='utf-8') as f:
        json.dump(data,f,allow_nan=False)


def cases_and_geometry(runner,protocol,root):
    cases=[]; screening=[]
    for category in protocol['categories']:
        seeds=category['seeds']
        if category['name']=='geometry_variation':
            seeds=[]; rule=protocol['geometry_selection']
            for seed in range(rule['candidate_start'],rule['candidate_start']+rule['candidate_count']):
                case={**category,'seed':seed}; runner.reset(case)
                accepted=geometry_selected(runner.observation,rule)
                screening.append({'seed':seed,'accepted':accepted,
                                  'geometry':json_value(geometry(runner.observation))})
                if accepted: seeds.append(seed)
                if len(seeds)==rule['take']: break
        for seed in seeds:
            cases.append({**category,'seed':seed,'id':f"{category['name']}-{seed}",
                          'category':category['name'],'partition':'v2-development'})
    write_json(root/'geometry-screening.json',screening)
    write_json(root/'cases.json',cases)
    return cases


def execute(root,resume=False):
    root=Path(root); manifest=read(root/'manifest.json'); p=manifest['protocol']
    if (root/'attempts.jsonl').exists() and not resume:
        raise FileExistsError('Use explicit resume for an interrupted pilot; never overwrite or extend it')
    if resume and (not (root/'collection-complete.json').exists() or read(root/'run.json')['status']!='failed'):
        raise ValueError('Resume requires a failed run with completed immutable state collection')
    corrections=correction_hashes(manifest)
    for path,expected in (manifest['runtime_input_sha256'] | manifest['source_sha256']).items():
        if file_hash(path)!=corrections.get(path,expected): raise ValueError(f'Input changed after predeclaration: {path}')
    started=time.perf_counter(); runner=PilotRunner(); states=[]; records=[]; attempts=0; pairings={}
    prefix_controls=0; continuation_controls=0
    previous_seconds=0.
    if resume:
        states=[json.loads(x) for x in (root/'states.jsonl').read_text().splitlines()]
        records=[json.loads(x) for x in (root/'records.jsonl').read_text().splitlines()] if (root/'records.jsonl').exists() else []
        attempts=len((root/'attempts.jsonl').read_text().splitlines())
        prefix_controls=sum(s['step'] for s in states)
        continuation_controls=sum(r['continuation_controls'] for r in records)
        pairings={r['state_id']:r['pairing'] for r in records}
        previous_seconds=read(root/'run.json')['wall_seconds']
    def branch(case,state,method,repeat_of=None):
        nonlocal attempts,continuation_controls
        if attempts>=p['max_continuations']: raise ValueError('Continuation cap reached')
        attempts+=1; job=f"{case['id']}--{method}"+('--repeat' if repeat_of else '')
        append(root/'attempts.jsonl',{'attempt':attempts,'job':job,'status':'started','repeat_of':repeat_of})
        runner.restore(state,case)
        actual=runner.capture(); components=component_hashes(actual)
        drift=max_difference(actual['snapshot']['physical_state'],state['snapshot']['physical_state'])
        if drift>1e-6: raise ValueError('Physical restore drift')
        if case['id'] in pairings: verify_pairing(pairings[case['id']],components)
        pairings[case['id']]=components
        begin=time.perf_counter()
        while not runner.done: runner.tick(method,p['budget_aware_reserve'])
        summary={'job':job,'attempt':attempts,'state_id':case['id'],'seed':case['seed'],'category':case['category'],
            'method':method,'repeat_of':repeat_of,'branch_step':state['step'],
            **outcome(runner.rows,state['step'],runner.executor.completed,runner.executor.aborted),
            'primitive_outcomes':json_value(runner.executor.completed),
            'pairing':components,'physical_restore_max_difference':drift,
            'observation_restore_max_difference':runner.restore_observation_delta,
            'seconds':time.perf_counter()-begin,'experiment':runner.experiment.summary(),
            'episode':f'episodes/{job}.json.gz'}
        if summary['controls']>200 or summary['interventions']>2: raise ValueError('Budget violation')
        data={'summary':summary,'controls':runner.rows}
        summary['trace_sha256']=digest(runner.rows)
        save_episode(root/summary['episode'],data)
        append(root/'records.jsonl',summary); records.append(summary)
        continuation_controls+=summary['continuation_controls']
        print(json.dumps({'attempt':attempts,'state':case['id'],'method':method,
                          'success':summary['success'],'controls':summary['continuation_controls']}),flush=True)
        return summary
    try:
        if resume:
            if read(root/'environment.json')!=runner.contract: raise ValueError('Resume environment differs')
            cases=[]
        else:
            write_json(root/'environment.json',runner.contract)
            cases=cases_and_geometry(runner,p,root)
        # Collect ALL states before seeing any action continuation outcome.
        for case in cases:
            runner.reset(case); runner.first_action_started=False
            reached=False
            while not runner.done:
                runner.prepare()
                if runner.experiment.onset is not None and runner.step>=runner.experiment.onset+case['capture_delay']:
                    reached=True; break
                runner.tick('prefix')
            prefix_controls+=runner.step
            alerts=[r['step'] for r in runner.rows if r['scores']['alert_active']]
            entry={**case,'reached':reached,'step':runner.step,'disturbance_onset':runner.experiment.onset,
                   'prefix_alerts':alerts,'selection_reason':'scheduled_boundary' if reached else
                   'unreached_trigger' if runner.experiment.onset is None else 'episode_ended_before_boundary',
                   'prefix_success':bool(runner.rows and runner.rows[-1]['success']),
                   'experiment':runner.experiment.summary()}
            if reached:
                entry['eligibility']=runner.executor.eligibility(runner.observation,runner.step)
                entry['causal']=causal_summary(runner.observation,runner.pending[1],runner.step)
                entry['observation']=json_value(runner.observation)
                entry['state']=f"states/{case['id']}.pt"
                snapshot.save(root/entry['state'],runner.capture())
            save_episode(root/'prefixes'/f"{case['id']}.json.gz",{'state':entry,'controls':runner.rows})
            append(root/'states.jsonl',entry); states.append(entry)
            print(json.dumps({'collected':case['id'],'reached':reached,'step':runner.step}),flush=True)
        if not resume:
            write_json(root/'collection-complete.json',{'states':len(states),'reached':sum(s['reached'] for s in states),
                'utc':datetime.now(timezone.utc).isoformat(),'before_action_continuations':True})
        for s in states:
            if not s['reached']: continue
            state=snapshot.load(root/s['state'])
            for method in (*ACTIONS,*p['baselines']):
                if method in ACTIONS and not s['eligibility'][method]['eligible']: continue
                if any(r['job']==f"{s['id']}--{method}" for r in records): continue
                branch(s,state,method)
        for category in p['categories'][:4]:
            s=next((s for s in states if s['category']==category['name'] and s['seed']==category['seeds'][0]),None)
            if s is None or not s['reached']: continue
            state=snapshot.load(root/s['state'])
            for method in ('continue','fixed_retry'):
                if any(r['job']==f"{s['id']}--{method}--repeat" for r in records): continue
                original=next(r for r in records if r['state_id']==s['id'] and r['method']==method)
                repeated=branch(s,state,method,original['job'])
                if repeated['trace_sha256']!=original['trace_sha256']: raise ValueError('Reproduction drift')
        write_json(root/'run.json',{'status':'complete','states_attempted':len(states),'attempts':attempts,
            'prefix_controls':prefix_controls,'continuation_controls':continuation_controls,
            'total_controls':prefix_controls+continuation_controls,
            'wall_seconds':previous_seconds+time.perf_counter()-started})
    except Exception as error:
        append(root/'errors.jsonl',{'type':type(error).__name__,'message':str(error),'attempts':attempts})
        write_json(root/'run.json',{'status':'failed','attempts':attempts,'error':str(error),
                                  'wall_seconds':previous_seconds+time.perf_counter()-started})
        raise
    finally:
        runner.close()


def recompute(root):
    root=Path(root); manifest=read(root/'manifest.json'); p=manifest['protocol']
    states=[json.loads(x) for x in (root/'states.jsonl').read_text().splitlines()]
    records=[json.loads(x) for x in (root/'records.jsonl').read_text().splitlines()]
    attempts=[json.loads(x) for x in (root/'attempts.jsonl').read_text().splitlines()]
    checks=[]; pairings={}; originals={r['job']:r for r in records}; control_count=0
    for r in records:
        with gzip.open(root/r['episode'],'rt') as f: episode=json.load(f)
        rows=episode['controls']; start=r['branch_step']
        assert [x['step'] for x in rows]==list(range(len(rows)))
        assert all(a['next_observation']==b['observation'] for a,b in zip(rows,rows[1:]))
        actual=outcome(rows,start,r['primitive_outcomes'],rows[-1]['aborted'])
        assert all(r[k]==v for k,v in actual.items())
        assert r['trace_sha256']==digest(rows) and r['controls']<=200 and r['interventions']<=2
        key=r['state_id']; pairings.setdefault(key,r['pairing']); assert pairings[key]==r['pairing']
        if r['repeat_of']:
            assert r['trace_sha256']==originals[r['repeat_of']]['trace_sha256']
        control_count+=actual['continuation_controls']; checks.append(r['job'])
    failed_numbers=[a['attempt'] for a in attempts if a['attempt'] not in {r['attempt'] for r in records}]
    correction=read(root/'runtime-correction.json') if (root/'runtime-correction.json').exists() else {}
    assert failed_numbers==correction.get('failed_attempt_numbers',[])
    assert len(attempts)<=128 and len(attempts)==len(records)+len(failed_numbers)
    expected={(s['id'],m) for s in states if s['reached'] for m in (*ACTIONS,*p['baselines'])
              if m not in ACTIONS or s['eligibility'][m]['eligible']}
    actual={(r['state_id'],r['method']) for r in records if not r['repeat_of']}
    assert expected==actual
    protected=preservation(manifest); assert protected['passed'],protected
    result=analyze(p,states,records)
    result.update(checks={'passed':True,'records':len(checks),'repeats':sum(bool(r['repeat_of']) for r in records),
                          'attempts':len(attempts),'failed_before_controls':failed_numbers,
                          'paired_states':len(pairings),'continuation_controls':control_count,
                          'all_expected_branches_recorded':True,'preservation':protected},
                  compute=read(root/'run.json'))
    write_json(root/'analysis.json',result)
    print(json.dumps({'decision':result['decision'],'methods':result['methods'],'checks':result['checks']},indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('command',choices=('freeze','run','recompute'))
    parser.add_argument('--config',default='configs/v2_decision_pilot.json')
    parser.add_argument('--root',default='experiments/v2/decision-pilot-01')
    parser.add_argument('--resume',action='store_true')
    args=parser.parse_args(); torch.set_num_threads(1)
    if args.command=='freeze': freeze(args.config)
    elif args.command=='run': execute(args.root,args.resume)
    else: recompute(args.root)
