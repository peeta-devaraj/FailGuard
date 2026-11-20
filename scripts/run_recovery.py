"""Run one declared M7 development scenario with a nonlearning baseline."""

import argparse
import json
from pathlib import Path
import torch
from failguard.recovery_runtime import run_recovery


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--config',default='configs/recovery_v1.json')
    p.add_argument('--seed',type=int,required=True)
    p.add_argument('--family',choices=('source_impulse','grasp_disruption'),required=True)
    p.add_argument('--method',choices=('no_recovery','fixed_retry','random_valid'),required=True)
    p.add_argument('--output',required=True); p.add_argument('--render',action='store_true')
    args=p.parse_args(); torch.set_num_threads(1)
    result=run_recovery(json.loads(Path(args.config).read_text()),args.seed,args.family,args.method,
                        'detector',args.output,render=args.render)
    print(json.dumps({k:result[k] for k in ('success','steps','interventions','aborted')}))
