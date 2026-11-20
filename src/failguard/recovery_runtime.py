"""M7 execution and development evidence, with no environment-state repair."""

import json
from pathlib import Path
import time
import imageio.v2 as imageio
import numpy as np
import torch

from . import snapshot
from .bc import policy_from_checkpoint
from .config import EpisodeConfig
from .detector_runtime import load_detector
from .disturbances import DisturbanceConfig, DisturbanceExperiment
from .phases import geometry
from .recovery import RecoveryExecutor, RecoverySession
from .runtime import write_json
from .simulation import make_env, seed_everything, environment_contract, json_value
from .demonstrations import file_hash
from .rollout_dataset import physical_digest


def run_recovery(config, seed, family, method, trigger, output, controlled_action=None, render=False, snapshot_check=False):
    if seed not in config['development_seeds'] or family not in config['families']:
        raise ValueError('M7 pilot only permits declared development scenarios')
    if trigger not in ('detector','confirmed_failure'):
        raise ValueError('Declare detector or controlled confirmed-failure trigger')
    output=Path(output); output.mkdir(parents=True,exist_ok=False)
    settings=EpisodeConfig(task='StackCube-v1',controller='pd_ee_delta_pos',seed=seed,render=render)
    seed_everything(0)
    checkpoint='data/checkpoints/stackcube-bc-v1/policy.pt'
    saved=torch.load(checkpoint,map_location='cpu',weights_only=False)
    policy=policy_from_checkpoint(saved)
    detector=load_detector('configs/detector_v1.json'); detector.reset()
    executor=RecoveryExecutor(config); session=RecoverySession(policy,executor,config['selector_seed'])
    experiment=DisturbanceExperiment(DisturbanceConfig(family=family,severity=config['severity'],seed=seed))
    env=make_env(settings); writer=None
    rows=[]; decisions=[]; used_controlled=False; resets=0; started=time.perf_counter()
    try:
        observation,_=env.reset(seed=seed); experiment.reset(observation)
        contract=environment_contract(env,settings)
        if contract['id']!=saved['settings']['contract']['id']: raise ValueError('Recovery controller contract changed')
        generator=np.random.default_rng(0)
        initial=snapshot.capture(env,contract,generator,session,experiment,detector)
        snapshot.save(output/'initial-state.pt',initial)
        if render: writer=imageio.get_writer(output/'rollout.mp4',fps=20)
        for step in range(200):
            phase=experiment.phases.phase
            with torch.inference_mode(): base=policy.act(observation).numpy()[0]
            scores=detector.observe(observation,base,step)
            physical=[e for e in experiment.labels.events if e['type'] in ('grasp_failure','object_drop','placement_failure')]
            requested=(scores['alert_active'] if trigger=='detector' else bool(physical) and not used_controlled)
            if requested and executor.active is None:
                eligibility=executor.eligibility(observation,step)
                choice=(controlled_action if trigger=='confirmed_failure' and controlled_action else session.choose(method,eligibility))
                accepted=choice is not None and eligibility[choice]['eligible']
                decisions.append({'step':step,'trigger':trigger,'requested':choice,'accepted':accepted,'eligibility':eligibility,
                                  'oracle_event':physical[0] if trigger=='confirmed_failure' and physical else None})
                if accepted: executor.start(choice,observation,step,trigger)
                if trigger=='confirmed_failure': used_controlled=True
            active=json_value(executor.active)
            selected=executor.command(observation,base,step)
            executed,disturbances=experiment.before_step(env,observation,selected,step)
            assert np.isfinite(executed).all() and abs(executed).max()<=1
            following,reward,terminated,truncated,info=env.step(executed)
            native_end=bool(terminated or truncated)
            failures=experiment.after_step(following,selected,info,step,bool(truncated))
            completed=executor.after_step(following,step,native_end)
            palm_force=float(torch.linalg.vector_norm(env.unwrapped.agent.robot.get_net_contact_forces(['panda_hand'])).item())
            if completed:
                completed['evaluator_grasped_at_end']=bool(info['is_cubeA_grasped'])
                completed['evaluator_task_success_at_end']=bool(info['success'])
            if snapshot_check and executor.active is not None and executor.active['duration']==3:
                saved_active=snapshot.capture(env,contract,generator,session,experiment,detector)
                snapshot.save(output/'active-state.pt',saved_active)
            if completed and completed['return_to_policy']:
                policy.reset(); resets+=1
            record={'step_index':step,'observation':observation,'base_action':base,'selected_action':selected,
                'episode_id':output.name,'environment_seed':seed,'policy_seed':0,'simulation_time':step/20,
                'task_phase':phase,'recovery_action':active['name'] if active else None,
                'recovery_decision_index':active['index'] if active else None,
                'executed_action':executed,'next_observation':following,'reward':float(reward),
                'task_success':bool(info['success']),'native_terminated':bool(terminated),'truncated':bool(truncated),
                'terminated':bool(terminated) or executor.aborted,'termination_reason':'safe_abort' if executor.aborted else None,
                'failure_event':failures,'disturbance_event':disturbances,'evaluator_info':info,
                'palm_net_contact_force_newtons':palm_force,
                'recovery':active,'recovery_completed':completed,'policy_queue_reset':bool(completed and completed['return_to_policy']),
                **scores}
            rows.append(json_value(record))
            if writer: writer.append_data(env.render()[0].cpu().numpy())
            observation=following
            if native_end or executor.aborted: break
        if writer: writer.close(); writer=None
        with (output/'steps.jsonl').open('x') as f:
            for row in rows: f.write(json.dumps(row,allow_nan=False)+'\n')
        summary={'seed':seed,'family':family,'method':method,'trigger':trigger,'controlled_action':controlled_action,
            'success':rows[-1]['task_success'],'steps':len(rows),'aborted':executor.aborted,
            'interventions':executor.interventions,'recovery_controls':sum(r['recovery'] is not None and r['recovery']['name']!='continue' for r in rows),
            'primitive_outcomes':executor.completed,'decisions':decisions,'policy_resumptions':resets,
            'intervention_cost':executor.interventions*config['intervention_cost'],
            'control_cost':len(rows)*config['control_cost'],'experiment':experiment.summary(),
            'checkpoint_sha256':file_hash(checkpoint),'detector_identity':detector.identity,'recovery_identity':executor.identity,
            'initial_physical_sha256':physical_digest(initial['physical_state']),
            'max_palm_net_contact_force_newtons':max(r['palm_net_contact_force_newtons'] for r in rows),
            'output':str(output),'wall_seconds':time.perf_counter()-started,
            'scope':'controlled/oracle-assisted primitive feasibility' if trigger=='confirmed_failure' else 'frozen-detector baseline'}
        assert len(rows)<=200 and executor.interventions<=2
        if snapshot_check:
            # Experimental restoration occurs after the evidence episode, not as a recovery action.
            obs=snapshot.restore(env,contract,generator,initial,session,experiment=experiment,monitor=detector)
            assert executor.next_step==0 and executor.interventions==0
            summary['initial_session_snapshot_restored']=True
            if (output/'active-state.pt').exists():
                state=snapshot.load(output/'active-state.pt'); traces=[]
                for _ in range(2):
                    obs=snapshot.restore(env,contract,generator,state,session,experiment=experiment,monitor=detector)
                    continuation=[]
                    for t in range(executor.next_step,executor.next_step+5):
                        with torch.inference_mode(): base=policy.act(obs).numpy()[0]
                        score=detector.observe(obs,base,t)
                        command=executor.command(obs,base,t)
                        action,_=experiment.before_step(env,obs,command,t)
                        obs,_,term,trunc,info=env.step(action)
                        experiment.after_step(obs,command,info,t,bool(trunc))
                        result=executor.after_step(obs,t,bool(term or trunc))
                        if result and result['return_to_policy']: policy.reset()
                        continuation.append(json_value({'observation':obs,'action':action,'score':score,'executor':executor.get_state()}))
                    traces.append(continuation)
                assert traces[0]==traces[1]
                summary['active_snapshot_two_cold_branches_exact']=True
        write_json(output/'summary.json',summary)
        return summary
    finally:
        if writer: writer.close()
        env.close()
