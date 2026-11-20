"""Pinned, deterministic inference interface for the frozen M8 selector."""

import json
from pathlib import Path
import numpy as np
import torch
from .demonstrations import file_hash
from .recovery_dqn import QNetwork,masked_action


class FrozenSelector:
    def __init__(self,network): self.network=network.eval().requires_grad_(False)

    def act(self,state,mask):
        state=np.asarray(state,dtype=np.float32); mask=np.asarray(mask,dtype=bool)
        if state.shape!=(72,) or mask.shape!=(4,) or not np.isfinite(state).all():
            raise ValueError('Invalid selector observation or mask')
        with torch.inference_mode(): q=self.network(torch.tensor(state)).numpy()
        return masked_action(q,mask)


def load_selector(path='configs/recovery_selector_v1.json'):
    pointer=json.loads(Path(path).read_text())
    if not pointer['frozen'] or pointer['selection_partition']!='development': raise ValueError('Selector is not frozen')
    if file_hash(pointer['checkpoint'])!=pointer['sha256'] or file_hash(pointer['settings'])!=pointer['settings_sha256']:
        raise ValueError('Frozen selector/settings changed')
    saved=torch.load(pointer['checkpoint'],map_location='cpu',weights_only=False)
    if saved['identity']['settings']!=json.loads(Path(pointer['settings']).read_text()): raise ValueError('Selector settings differ')
    for p,sha in saved['identity']['provenance']['sha256'].items():
        if file_hash(p)!=sha: raise ValueError('Selector training contract changed')
    network=QNetwork(); network.load_state_dict(saved['agent']['online'])
    return FrozenSelector(network)
