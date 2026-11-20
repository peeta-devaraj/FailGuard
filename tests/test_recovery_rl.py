import json
from pathlib import Path
import numpy as np
import pytest
import torch
from torch import nn
from failguard.recovery_dqn import DQN,ReplayBuffer,double_targets,masked_action
from failguard.recovery_mdp import reward_components,selector_features


def settings(): return json.loads(Path('configs/recovery_rl_v1.json').read_text())


def row(done=False,duration=16):
    return {'state':np.ones(72,dtype=np.float32),'mask':np.array([True,False,True,False]),'action':2,
            'reward':.2,'duration':duration,'next_state':np.zeros(72,dtype=np.float32),
            'next_mask':np.zeros(4,dtype=bool) if done else np.array([True,False,True,False]),'done':done}


def test_masks_apply_to_exploration_inference_and_targets():
    a=DQN(settings(),0); mask=np.array([True,False,False,False]); s=np.zeros(72,dtype=np.float32)
    assert all(a.act(s,mask,True)==0 for _ in range(100))
    assert masked_action(np.array([1,999,5,4]),mask)==0
    with pytest.raises(ValueError): a.act(s,np.zeros(4,dtype=bool))
    class Fixed(nn.Module):
        def __init__(self,v): super().__init__(); self.v=torch.tensor(v,dtype=torch.float32)
        def forward(self,x): return self.v.expand(len(x),-1)
    result=double_targets(Fixed([1,999,3,2]),Fixed([4,999,8,1]),torch.tensor([.2,.2]),
        torch.tensor([10.,58.]),torch.tensor([False,True]),torch.zeros(2,72),torch.tensor([[1,0,1,0],[0,0,0,0]],dtype=torch.bool))
    torch.testing.assert_close(result,torch.tensor([.2+.98*8,.2]))
    result=double_targets(Fixed([1,999,3,2]),Fixed([4,999,8,1]),torch.tensor([.2]),torch.tensor([58.]),
                         torch.tensor([False]),torch.zeros(1,72),torch.tensor([[1,0,1,0]],dtype=torch.bool))
    assert float(result)==pytest.approx(.2+.98**5.8*8)


def test_abort_is_worse_than_avoiding_all_possible_costs_and_reward_has_no_progress_bonus():
    c=settings()
    abort=sum(reward_components(c,False,True,True,False).values())
    worst=-1-200*c['time_cost']-2*c['intervention_cost']
    assert abort<worst
    assert reward_components(c,False,False,False,False)=={'time':-.001,'intervention':0.,'terminal':0.,'abort':0.}
    assert sum(reward_components(c,True,True,False,True).values())==pytest.approx(.949)


def test_replay_is_independent_and_rejects_invalid_transitions():
    b=ReplayBuffer(2); r=row(); b.add(r); r['state'][0]=999
    assert b.rows[0]['state'][0]==1
    b.add(row(True,200)); b.add(row(False,10)); assert len(b.rows)==2
    r=row(); r['action']=1
    with pytest.raises(ValueError): b.add(r)
    r=row(); r['duration']=0
    with pytest.raises(ValueError): b.add(r)


def test_td_updates_change_parameters_and_checkpoint_restores_next_update(tmp_path):
    torch.set_num_threads(1); a=DQN(settings(),2)
    for i in range(32): a.replay.add(row(i%2==0,10+i))
    before={k:v.clone() for k,v in a.online.state_dict().items()}
    a.update(); assert any(not torch.equal(before[k],v) for k,v in a.online.state_dict().items())
    torch.save(a.state_dict(),tmp_path/'state.pt')
    expected=a.update(); weights={k:v.clone() for k,v in a.online.state_dict().items()}
    b=DQN(settings(),7); b.load_state_dict(torch.load(tmp_path/'state.pt',weights_only=False))
    assert b.update()==expected
    assert all(torch.equal(v,b.online.state_dict()[k]) for k,v in weights.items())


def test_selector_features_are_causal_and_do_not_accept_evaluator_fields():
    stats={'feature_mean':[0]*52,'feature_std':[1]*52}
    scores={'detector_scores':dict(zip(('ensemble_score','volatility_score','failure_classifier_score'),[1,2,3])),
            'ensemble_score':1,'volatility_score':2,'failure_classifier_score':3,'monitor_phase':'grasp'}
    a=selector_features(np.zeros(48),np.zeros(4),scores,stats,50,1,'continue',False,60)
    scores.update(success=True,physical_failure=True,future_label=1,reward=99)
    b=selector_features(np.zeros(48),np.zeros(4),scores,stats,50,1,'continue',False,60)
    np.testing.assert_array_equal(a,b); assert len(a)==72


def tiny_mdp(end_at=200):
    from types import SimpleNamespace
    from failguard.recovery_mdp import RecoveryMDP
    from failguard.recovery import RecoveryExecutor,RecoverySession
    class Policy:
        resets=0
        def reset(self): self.resets+=1
        def act(self,o): return torch.zeros(1,4)
    class Detector:
        def __init__(self):
            self.monitor=SimpleNamespace(statistics={'feature_mean':[0]*52,'feature_std':[1]*52})
            self.states={'combined':SimpleNamespace(next_allowed=0)}
        def reset(self): pass
        def observe(self,o,a,t):
            return {'alert_active':True,'detector_scores':{s:1 for s in ('ensemble_score','volatility_score','failure_classifier_score')},
                    'ensemble_score':1,'volatility_score':1,'failure_classifier_score':1,'monitor_phase':'grasp'}
    class World:
        def __init__(self): self.unwrapped=self
        def reset(self,**kwargs):
            self.t=0; self.o=torch.zeros(1,48); self.o[0,7:9]=.04
            self.o[0,18:21]=torch.tensor([0,0,.04]); self.o[0,25:28]=torch.tensor([0,0,.02]); self.o[0,32:35]=torch.tensor([.15,.15,.02])
            return self.o.clone(),{}
        def get_state_dict(self): return {'position':self.o.numpy()}
        def step(self,a):
            self.t+=1; self.o[0,18:21]+=torch.tensor(a[:3])*.1
            success=self.t>=end_at and end_at<200
            return self.o.clone(),0,success,self.t>=200,{'success':success}
    m=RecoveryMDP.__new__(RecoveryMDP); m.settings=settings(); m.policy=Policy(); m.detector=Detector()
    m.recovery_config=json.loads(Path('configs/recovery_v1.json').read_text()); m.executor=RecoveryExecutor(m.recovery_config)
    m.session=RecoverySession(m.policy,m.executor); m.env=World()
    return m


def test_smdp_success_duration_discount_and_terminal_state():
    m=tiny_mdp(15); state,mask=m.reset(40000,'grasp_disruption','train')
    first=m.step(0); final=m.step(0)
    assert first['duration']==10 and not first['done']
    assert final['duration']==5 and final['done'] and not final['next_mask'].any()
    expected=sum(.98**(i/10)*(-.001+(1 if i==4 else 0)) for i in range(5))
    assert final['reward']==pytest.approx(expected)
    assert m.summary()['controls']==15 and m.summary()['interventions']==0
    with pytest.raises(ValueError): m.step(0)


def test_smdp_intervention_cap_queue_reset_abort_and_finite_horizon():
    m=tiny_mdp(); m.reset(40000,'grasp_disruption','train')
    resets=m.policy.resets
    assert m.step(2)['duration']==16
    assert m.policy.resets==resets+1
    m.step(2); assert m.executor.interventions==2
    assert m.state()[1].tolist()==[True,True,False,False]
    abort=m.step(1)
    assert abort['duration']==1 and abort['done'] and abort['reward']==pytest.approx(-1.501)
    assert m.executor.interventions==2
    m=tiny_mdp(); m.reset(40000,'grasp_disruption','train')
    while not m.done: last=m.step(0)
    assert m.step_index==200 and last['truncated'] and last['done'] and not last['next_mask'].any()


def test_frozen_inference_never_chooses_an_invalid_high_q_action():
    from failguard.recovery_selector import FrozenSelector
    network=nn.Linear(72,4)
    with torch.no_grad(): network.weight.zero_(); network.bias.copy_(torch.tensor([0.,99,98,97]))
    policy=FrozenSelector(network)
    assert policy.act(np.zeros(72,dtype=np.float32),[True,False,False,False])==0
    assert not any(p.requires_grad for p in policy.network.parameters())
    with pytest.raises(ValueError): policy.act(np.zeros(72),[False]*4)
