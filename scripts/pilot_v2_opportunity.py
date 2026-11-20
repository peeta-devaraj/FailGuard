"""V2-05 feasibility, preregistration, and frozen fixed-retry delay branches."""

import argparse
from copy import deepcopy
from dataclasses import asdict
from datetime import datetime, timezone
import gzip
import json
import os
from pathlib import Path
import time

import numpy as np
import torch

import pilot_v2_decisions as infrastructure
from failguard import snapshot
from failguard.opportunity_window import (PHYSICAL, activation_due, disturbance_complete,
                                          effective_snapshot, physical_history)
from failguard.runtime import write_json
from failguard.simulation import json_value

read=infrastructure.read
sha=infrastructure.file_hash
digest=infrastructure.digest
append=infrastructure.append
save_episode=infrastructure.save_episode


class Runner(infrastructure.PilotRunner):
    def reset(self,case):
        self.settings={'policy_seed':0,'selector_seed':731}
        infrastructure.EvaluationRunner.reset(self,case)
        self.activation_step=None; self.activation_eligibility=None

    def restore(self,state,case):
        infrastructure.EvaluationRunner.restore(self,state,case)
        self.activation_step=None; self.activation_eligibility=None

    def signature(self):
        self.prepare()
        state=snapshot.capture(self.env,self.contract,self.generator,self.session,self.experiment,self.detector)
        return infrastructure.component_hashes({'snapshot':effective_snapshot(state),'pending':self.pending,'step':self.step})

    def tick(self,activate=False):
        self.prepare(); base,scores=self.pending; decision=None
        if activate and not self.activated:
            self.activated=True; self.activation_step=self.step
            self.activation_eligibility=self.executor.eligibility(self.observation,self.step)
        if self.activated and self.executor.active is None:
            choices=self.executor.eligibility(self.observation,self.step)
            action=self.session.choose('fixed_retry',choices)
            self.executor.start(action,self.observation,self.step,'v2_05_fixed_retry')
            decision={'action':action,'eligibility':choices}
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
            'scores':scores,'decision':decision,'recovery':active,'primitive_result':result,
            'success':bool(info['success']) and not self.executor.aborted,'native_info':info,
            'terminated':bool(term),'truncated':bool(trunc),'aborted':self.executor.aborted,
            'failure_event':failures,'disturbance_event':event,'interventions':self.executor.interventions}))
        self.step+=1; self.observation=following; self.pending=None


def assert_controller(runner):
    description=read('experiments/v2/tracking-diagnosis-03/controller.json')
    arm=runner.env.unwrapped.agent.controller.controllers['arm']
    assert json_value(asdict(arm.config))==description['config']
    assert runner.contract==description['contract']
    for path,h in description['library_sha256'].items(): assert sha(path)==h
    return description


def inventory(root):
    protected={}
    for base in ('configs','data','experiments','src','scripts','tests','docs','rescue-lab'):
        for directory,dirs,files in os.walk(base):
            dirs[:]=sorted(d for d in dirs if d not in ('node_modules','__pycache__','.pytest_cache')
                           and not (Path(directory)/d).is_relative_to(root))
            for name in sorted(files):
                path=Path(directory)/name; protected[path.as_posix()]=sha(path)
    for name in ('README.md','PROJECT_PLAN.md','.gitignore'):
        if Path(name).exists(): protected[name]=sha(name)
    return protected


def unchanged(protected):
    changed=[path for path,h in protected.items() if not Path(path).is_file() or sha(path)!=h]
    if changed: raise ValueError(f'Protected files changed: {changed}')


def init_feasibility(config):
    p=read(config); root=Path(p['output']); root.mkdir(parents=True,exist_ok=False)
    folder=root/'feasibility'; folder.mkdir()
    protected=inventory(root)
    paths=('configs/v2_opportunity_window.json','src/failguard/opportunity_window.py',
           'scripts/pilot_v2_opportunity.py','scripts/check_v2_opportunity.py','scripts/pilot_v2_decisions.py')
    inputs=infrastructure.frozen_inputs() | {path:protected[path] for path in paths}
    for sid in p['feasibility']['states']:
        path=f"{p['feasibility']['source']}/states/{sid}.pt"; inputs[path]=protected[path]
    write_json(folder/'manifest.json',{'protocol':p,'protected_sha256':protected,'input_sha256':inputs,
        'utc':datetime.now(timezone.utc).isoformat(),'phase':'A_saved_development_feasibility'})
    print(json.dumps({'phase':'A','frozen_files':len(protected)}),flush=True)


def verify_inputs(manifest):
    for path,h in manifest['input_sha256'].items():
        if sha(path)!=h: raise ValueError(f'Input changed: {path}')


def feasibility(root):
    root=Path(root); folder=root/'feasibility'; manifest=read(folder/'manifest.json'); p=manifest['protocol']
    if (folder/'receipt.json').exists(): raise FileExistsError('Retain the existing feasibility result')
    verify_inputs(manifest); plan=p['feasibility']; source=Path(plan['source'])
    source_cases={s['id']:s for s in (json.loads(x) for x in (source/'states.jsonl').read_text().splitlines())}
    runner=Runner(); actual=0; result=[]
    try:
        write_json(folder/'controller.json',assert_controller(runner))
        for sid in plan['states']:
            case=source_cases[sid]; state=snapshot.load(source/case['state'])
            experiment=state['snapshot']['experiment_state']
            complete=disturbance_complete(experiment['config'],experiment['onset'])
            assert not state['done'] and complete is not None and state['step']>=complete
            old_trace=None; old_starts=None; old_signatures=None
            for repeat in range(plan['restores_per_state']):
                runner.restore(state,case); captured=runner.capture()
                start=infrastructure.component_hashes(captured)
                drift=infrastructure.max_difference(captured['snapshot']['physical_state'],state['snapshot']['physical_state'])
                assert drift<=1e-6
                start_step=runner.step; signatures=[]
                while not runner.done and runner.step-start_step<plan['unprotected_controls_per_restore']:
                    if actual>=plan['maximum_controls']: raise ValueError('Feasibility control cap')
                    signatures.append(runner.signature()); actual+=1; runner.tick(False)
                    assert not runner.rows[-1]['disturbance_event'] and runner.executor.interventions==0
                rows=runner.rows[start_step:]
                if old_trace is not None:
                    assert rows==old_trace and start==old_starts and signatures==old_signatures
                old_trace=rows; old_starts=start; old_signatures=signatures
                save_episode(folder/f'{sid}--{repeat}.json.gz',{'controls':rows,'signatures':signatures,'start':start})
                result.append({'state_id':sid,'repeat':repeat,'controls':len(rows),'completed_disturbance_step':complete,
                    'branch_step':start_step,'physical_restore_max_difference':drift,'exact_restoration_and_history':True})
        write_json(folder/'receipt.json',{'status':'PASS','actual_controls':actual,'states':2,'records':result,
            'frozen_fixed_retry_only':True,'fresh_scenarios_executed':0})
        print(json.dumps({'phase':'A','status':'PASS','controls':actual}),flush=True)
    except Exception as error:
        write_json(folder/'receipt.json',{'status':'BLOCKED','actual_controls':actual,
            'error_type':type(error).__name__,'error':str(error),'records':result})
        raise
    finally: runner.close()


def register(root):
    root=Path(root); a=read(root/'feasibility/manifest.json'); p=a['protocol']; plan=p['experiment']
    assert read(root/'feasibility/receipt.json')['status']=='PASS'
    assert read(root/'feasibility/checks.json')['status']=='PASS'
    unchanged(a['protected_sha256']); verify_inputs(a)
    seeds=plan['seeds']; assert len(set(seeds))==6 and all(213000<=s<214000 for s in seeds)
    assert plan['delays']==[0,2,5,10,20] and plan['maximum_controls']==58400
    cases=[{'id':f'window-{s}-{f}-{v}','seed':s,'family':f,'severity':v,'partition':'v2-development'}
           for s in seeds for f in plan['families'] for v in plan['severities']]
    assert len(cases)==36 and len(cases)*len(plan['methods'])==252
    folder=root/'experiment'; folder.mkdir(exist_ok=False)
    protected=dict(a['protected_sha256'])
    for path in (root/'feasibility').rglob('*'):
        if path.is_file(): protected[path.as_posix()]=sha(path)
    write_json(folder/'manifest.json',{'status':'registered_after_phase_a_before_fresh_prefixes',
        'utc':datetime.now(timezone.utc).isoformat(),'protocol':p,'cases':cases,
        'input_sha256':a['input_sha256'],'protected_sha256':protected})
    for name in ('states','prefixes','episodes','reference-hashes'): (folder/name).mkdir()
    print(json.dumps({'phase':'B','registered_cases':36,'primary':252,'maximum_continuations':256}),flush=True)


def execute(root):
    root=Path(root); folder=root/'experiment'; manifest=read(folder/'manifest.json'); p=manifest['protocol']; plan=p['experiment']
    verify_inputs(manifest)
    if (folder/'attempts.jsonl').exists(): raise FileExistsError('Do not overwrite or extend registered outcomes')
    runner=Runner(); actual=0; attempts=0; prefix_controls=0; started=time.perf_counter(); entries=[]; baselines={}; records=[]
    def consume():
        nonlocal actual
        if actual>=plan['maximum_controls']: raise ValueError('Registered simulation cap reached')
        actual+=1
    try:
        write_json(folder/'controller.json',assert_controller(runner))
        # Fixed collection list; no continuation outcome is seen during collection.
        for case in manifest['cases']:
            runner.reset(case); initial=digest(runner.env.unwrapped.get_state_dict()); reached=False
            while not runner.done:
                runner.prepare()
                complete=disturbance_complete(runner.experiment.config.to_dict(),runner.experiment.onset)
                if complete is not None and runner.step>=complete:
                    assert runner.step==complete; reached=True; break
                consume(); prefix_controls+=1; runner.tick(False)
            state=runner.capture(); name=f"states/{case['id']}.pt"; snapshot.save(folder/name,state)
            entry={**case,'state':name,'anchor':runner.step if reached else None,
                'branch_step':runner.step,'disturbance_onset':runner.experiment.onset,
                'disturbance_completion':disturbance_complete(runner.experiment.config.to_dict(),runner.experiment.onset),
                'initial_physical_sha256':initial,'prefix_success':runner.rows[-1]['success'],
                'status':'live_post_disturbance' if reached else 'unreached_trigger' if runner.experiment.onset is None else
                    'ended_at_completed_disturbance' if runner.step>=disturbance_complete(runner.experiment.config.to_dict(),runner.experiment.onset)
                    else 'ended_during_disturbance'}
            save_episode(folder/'prefixes'/f"{case['id']}.json.gz",{'entry':entry,'controls':runner.rows})
            append(folder/'states.jsonl',entry); entries.append(entry)
            print(json.dumps({'collected':case['id'],'status':entry['status'],'anchor':entry['anchor']}),flush=True)
        write_json(folder/'collection-complete.json',{'cases':len(entries),'before_continuations':True})
        def branch(entry,method,repeat=False):
            nonlocal attempts
            if attempts>=plan['maximum_continuations']: raise ValueError('Registered continuation cap')
            attempts+=1; job=entry['id']+'--'+method+('--repeat' if repeat else '')
            append(folder/'attempts.jsonl',{'attempt':attempts,'job':job})
            state=snapshot.load(folder/entry['state']); runner.restore(state,entry)
            start_step=runner.step; start=infrastructure.component_hashes(runner.capture())
            drift=infrastructure.max_difference(runner.env.unwrapped.get_state_dict(),state['snapshot']['physical_state'])
            assert drift<=1e-6
            baseline=baselines.get(entry['id']); reference_hashes={}; state_checks=0; history_checks=0
            seen_alert=any(r['scores']['alert_active'] for r in runner.rows)
            first_physical=None; first_action=None
            while not runner.done:
                runner.prepare(); seen_alert|=runner.pending[1]['alert_active']
                before_physical=runner.executor.interventions==0
                if before_physical:
                    signature=digest(runner.signature())
                    if method=='no_recovery' and not repeat: reference_hashes[runner.step]=signature
                    else:
                        assert str(runner.step) in baseline['hashes'] or runner.step in baseline['hashes']
                        assert signature==baseline['hashes'].get(runner.step,baseline['hashes'].get(str(runner.step)))
                        state_checks+=1
                activate=activation_due(method,runner.step,entry['anchor'],seen_alert)
                consume(); runner.tick(activate)
                row=runner.rows[-1]; decision=row['decision']
                is_physical=decision is not None and decision['action'] in PHYSICAL
                if first_physical is None and is_physical:
                    first_physical=row['step']; first_action=decision['action']
                if before_physical and not is_physical and baseline:
                    assert physical_history(row)==physical_history(baseline['rows'][row['step']])
                    history_checks+=1
                # All physical disturbance commands executed in the common prefix.
                assert not row['disturbance_event']
            alerts=[r['step'] for r in runner.rows if r['scores']['alert_active']]
            result={**entry,'job':job,'method':method,'repeat':repeat,'success':runner.rows[-1]['success'],
                'controls':runner.step,'continuation_controls':runner.step-start_step,
                'interventions':runner.executor.interventions,'cost':.001*runner.step+.05*runner.executor.interventions,
                'activation_step':runner.activation_step,'activation_eligibility':runner.activation_eligibility,
                'activation_physical_eligible':(any(runner.activation_eligibility[a]['eligible'] for a in PHYSICAL)
                    if runner.activation_eligibility is not None else None),
                'first_physical_step':first_physical,'first_physical_action':first_action,
                'natural_termination_before_activation':runner.activation_step is None and runner.rows[-1]['terminated'],
                'horizon_before_activation':runner.activation_step is None and runner.rows[-1]['truncated'],
                'no_physical_intervention':first_physical is None,'alerts':alerts,
                'primitive_outcomes':json_value(runner.executor.completed),'experiment':runner.experiment.summary(),
                'start_components':start,'physical_restore_max_difference':drift,
                'pre_physical_state_checks':state_checks,'unprotected_history_checks':history_checks,
                'trace_sha256':digest(runner.rows),'episode':f'episodes/{job}.json.gz'}
            assert runner.step<=200 and runner.executor.interventions<=2
            save_episode(folder/result['episode'],{'summary':result,'controls':runner.rows})
            append(folder/'records.jsonl',result); records.append(result)
            if method=='no_recovery' and not repeat:
                save_episode(folder/'reference-hashes'/f"{entry['id']}.json.gz",reference_hashes)
                baselines[entry['id']]={'rows':runner.rows,'hashes':reference_hashes,'start':start}
            else: assert start==baseline['start']
            if repeat:
                original=next(r for r in records if r['method']==method and r['id']==entry['id'] and not r['repeat'])
                assert original['trace_sha256']==result['trace_sha256']
            print(json.dumps({'attempt':attempts,'case':entry['id'],'method':method,'success':result['success'],
                'activation':result['activation_step'],'physical_start':first_physical}),flush=True)
        for entry in entries:
            for method in plan['methods']: branch(entry,method)
        for family in plan['families']:
            entry=next(e for e in entries if e['seed']==213000 and e['family']==family and e['severity']=='high')
            for method in ('no_recovery','delay_20'): branch(entry,method,True)
        write_json(folder/'run.json',{'status':'complete','cases':len(entries),'continuations':attempts,
            'actual_controls':actual,'prefix_controls':prefix_controls,'runner_seconds':time.perf_counter()-started,
            'maximum_controls':plan['maximum_controls']})
    except Exception as error:
        append(folder/'errors.jsonl',{'type':type(error).__name__,'message':str(error),'attempts':attempts,'controls':actual})
        write_json(folder/'run.json',{'status':'stopped','controls':actual,'attempts':attempts,'error':str(error)})
        raise
    finally: runner.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('command',choices=('init-feasibility','feasibility','register','run'))
    parser.add_argument('--config',default='configs/v2_opportunity_window.json')
    parser.add_argument('--root',default='experiments/v2/opportunity-window-05')
    args=parser.parse_args(); torch.set_num_threads(1)
    if args.command=='init-feasibility': init_feasibility(args.config)
    elif args.command=='feasibility': feasibility(args.root)
    elif args.command=='register': register(args.root)
    else: execute(args.root)
