"""Development-only paired passive M6 runtime and restored state check."""

import json
from pathlib import Path
import uuid
import numpy as np
import torch
from failguard.bc import policy_from_checkpoint
from failguard.config import EpisodeConfig
from failguard.demonstrations import file_hash
from failguard.detector_runtime import load_detector
from failguard.disturbances import DisturbanceConfig, DisturbanceExperiment
from failguard.runtime import run_episode, write_json


if __name__=='__main__':
    torch.set_num_threads(1)
    output=Path('experiments/detection')/f'm6-physics-{uuid.uuid4().hex[:10]}'
    output.mkdir(parents=True,exist_ok=False)
    checkpoint='data/checkpoints/stackcube-bc-v1/policy.pt'
    saved=torch.load(checkpoint,map_location='cpu',weights_only=False)
    metadata={'checkpoint_sha256':file_hash(checkpoint),'contract_id':saved['settings']['contract']['id']}
    adapter=load_detector('configs/detector_v1.json')
    reports=[]
    for seed,family in ((40000,'none'),(40016,'grasp_disruption')):
        runs=[]
        for enabled in (False,True):
            experiment=DisturbanceExperiment(DisturbanceConfig(family=family,severity='medium',seed=seed))
            config=EpisodeConfig(task='StackCube-v1',controller='pd_ee_delta_pos',seed=seed,output_dir=str(output/'runs'))
            directory,summary=run_episode(config,policy_from_checkpoint(saved),metadata,experiment,adapter if enabled else None)
            runs.append([json.loads(line) for line in (directory/'steps.jsonl').read_text().splitlines()])
        assert len(runs[0])==len(runs[1])
        for left,right in zip(*runs):
            for key in ('observation','base_action','executed_action','next_observation','reward','terminated','truncated','failure_event','disturbance_event','task_success'):
                assert left[key]==right[key]
        adapter.reset()
        for t,row in enumerate(runs[1]):
            expected=adapter.observe(np.asarray(row['observation']).reshape(-1),row['base_action'],t)
            assert all(row[k]==v for k,v in expected.items())
            if t==22: state=adapter.get_state()
        adapter.set_state(state)
        for t,row in enumerate(runs[1][23:],23):
            expected=adapter.observe(np.asarray(row['observation']).reshape(-1),row['base_action'],t)
            assert all(row[k]==v for k,v in expected.items())
        reports.append({'seed':seed,'family':family,'controls':len(runs[1]),'passive_identical':True,'offline_online_exact':True,'restored_detector_state_exact':True})
    write_json(Path('experiments/results/milestone6-physics.json'),{'status':'passed','cases':reports})
    print(json.dumps(reports))
