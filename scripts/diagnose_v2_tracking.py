"""Bounded V2-03 controller telemetry. No controller or behavior changes."""

import argparse
from copy import deepcopy
from dataclasses import asdict
from datetime import datetime, timezone
import gzip
import inspect
import json
import os
from pathlib import Path
import time

import numpy as np
import torch

import pilot_v2_near_target as v202
from failguard import snapshot
from failguard.phases import geometry
from failguard.runtime import write_json
from failguard.simulation import json_value

read=v202.read
digest=v202.digest
append=v202.append
sha=v202.file_hash


def validate(p):
    total=len(p['states'])*(p['boundary_option_controls']+1+
          (len(p['magnitudes'])+len(p['repeat_magnitudes']))*p['maximum_probe_controls'])
    if (len(set(p['states']))!=3 or p['guard_metres']!=.003 or p['maximum_probe_controls']!=3
            or any(m>0 or m<-.5 for m in p['magnitudes'])
            or not set(p['repeat_magnitudes'])<=set(p['magnitudes'])
            or total>p['maximum_total_controls'] or p['maximum_total_controls']>160):
        raise ValueError('Diagnostic plan exceeds bounds or changes the guard')
    return total


def motion(before,after,target):
    before,after,target=map(lambda x:np.asarray(x,dtype=float),(before,after,target))
    observed=after-before; requested=target-before
    return {'requested_xyz_metres':requested.tolist(),'observed_xyz_metres':observed.tolist(),
            'error_xyz_metres':(after-target).tolist(),'lateral_metres':float(np.linalg.norm(observed[:2]))}


def config_value(value):
    if isinstance(value,type): return value.__module__+'.'+value.__qualname__
    if isinstance(value,Path): return str(value)
    if isinstance(value,dict): return {k:config_value(v) for k,v in value.items()}
    if isinstance(value,(tuple,list)): return [config_value(v) for v in value]
    return json_value(value)


def freeze(config):
    p=read(config); maximum=validate(p); root=Path(p['output']); root.mkdir(parents=True,exist_ok=False)
    protected={}
    for base in ('configs','data','experiments','src','scripts','tests','docs','rescue-lab'):
        for directory,dirs,files in os.walk(base):
            dirs[:]=sorted(d for d in dirs if d not in ('node_modules','__pycache__','.pytest_cache')
                           and not (Path(directory)/d).is_relative_to(root))
            for name in sorted(files):
                path=Path(directory)/name; protected[path.as_posix()]=sha(path)
    for name in ('README.md','PROJECT_PLAN.md','.gitignore'):
        if Path(name).exists(): protected[name]=sha(name)
    source_manifest=read(Path(p['source'])/'manifest.json')
    inputs=source_manifest['input_sha256'] | {
        s:protected[s] for s in ('scripts/diagnose_v2_tracking.py','configs/v2_tracking_diagnosis.json')}
    write_json(root/'manifest.json',{'protocol':p,'utc':datetime.now(timezone.utc).isoformat(),
        'status':'predeclared_before_diagnostic_physics','maximum_planned_controls':maximum,
        'protected_sha256':protected,'input_sha256':inputs})
    for name in ('boundaries','traces'): (root/name).mkdir()
    print(json.dumps({'frozen':str(root/'manifest.json'),'files':len(protected),'maximum_controls':maximum}),flush=True)


def array(x):
    return x.detach().cpu().numpy().copy() if hasattr(x,'detach') else np.asarray(x).copy()


class Telemetry:
    def __init__(self,runner):
        self.runner=runner; self.arm=runner.env.unwrapped.agent.controller.controllers['arm']
        self.robot=runner.env.unwrapped.agent.robot; self.scene=runner.env.unwrapped.scene
        self.original_set=self.arm.set_action; self.original_before=self.arm.before_simulation_step
        self.original_ik=self.arm.kinematics.compute_ik
        self.rows=[]; self.command=None; self.ik_none=None

    def fk(self,full_q):
        k=self.arm.kinematics
        k.pmodel.compute_forward_kinematics(array(full_q)[0,array(k.pmodel_active_joint_indices)])
        pose=k.pmodel.get_link_pose(k.end_link_idx)
        from mani_skill.utils.structs import Pose
        return array((self.arm.root_link.pose*Pose.create(pose)).p)[0].tolist()

    def sample(self,phase):
        contacts=[]
        for contact in self.scene.get_contacts():
            impulse=np.sum([np.asarray(p.impulse) for p in contact.points],axis=0) if len(contact.points) else np.zeros(3)
            contacts.append({'bodies':[b.entity.name for b in contact.bodies],
                             'impulse':impulse.tolist(),'points':len(contact.points)})
        return {'phase':phase,'physics_index':int(self.arm._step),
            'tcp':array(self.runner.env.unwrapped.agent.tcp.pose.p)[0].tolist(),
            'arm_link_tcp':array(self.arm.ee_pose.p)[0].tolist(),
            'qpos':array(self.robot.get_qpos())[0].tolist(),'qvel':array(self.robot.get_qvel())[0].tolist(),
            'drive_targets':array(self.robot.get_drive_targets())[0].tolist(),
            'contacts':contacts}

    def ik(self,*args,**kwargs):
        result=self.original_ik(*args,**kwargs); self.ik_none=result is None
        return result

    def set(self,action):
        self.rows=[]; before=array(self.robot.get_qpos())
        self.original_set(action)
        target_q=before.copy(); target_q[:,array(self.arm.active_joint_indices)]=array(self.arm._target_qpos)
        target_world=array((self.arm.root_link.pose*self.arm._target_pose).p)[0]
        limits=array(self.robot.get_qlimits())[0]
        indices=array(self.arm.active_joint_indices)
        path=[{'alpha':a,'tcp':self.fk(before+a*(target_q-before))} for a in (0.,.25,.5,.75,1.)]
        self.command={'normalized_arm_action':array(action)[0].tolist(),
            'scaled_arm_action':array(self.arm._preprocess_action(action.clone()))[0].tolist(),
            'target_pose_base':array(self.arm._target_pose.raw_pose)[0].tolist(),
            'root_pose_world':array(self.arm.root_link.pose.raw_pose)[0].tolist(),
            'target_world':target_world.tolist(),'ik_none':self.ik_none,
            'initial_qpos':before[0].tolist(),'target_qpos':target_q[0].tolist(),
            'joint_limits':limits.tolist(),'fk_target_world':self.fk(target_q),'joint_linear_path':path,
            'arm_joint_indices':indices.tolist(),
            'minimum_target_joint_margin':float(np.min(np.minimum(target_q[0]-limits[:,0],limits[:,1]-target_q[0]))),
            'minimum_target_arm_margin':float(np.min(np.minimum(target_q[0,indices]-limits[indices,0],
                                                               limits[indices,1]-target_q[0,indices])))}

    def before(self):
        self.original_before(); self.rows.append(self.sample('before_physics'))

    def __enter__(self):
        self.arm.set_action=self.set; self.arm.before_simulation_step=self.before
        self.arm.kinematics.compute_ik=self.ik
        return self

    def __exit__(self,*_):
        self.arm.set_action=self.original_set; self.arm.before_simulation_step=self.original_before
        self.arm.kinematics.compute_ik=self.original_ik


def write_trace(root,name,value):
    path=root/'traces'/f'{name}.json.gz'
    with gzip.open(path,'wt') as f: json.dump(json_value(value),f,allow_nan=False)
    return path.relative_to(root).as_posix()


def execute(root):
    root=Path(root); manifest=read(root/'manifest.json'); p=manifest['protocol']; validate(p)
    if (root/'attempts.jsonl').exists(): raise FileExistsError('Preserve this one-shot diagnostic batch')
    for path,expected in manifest['input_sha256'].items():
        if sha(path)!=expected: raise ValueError(f'Input changed: {path}')
    source=Path(p['source'])
    states={s['id']:s for s in (json.loads(x) for x in (source/'states.jsonl').read_text().splitlines())}
    records=[json.loads(x) for x in (source/'records.jsonl').read_text().splitlines()]
    runner=v202.Runner(read('configs/v2_near_target_pilot.json')); total=0; attempts=0; results=[]
    started=time.perf_counter()
    def consume():
        nonlocal total
        if total>=p['maximum_total_controls']: raise ValueError('Diagnostic control cap')
        total+=1
    try:
        arm=runner.env.unwrapped.agent.controller.controllers['arm']
        from mani_skill.agents.controllers import pd_ee_pose, pd_joint_pos, base_controller
        from mani_skill.agents.controllers.utils import kinematics
        library={inspect.getsourcefile(m):sha(inspect.getsourcefile(m)) for m in (pd_ee_pose,pd_joint_pos,base_controller,kinematics)}
        (root/'library').mkdir()
        for path in library:
            (root/'library'/Path(path).name).write_text(Path(path).read_text())
        write_json(root/'controller.json',{'config':config_value(asdict(arm.config)),
            'contract':runner.contract,'library_sha256':library,'control_hz':arm.control_freq,
            'physics_steps_per_control':arm._sim_steps})
        for sid in p['states']:
            case=states[sid]; saved=snapshot.load(source/case['state'])
            runner.restore(saved,case)
            original=next(r for r in records if r['state_id']==sid and r['method']=='near_then_fixed' and not r['repeat_of'])
            with gzip.open(source/original['episode'],'rt') as f: original_rows=json.load(f)['controls']
            for _ in range(p['boundary_option_controls']): consume(); runner.tick('near_then_fixed')
            assert runner.rows==original_rows[:runner.step], 'Reconstructed alignment differs'
            assert runner.executor.active['stage']=='lower' and runner.executor.active['stage_controls']==0
            boundary=runner.capture(); snapshot.save(root/'boundaries'/f'{sid}.pt',boundary)
            write_json(root/'boundaries'/f'{sid}.json',{'step':runner.step,'replayed_controls':24,
                'source_trace_exact':True,'captured_hashes':v202.hashes(boundary)})
            # Warm reproduction uses the unmodified frozen option and telemetry only.
            with Telemetry(runner) as telemetry:
                consume(); runner.tick('near_then_fixed')
                assert runner.rows==original_rows[:runner.step], 'Instrumented original differs'
                warm={'command':telemetry.command,'physics':telemetry.rows,
                    'post':telemetry.sample('post_control'),'row':runner.rows[-1]}
            warm_path=write_trace(root,f'{sid}--warm-original',warm)
            append(root/'reproductions.jsonl',{'state_id':sid,'warm_trace':warm_path,'exact_original_trace':True})
            starts=None; originals={}
            for magnitude,repeat in [(m,False) for m in p['magnitudes']]+[(m,True) for m in p['repeat_magnitudes']]:
                attempts+=1; job=f'{sid}--{magnitude:g}'+('--repeat' if repeat else '')
                append(root/'attempts.jsonl',{'attempt':attempts,'job':job,'magnitude':magnitude})
                runner.restore(boundary,case); actual=runner.capture(); components=v202.hashes(actual)
                drift=v202.previous.max_difference(actual['snapshot']['physical_state'],boundary['snapshot']['physical_state'])
                assert drift<=1e-6
                if starts is not None: assert components==starts
                starts=components
                trace=[]; stop='fixed_diagnostic_horizon'
                for index in range(p['maximum_probe_controls']):
                    command=np.array([0.,0.,magnitude if index==0 else 0.,-1.],dtype=np.float32)
                    assert np.linalg.norm(command[:3])<=.5
                    runner.prepare(); before=array(runner.env.unwrapped.agent.tcp.pose.p)[0]
                    # No new option: apply only this disposable diagnostic pulse.
                    with Telemetry(runner) as telemetry:
                        consume()
                        following,_,term,trunc,info=runner.env.step(command)
                        runner.experiment.after_step(following,command,info,runner.step,bool(trunc))
                        option_result=runner.executor.after_step(following,runner.step,bool(term or trunc))
                        post=telemetry.sample('post_control')
                        after=np.asarray(post['tcp'])
                        observation_tcp=geometry(following)['tcp']
                        assert np.max(abs(observation_tcp-after))<=1e-6
                        trace.append({'step':runner.step,'action':command.tolist(),'observation_before':json_value(runner.observation),
                            'observation_after':json_value(following),'command':telemetry.command,
                            'physics':telemetry.rows,'post':post,'option_result':json_value(option_result),
                            'native_info':json_value(info),'measurements':motion(before,after,telemetry.command['target_world'])})
                    runner.step+=1; runner.observation=following; runner.pending=None
                    if option_result or term or trunc or runner.step>=200:
                        stop=option_result['reason'] if option_result else 'native_end'; break
                path=write_trace(root,job,trace)
                trace_hash=digest(trace)
                if repeat: assert trace_hash==originals[magnitude], 'Diagnostic repeat differs'
                else: originals[magnitude]=trace_hash
                result={'job':job,'state_id':sid,'magnitude':magnitude,'repeat':repeat,
                    'controls':len(trace),'stop':stop,'trace':path,'trace_sha256':trace_hash,
                    'pairing':components,'physical_restore_max_difference':drift,
                    'first_control':trace[0]['measurements'],
                    'final_column_error':float(np.linalg.norm(np.asarray(trace[-1]['post']['tcp'])[:2]-boundary['snapshot']['policy_state']['executor']['active']['column_xy']))}
                append(root/'records.jsonl',result); results.append(result)
                print(json.dumps({k:result[k] for k in ('job','controls','stop','first_control')}),flush=True)
        write_json(root/'run.json',{'status':'complete','attempts':attempts,'actual_controls':total,
            'runner_seconds':time.perf_counter()-started,'maximum_controls':p['maximum_total_controls']})
    except Exception as error:
        append(root/'errors.jsonl',{'type':type(error).__name__,'message':str(error),'controls':total,'attempts':attempts})
        write_json(root/'run.json',{'status':'failed','actual_controls':total,'attempts':attempts,'error':str(error)})
        raise
    finally: runner.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('command',choices=('freeze','run'))
    parser.add_argument('--config',default='configs/v2_tracking_diagnosis.json')
    parser.add_argument('--root',default='experiments/v2/tracking-diagnosis-03')
    args=parser.parse_args(); torch.set_num_threads(1)
    if args.command=='freeze': freeze(args.config)
    else: execute(args.root)
