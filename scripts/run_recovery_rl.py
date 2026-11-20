"""Run a frozen selector on a declared M8 development scenario."""

import argparse
import json
from pathlib import Path
import torch
from failguard.recovery_mdp import RecoveryMDP
from failguard.recovery_selector import load_selector
from failguard.runtime import write_json


if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--seed',type=int,required=True)
    p.add_argument('--family',choices=('grasp_disruption','source_impulse'),required=True); p.add_argument('--output',required=True)
    args=p.parse_args(); torch.set_num_threads(1)
    output=Path(args.output); output.mkdir(parents=True,exist_ok=False)
    selector=load_selector(); env=RecoveryMDP(json.loads(Path('configs/recovery_rl_v1.json').read_text()))
    try:
        state,mask=env.reset(args.seed,args.family,'development'); transitions=[]
        while not env.done:
            row=env.step(selector.act(state,mask)); transitions.append(row); state,mask=row['next_state'],row['next_mask']
        write_json(output/'episode.json',{'summary':env.summary(),'transitions':transitions,'controls':env.rows})
        print(json.dumps(env.summary()))
    finally: env.close()
