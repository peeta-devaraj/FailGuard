"""Record representative task successes and failures, retaining every chosen case."""

import argparse
import json
from pathlib import Path
import imageio.v2 as imageio
import torch
from failguard.recovery_runtime import run_recovery
from failguard.runtime import write_json


if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--pilot',required=True); p.add_argument('--output',required=True)
    args=p.parse_args(); torch.set_num_threads(1)
    pilot=json.loads(Path(args.pilot).read_text())
    config=json.loads((Path(args.pilot).parent/'config.json').read_text())
    output=Path(args.output); output.mkdir(parents=True,exist_ok=False)
    chosen=[]
    for primitive in ('realign','regrasp'):
        for success in (True,False):
            candidates=[r for r in pilot['episodes'] if r['trigger']=='confirmed_failure'
                and r['comparison_method']==primitive and r['interventions']>0 and r['success']==success]
            if candidates: chosen.append(candidates[0])
    # If both primitives succeed in every attempted controlled state, retain failed unprotected controls too.
    failed=[r for r in pilot['episodes'] if not r['success'] and r['interventions']==0]
    if failed: chosen.append(failed[0])
    incomplete=[r for r in pilot['episodes'] if r['trigger']=='confirmed_failure'
                and any(not v['primitive_completed'] for v in r['primitive_outcomes'])]
    if incomplete and incomplete[0] not in chosen: chosen.append(incomplete[0])
    reports=[]
    for i,row in enumerate(chosen):
        result=run_recovery(config,row['seed'],row['family'],row['method'],row['trigger'],output/str(i),
                            row['controlled_action'],render=True)
        original=[json.loads(s) for s in (Path(row['output'])/'steps.jsonl').read_text().splitlines()]
        recorded=[json.loads(s) for s in (output/str(i)/'steps.jsonl').read_text().splitlines()]
        assert len(original)==len(recorded)
        assert all(a['executed_action']==b['executed_action'] and a['next_observation']==b['next_observation'] for a,b in zip(original,recorded))
        reader=imageio.get_reader(output/str(i)/'rollout.mp4')
        frames=sum(1 for _ in reader); reader.close()
        assert frames==result['steps']
        reports.append({'source':row['output'],'recording':str(output/str(i)/'rollout.mp4'),
                        'success':result['success'],'primitive':row['controlled_action'],'frames':frames,'trace_exact':True,
                        'primitive_outcomes':result['primitive_outcomes']})
        print(reports[-1],flush=True)
    write_json(output/'recordings.json',{'selection':'First controlled attempt for each primitive/task outcome when available, first failed unprotected episode, and first incomplete primitive attempt','recordings':reports})
