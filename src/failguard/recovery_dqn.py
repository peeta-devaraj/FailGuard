"""Masked duration-aware Double DQN and replay. CPU deterministic inference."""

from copy import deepcopy
import numpy as np
import torch
from torch import nn


class QNetwork(nn.Module):
    def __init__(self):
        super().__init__()
        self.layers=nn.Sequential(nn.Linear(72,64),nn.ReLU(),nn.Linear(64,64),nn.ReLU(),nn.Linear(64,4))

    def forward(self,x): return self.layers(x)


def masked_action(q, mask):
    if not mask.any(): raise ValueError('No valid actions in a live state')
    return int(np.argmax(np.where(mask,q,-np.inf)))


def double_targets(online, target, rewards, durations, done, next_states, next_masks, gamma=.98):
    if torch.any((~done)&(~next_masks.any(1))): raise ValueError('Nonterminal transition lacks valid next action')
    result=rewards.clone()
    live=~done
    with torch.no_grad():
        if live.any():
            selected=online(next_states[live]).masked_fill(~next_masks[live],-torch.inf).argmax(1)
            bootstrap=target(next_states[live]).gather(1,selected[:,None]).squeeze(1)
            result[live]+=gamma**(durations[live]/10)*bootstrap
    return result


class ReplayBuffer:
    def __init__(self,capacity=20000): self.capacity=capacity; self.rows=[]; self.position=0

    def add(self,row):
        if (row['state'].shape!=(72,) or row['next_state'].shape!=(72,) or row['mask'].shape!=(4,)
            or not row['mask'][row['action']] or not 1<=row['duration']<=200
            or not np.isfinite(row['reward']) or not np.isfinite(row['state']).all()
            or not np.isfinite(row['next_state']).all() or (not row['done'] and not row['next_mask'].any())):
            raise ValueError('Invalid replay transition')
        if len(self.rows)<self.capacity: self.rows.append(deepcopy(row))
        else: self.rows[self.position]=deepcopy(row)
        self.position=(self.position+1)%self.capacity

    def sample(self,count,rng): return [self.rows[i] for i in rng.integers(len(self.rows),size=count)]


class DQN:
    def __init__(self,settings,seed):
        torch.manual_seed(seed)
        self.settings=settings; self.online=QNetwork(); self.target=deepcopy(self.online).eval()
        self.optimizer=torch.optim.Adam(self.online.parameters(),lr=settings['learning_rate'])
        self.replay=ReplayBuffer(settings['replay_capacity']); self.rng=np.random.default_rng(seed)
        self.updates=0; self.decisions=0

    def act(self,state,mask,explore=False):
        epsilon=max(self.settings['epsilon_end'],self.settings['epsilon_start']-
            self.decisions/self.settings['epsilon_decay_decisions']*(self.settings['epsilon_start']-self.settings['epsilon_end'])) if explore else 0.
        if not mask.any(): raise ValueError('No valid selector action')
        if explore: self.decisions+=1
        if explore and self.rng.random()<epsilon: return int(self.rng.choice(np.flatnonzero(mask)))
        with torch.inference_mode(): q=self.online(torch.tensor(state)).numpy()
        return masked_action(q,mask)

    def update(self):
        rows=self.replay.sample(self.settings['batch_size'],self.rng)
        stack=lambda key: torch.as_tensor(np.stack([r[key] for r in rows]))
        states=stack('state').float(); actions=stack('action').long()
        targets=double_targets(self.online,self.target,stack('reward').float(),stack('duration').float(),
            stack('done').bool(),stack('next_state').float(),stack('next_mask').bool(),self.settings['gamma_per_10_controls'])
        q=self.online(states).gather(1,actions[:,None]).squeeze(1)
        loss=nn.functional.smooth_l1_loss(q,targets)
        self.optimizer.zero_grad(); loss.backward(); norm=nn.utils.clip_grad_norm_(self.online.parameters(),10,error_if_nonfinite=True)
        self.optimizer.step(); self.updates+=1
        if self.updates%self.settings['target_update_interval']==0: self.target.load_state_dict(self.online.state_dict())
        return {'update':self.updates,'loss':float(loss),'mean_q':float(q.mean()),'mean_target':float(targets.mean()),'gradient_norm':float(norm)}

    def state_dict(self):
        return deepcopy({'online':self.online.state_dict(),'target':self.target.state_dict(),
            'optimizer':self.optimizer.state_dict(),'replay':self.replay,'rng':self.rng.bit_generator.state,
            'updates':self.updates,'decisions':self.decisions,'torch_rng':torch.get_rng_state()})

    def load_state_dict(self,state):
        self.online.load_state_dict(state['online']); self.target.load_state_dict(state['target'])
        self.optimizer.load_state_dict(state['optimizer']); self.replay=deepcopy(state['replay'])
        self.rng.bit_generator.state=deepcopy(state['rng']); self.updates=state['updates']; self.decisions=state['decisions']
        torch.set_rng_state(state['torch_rng'])
