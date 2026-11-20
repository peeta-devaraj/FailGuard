"""Finite-horizon recovery SMDP around the frozen detector and M7 executor."""

import json
import time
from pathlib import Path
import numpy as np
import torch
from .bc import policy_from_checkpoint
from .config import EpisodeConfig
from .detector_runtime import load_detector
from .disturbances import DisturbanceConfig, DisturbanceExperiment
from .monitors import content_identity
from .recovery import RecoveryExecutor, RecoverySession
from .rollout_dataset import PHASES, physical_digest
from .simulation import make_env, environment_contract, seed_everything, json_value

ACTIONS = ('continue', 'abort', 'realign', 'regrasp')
OBSERVATION_SIZE = 72


def reward_components(settings, success, ended, aborted, physical_start):
    return {'time':-settings['time_cost'],
            'intervention':-settings['intervention_cost'] if physical_start else 0.,
            'terminal':settings['terminal_success'] if success and ended else settings['terminal_failure'] if ended else 0.,
            'abort':-settings['abort_penalty'] if aborted else 0.}


def selector_features(observation, base, scores, statistics, step, interventions, previous_action, completed, cooldown):
    raw=np.r_[np.asarray(observation).reshape(-1),base].astype(np.float32)
    normalized=np.clip((raw-np.asarray(statistics['feature_mean']))/np.asarray(statistics['feature_std']),-10,10)
    names=('ensemble_score','volatility_score','failure_classifier_score')
    risks=[0. if scores['detector_scores'][s] is None else np.log1p(max(0.,scores['detector_scores'][s])) for s in names]
    valid=[float(scores[s] is not None) for s in names]
    phase=[float(scores['monitor_phase']==p) for p in PHASES]
    previous=[float(previous_action==a) for a in ACTIONS]
    result=np.asarray([*normalized,*risks,*valid,*phase,(200-step)/200,interventions/2,
                       *previous,float(completed),min(1.,max(0,cooldown-step)/20)],dtype=np.float32)
    if result.shape!=(72,) or not np.isfinite(result).all(): raise ValueError('Invalid causal selector features')
    return result


class RecoveryMDP:
    def __init__(self, settings):
        self.settings=settings
        if settings['abort_penalty'] <= 200*settings['time_cost']+2*settings['intervention_cost']:
            raise ValueError('Abort penalty must exceed all avoidable remaining costs')
        train=set(settings['train_environment_seeds']); dev=set(settings['development_environment_seeds'])
        if train & dev: raise ValueError('Recovery training and development seeds overlap')
        self.recovery_config=json.loads(Path('configs/recovery_v1.json').read_text())
        self.saved=torch.load('data/checkpoints/stackcube-bc-v1/policy.pt',map_location='cpu',weights_only=False)
        self.policy=policy_from_checkpoint(self.saved)
        self.detector=load_detector('configs/detector_v1.json')
        self.executor=RecoveryExecutor(self.recovery_config)
        self.session=RecoverySession(self.policy,self.executor)
        self.env=make_env(EpisodeConfig(task='StackCube-v1',controller='pd_ee_delta_pos'))
        contract=environment_contract(self.env,EpisodeConfig(task='StackCube-v1',controller='pd_ee_delta_pos'))
        if contract['id']!=self.saved['settings']['contract']['id']: raise ValueError('Frozen controller contract changed')
        self.identity=content_identity({'settings':settings,'detector':self.detector.identity,'recovery':self.executor.identity})

    def reset(self, seed, family, partition):
        allowed=self.settings['train_environment_seeds'] if partition=='train' else self.settings['development_environment_seeds'] if partition=='development' else []
        if seed not in allowed or family not in self.settings['families']: raise ValueError('Scenario outside declared RL split')
        seed_everything(0)
        self.policy.reset(); self.detector.reset(); self.executor.reset()
        self.observation,_=self.env.reset(seed=seed,options={'reconfigure':True})
        self.experiment=DisturbanceExperiment(DisturbanceConfig(family=family,severity=self.settings['severity'],seed=seed))
        self.experiment.reset(self.observation)
        self.initial_hash=physical_digest(self.env.unwrapped.get_state_dict())
        self.seed,self.family,self.partition=seed,family,partition
        self.step_index=0; self.done=False; self.success=False; self.truncated=False
        self.pending=None; self.rows=[]; self.undiscounted_return=0.; self.previous_action=None; self.completed=False
        self.physics_seconds=0.; self.decisions=0; self.trigger_step=None
        while not self.done:
            self._prepare()
            if self.pending[1]['alert_active']:
                self.trigger_step=self.step_index
                break
            self._advance()
        self.prefix_controls=self.step_index
        return self.state()

    def _prepare(self):
        if self.pending is None:
            with torch.inference_mode(): base=self.policy.act(self.observation).numpy()[0]
            self.pending=(base,self.detector.observe(self.observation,base,self.step_index))

    def state(self):
        if self.done: return np.zeros(72,dtype=np.float32),np.zeros(4,dtype=bool)
        self._prepare(); base,scores=self.pending
        features=selector_features(self.observation,base,scores,self.detector.monitor.statistics,self.step_index,
            self.executor.interventions,self.previous_action,self.completed,self.detector.states['combined'].next_allowed)
        eligible=self.executor.eligibility(self.observation,self.step_index)
        mask=np.array([eligible[a]['eligible'] for a in ACTIONS],dtype=bool)
        return features,mask

    def _advance(self):
        self._prepare(); base,scores=self.pending
        active=self.executor.active
        physical_start=active is not None and active['name'] in ('realign','regrasp') and active['duration']==0
        selected=self.executor.command(self.observation,base,self.step_index)
        executed,disturbance=self.experiment.before_step(self.env,self.observation,selected,self.step_index)
        tick=time.perf_counter()
        following,_,term,trunc,info=self.env.step(executed)
        self.physics_seconds+=time.perf_counter()-tick
        self.success=bool(info['success']); self.truncated=bool(trunc)
        self.experiment.after_step(following,selected,info,self.step_index,self.truncated)
        result=self.executor.after_step(following,self.step_index,bool(term or trunc))
        if result and result['return_to_policy']: self.policy.reset()
        self.done=bool(term or trunc) or self.executor.aborted or self.step_index+1>=200
        components=reward_components(self.settings,self.success,self.done,self.executor.aborted,physical_start)
        reward=sum(components.values()); self.undiscounted_return+=reward
        self.rows.append(json_value({'step':self.step_index,'observation':self.observation,'base_action':base,
            'selected_action':selected,'executed_action':executed,'next_observation':following,
            'scores':scores,'reward_components':components,'reward':reward,'success':self.success,
            'terminated':bool(term),'truncated':self.truncated,'aborted':self.executor.aborted,
            'interventions':self.executor.interventions,'primitive_result':result,'disturbance_event':disturbance}))
        self.observation=following; self.pending=None; self.step_index+=1
        return reward

    def step(self, action):
        state,mask=self.state()
        if self.done or type(action) not in (int,np.int64,np.int32) or not 0<=action<4 or not mask[action]:
            raise ValueError('Invalid or terminal selector action')
        start=self.step_index; name=ACTIONS[action]
        self.executor.start(name,self.observation,start,'detector_smdp')
        total=0.; duration=0
        while not self.done:
            r=self._advance(); total+=self.settings['gamma_per_10_controls']**(duration/10)*r; duration+=1
            if self.executor.active is None: break
        self.previous_action=name
        self.completed=bool(self.executor.completed[-1]['primitive_completed'])
        self.decisions+=1
        next_state,next_mask=self.state()
        return {'state':state,'mask':mask,'action':int(action),'reward':total,'duration':duration,
                'next_state':next_state,'next_mask':next_mask,'done':self.done,'truncated':self.truncated,
                'start_step':start,'end_step':self.step_index}

    def summary(self):
        return {'seed':self.seed,'family':self.family,'partition':self.partition,'success':self.success,
            'controls':self.step_index,'prefix_controls':self.prefix_controls,'decisions':self.decisions,
            'interventions':self.executor.interventions,'aborted':self.executor.aborted,'truncated':self.truncated,
            'return':self.undiscounted_return,'physics_seconds':self.physics_seconds,'initial_physical_sha256':self.initial_hash,
            'trigger_step':self.trigger_step,'primitive_outcomes':self.executor.completed}

    def close(self): self.env.close()
