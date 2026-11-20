"""V2-04 Stage A: one registered profile, unchanged guards and controller."""

import argparse
from dataclasses import asdict
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import time

import numpy as np
import torch

import diagnose_v2_tracking as tracking
from continue_v2_tracking import ordered_contacts
from failguard.incremental_descent import IncrementalDescentExecutor, migrate_boundary
from failguard.recovery import RecoverySession

read=tracking.read
digest=tracking.digest
sha=tracking.sha
append=tracking.append
write_json=tracking.write_json


class PhysicalTelemetry(tracking.Telemetry):
    def sample(self,phase):
        result=super().sample(phase)
        base=self.runner.env.unwrapped
        result.update(source_pose=tracking.array(base.cubeA.pose.raw_pose)[0].tolist(),
                      target_pose=tracking.array(base.cubeB.pose.raw_pose)[0].tolist())
        return result


def limits(sample,option,behavior):
    source=np.asarray(sample['source_pose'][:3]); target=np.asarray(sample['target_pose'][:3])
    tcp=np.asarray(sample['tcp']); width=sum(sample['qpos'][7:9]); stage=option['stage']
    metrics={'tcp_column':float(np.linalg.norm(tcp[:2]-option['column_xy'])),
             'source_column':float(np.linalg.norm((source-target)[:2])),
             'target_motion':float(np.linalg.norm(target-option['target_anchor'])),
             'tcp_source_distance':float(np.linalg.norm(tcp-source)),
             'carry_offset_drift':float(np.linalg.norm(tcp-source-option['carry_offset'])),
             'width':width}
    failures=[]
    if metrics['tcp_column']>.003 or metrics['source_column']>.012: failures.append('placement_column_lost')
    if metrics['target_motion']>.003: failures.append('target_moved')
    if any(np.any(v<[-.3,-.3,.012]) or np.any(v>[.3,.3,.3]) for v in (source,target,tcp)):
        failures.append('observation_outside_workspace')
    if stage=='lower':
        if metrics['carry_offset_drift']>.025: failures.append('carry_offset_lost')
        if width>=.07 or metrics['tcp_source_distance']>.045: failures.append('holding_proxy_lost')
        for pose in (sample['source_pose'],sample['target_pose']):
            q=np.asarray(pose[3:]); cosine=1-2*(q[1]**2+q[2]**2)
            if abs(np.linalg.norm(q)-1)>.001 or cosine<behavior['minimum_upright_axis_cosine']:
                failures.append('pose_tilted')
    return metrics,sorted(set(failures))


def freeze(config):
    p=read(config); root=Path(p['output'])
    assert p['stage_a']['maximum_controls']==500 and p['stage_a']['maximum_branch_controls']==82
    assert len(p['stage_a']['states'])==3 and p['profile']['lower_controls']==64
    root.mkdir(parents=True,exist_ok=False); protected={}
    for base in ('configs','data','experiments','src','scripts','tests','docs','rescue-lab'):
        for directory,dirs,files in os.walk(base):
            dirs[:]=sorted(d for d in dirs if d not in ('node_modules','__pycache__','.pytest_cache')
                           and not (Path(directory)/d).is_relative_to(root))
            for name in sorted(files):
                path=Path(directory)/name; protected[path.as_posix()]=sha(path)
    for name in ('README.md','PROJECT_PLAN.md','.gitignore'):
        if Path(name).exists(): protected[name]=sha(name)
    sources=('configs/v2_incremental_descent.json','src/failguard/incremental_descent.py',
             'scripts/pilot_v2_incremental_descent.py','scripts/check_v2_incremental_descent.py')
    inputs=read(Path(p['source'])/'manifest.json')['input_sha256'] | {s:protected[s] for s in sources}
    for sid in p['stage_a']['states']:
        path=f"{p['source']}/boundaries/{sid}.pt"; inputs[path]=protected[path]
    write_json(root/'manifest.json',{'status':'predeclared_before_new_profile_physics',
        'utc':datetime.now(timezone.utc).isoformat(),'protocol':p,'input_sha256':inputs,
        'protected_sha256':protected,'maximum_stage_a_controls':492,
        'stage_b_registered':False})
    for name in ('states','traces'): (root/name).mkdir()
    print(json.dumps({'frozen':str(root/'manifest.json'),'files':len(protected),'maximum_stage_a_controls':492}),flush=True)


def execute(root):
    root=Path(root); manifest=read(root/'manifest.json'); p=manifest['protocol']; profile=p['profile']; plan=p['stage_a']
    if (root/'attempts.jsonl').exists(): raise FileExistsError('Do not overwrite or extend this fixed batch')
    for path,expected in manifest['input_sha256'].items():
        if sha(path)!=expected: raise ValueError(f'Frozen input changed: {path}')
    frozen=read('configs/recovery_v1.json'); old=read('configs/v2_near_target_pilot.json')
    runner=tracking.v202.Runner(old)
    runner.executor=IncrementalDescentExecutor(frozen,old['behavior'],profile)
    runner.session=RecoverySession(runner.policy,runner.executor)
    source=Path(p['source']); old_states={s['id']:s for s in (json.loads(x) for x in
        Path('experiments/v2/near-target-02/states.jsonl').read_text().splitlines())}
    actual=0; attempts=0; started=time.perf_counter(); originals={}; starts={}; mid=None
    try:
        arm=runner.env.unwrapped.agent.controller.controllers['arm']
        description=read(source/'controller.json')
        assert tracking.config_value(asdict(arm.config))==description['config']
        assert runner.contract==description['contract']
        for path,expected in description['library_sha256'].items(): assert sha(path)==expected
        write_json(root/'controller.json',description)
        prepared={}
        for sid in plan['states']:
            original=tracking.snapshot.load(source/'boundaries'/f'{sid}.pt')
            revised=migrate_boundary(original,runner.executor)
            restored=tracking.deepcopy(revised)
            restored['snapshot']['policy_state']['executor']['identity']=runner.executor.frozen_identity
            restored['snapshot']['policy_state']['executor']['active']['eligibility']['lift_place']['reserved_controls']=54
            assert digest(restored)==digest(original)
            tracking.snapshot.save(root/'states'/f'{sid}.pt',revised); prepared[sid]=revised
            write_json(root/'states'/f'{sid}.json',{'source':f"{p['source']}/boundaries/{sid}.pt",
                'source_sha256':sha(source/'boundaries'/f'{sid}.pt'),'step':original['step'],
                'original_option_start':original['snapshot']['policy_state']['executor']['active']['start_step'],
                'only_metadata_changes':['executor.identity','active.eligibility.lift_place.reserved_controls'],
                'reservation':106,'physical_controller_monitor_rng_unchanged':True})
        for repeat in (False,True):
            for sid in plan['states']:
                attempts+=1; job=sid+('--repeat' if repeat else '--primary')
                append(root/'attempts.jsonl',{'attempt':attempts,'job':job,'repeat':repeat})
                state=prepared[sid]; runner.restore(state,old_states[sid]); restored=runner.capture()
                components=tracking.v202.hashes(restored)
                drift=tracking.v202.previous.max_difference(restored['snapshot']['physical_state'],state['snapshot']['physical_state'])
                assert drift<=1e-6
                if sid in starts: assert starts[sid]==components
                starts[sid]=components; samples=[]; transition=None; stop=None; violations=[]
                initial_z=float(tracking.array(runner.env.unwrapped.agent.tcp.pose.p)[0,2])
                initial_option=tracking.deepcopy(runner.executor.active)
                for _ in range(plan['maximum_branch_controls']):
                    if actual>=plan['maximum_controls']: raise ValueError('Stage A control cap')
                    before=tracking.array(runner.env.unwrapped.agent.tcp.pose.p)[0]
                    with PhysicalTelemetry(runner) as telemetry:
                        actual+=1; runner.tick('near_then_fixed')
                        row=runner.rows[-1]; option=row['recovery']; command=np.asarray(row['selected_action'])
                        assert option and option['name']=='lift_place'
                        assert np.linalg.norm(command[:3])<=.500001 and abs(command[3])<=1
                        assert np.linalg.norm(command[:2])<1e-8
                        if option['stage']=='lower': assert -.05000001<=command[2]<=0
                        post=telemetry.sample('post_control'); step_limits=[]; metrics=[]
                        for sample in telemetry.rows+[post]:
                            values,reasons=limits(sample,option,runner.executor.behavior)
                            step_limits+=reasons; metrics.append(values)
                        violations.extend(step_limits)
                        after=np.asarray(post['tcp'])
                        remaining_z=float(after[2]-initial_option['lower_goal'][2])
                        active=runner.executor.active; result=row['primitive_result']
                        if option['stage']=='lower' and ((active and active['stage']=='release_retreat')
                                or (result and result['stage']=='release_retreat')):
                            transition={'step':row['step']+1,'lower_controls':option['stage_controls']+1,
                                        'remaining_z_metres':remaining_z,'within_5mm':abs(remaining_z)<=.005}
                        samples.append({'row':row,'command':telemetry.command,'physics':telemetry.rows,'post':post,
                            'active_after':tracking.deepcopy(active),
                            'metrics':{'per_step_delta_xyz':(after-before).tolist(),
                                'vertical_progress':initial_z-after[2],'remaining_z':remaining_z,
                                'tcp_column':metrics[-1]['tcp_column'],
                                'maximum_physics_tcp_column':max(m['tcp_column'] for m in metrics),
                                'source_column':metrics[-1]['source_column'],'target_motion':metrics[-1]['target_motion'],
                                'tcp_source_distance':metrics[-1]['tcp_source_distance'],
                                'carry_offset_drift':metrics[-1]['carry_offset_drift'],'width':metrics[-1]['width'],
                                'observed_limit_failures':sorted(set(step_limits))}})
                    if mid is None and not repeat and active and active['stage']=='lower':
                        mid=(sid,runner.capture()); tracking.snapshot.save(root/'mid-profile.pt',mid[1])
                    if result or runner.done or step_limits:
                        stop=result['reason'] if result else 'native_end' if runner.done else 'observed_limit_stop'
                        break
                if stop is None: stop='registered_option_budget'
                path=tracking.write_trace(root,job,samples)
                normalized=digest(ordered_contacts(samples))
                if repeat: assert originals[sid]==normalized, 'Repeated physical profile trace differs'
                else: originals[sid]=normalized
                final=samples[-1]; result=final['row']['primitive_result']
                record={'job':job,'state_id':sid,'repeat':repeat,'controls':len(samples),'stop':stop,
                    'trace':path,'trace_sha256':digest(samples),'contact_order_normalized_sha256':normalized,
                    'pairing':components,'physical_restore_max_difference':drift,
                    'initial_step':state['step'],'final_step':runner.step,'interventions':runner.executor.interventions,
                    'continuation_cost':.001*len(samples)+.05*runner.executor.interventions,
                    'full_option_elapsed_controls':24+len(samples),'lower_transition':transition,
                    'safe_full_descent':bool(transition and transition['within_5mm'] and not violations),
                    'primitive_completed':bool(result and result['primitive_completed']),
                    'native_task_success':bool(final['row']['success']),
                    'observed_limit_failures':sorted(set(violations)),
                    'vertical_progress_metres':final['metrics']['vertical_progress'],
                    'remaining_z_metres':final['metrics']['remaining_z'],
                    'maximum_tcp_column_metres':max(s['metrics']['maximum_physics_tcp_column'] for s in samples)}
                assert runner.step<=200 and runner.executor.interventions<=2 and record['full_option_elapsed_controls']<=106
                append(root/'records.jsonl',record)
                print(json.dumps({k:record[k] for k in ('job','controls','stop','safe_full_descent',
                    'vertical_progress_metres','remaining_z_metres','maximum_tcp_column_metres')}),flush=True)
        audit={'passed':False,'reason':'no_live_incremental_step_available'}
        if mid:
            sid,state=mid; values=[]
            for _ in range(2):
                runner.restore(state,old_states[sid]); values.append(tracking.v202.hashes(runner.capture()))
                assert runner.executor.active==state['snapshot']['policy_state']['executor']['active']
                assert runner.executor.next_step==state['step'] and runner.executor.interventions==1
            assert values[0]==values[1]
            audit={'passed':True,'state_id':sid,'cold_restores':2,'advanced_controls':0,'components':values[0]}
        write_json(root/'snapshot-audit.json',audit)
        write_json(root/'stage-a-run.json',{'status':'complete','attempts':attempts,'actual_controls':actual,
            'runner_seconds':time.perf_counter()-started,'maximum_controls':plan['maximum_controls'],
            'stage_b_registered':False,'stage_b_continuations':0})
    except Exception as error:
        append(root/'errors.jsonl',{'type':type(error).__name__,'message':str(error),'attempts':attempts,'controls':actual})
        write_json(root/'stage-a-run.json',{'status':'failed','attempts':attempts,'actual_controls':actual,'error':str(error)})
        raise
    finally: runner.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('command',choices=('freeze','run'))
    parser.add_argument('--config',default='configs/v2_incremental_descent.json')
    parser.add_argument('--root',default='experiments/v2/incremental-descent-04')
    args=parser.parse_args(); torch.set_num_threads(1)
    if args.command=='freeze': freeze(args.config)
    else: execute(args.root)
