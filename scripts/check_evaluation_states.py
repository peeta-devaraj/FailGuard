"""Audit every saved M9 initial/phase snapshot by two real cold restorations."""
import argparse
import json
from pathlib import Path
import numpy as np
import torch
from failguard import snapshot
from failguard.evaluation import read_json
from failguard.evaluation_runtime import EvaluationRunner, verify_frozen
from failguard.rollout_dataset import physical_digest
from failguard.runtime import write_json


def max_difference(a,b):
    if isinstance(a,dict):
        assert a.keys()==b.keys()
        return max((max_difference(a[k],b[k]) for k in a),default=0.)
    return float(np.max(abs(np.asarray(a)-np.asarray(b))))


def check(root):
    root=Path(root); manifest=read_json(root/'manifest.json'); verify_frozen(manifest,root)
    cases={c['id']:c for c in manifest['cases']}; runner=EvaluationRunner(manifest['settings']); records=[]
    try:
        for path in sorted((root/'states').glob('*.pt')):
            case_id=path.stem.rsplit('-',1)[0]; state=snapshot.load(path); hashes=[]; drifts=[]
            for _ in range(2):
                runner.restore(state,cases[case_id]); actual=runner.env.unwrapped.get_state_dict()
                hashes.append(physical_digest(actual)); drifts.append(max_difference(actual,state['snapshot']['physical_state']))
            assert hashes[0]==hashes[1],f'Cold restorations differ: {path}'
            assert max(drifts)<=1e-6,f'Physical restore drift exceeds declared tolerance: {path}'
            records.append({'state':path.as_posix(),'cold_restorations_match_exactly':True,
                'actual_physical_sha256':hashes[0],'snapshot_physical_sha256':physical_digest(state['snapshot']['physical_state']),
                'max_physical_restore_difference':max(drifts),
                'observation_recomputation_difference':runner.restore_observation_delta})
        result={'status':'passed','states':len(records),'real_cold_restorations':len(records)*2,'records':records}
        write_json(root/'state-audit.json',result); print(json.dumps({'status':'passed','states':len(records)}),flush=True)
    finally: runner.close()


if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--root',default='experiments/evaluation/m9-v1')
    a=p.parse_args(); torch.set_num_threads(1); check(a.root)
