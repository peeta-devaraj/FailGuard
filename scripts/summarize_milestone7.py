"""Assemble M7 completion evidence without fitting or selecting policies."""

import argparse
import json
from pathlib import Path
from failguard.demonstrations import file_hash
from failguard.monitors import load_monitor
from failguard.runtime import write_json


def run(receipt):
    read=lambda p:json.loads(Path(p).read_text())
    pointer=read('configs/recovery_pilot_v1.json'); pilot=read(pointer['pilot'])
    verification=read(receipt); recomputed=read('experiments/results/milestone7-recomputed.json')
    videos=read(pointer['recordings'])
    assert verification['status']=='passed' and verification['recovery_physics']==verification['recovery_artifacts']=='passed'
    assert recomputed['status']=='passed' and recomputed['episodes']==36
    assert len(videos['recordings'])==5 and all(v['trace_exact'] for v in videos['recordings'])
    old=read('experiments/results/milestone6.json')
    preserved={p:file_hash(p)==sha for p,sha in old['source_sha256'].items()}
    assert all(preserved.values())
    m5=read('experiments/results/milestone5.json')
    frozen={p:file_hash(p)==sha for p,sha in m5['source_sha256'].items()
            if p.startswith('src/') and p!='src/failguard/cli.py' or p.startswith('configs/')}
    assert all(frozen.values())
    bundle=read('experiments/detection/m6-v1-calibration/detector.json')
    assert load_monitor('configs/monitors_v1.json').identity==bundle['monitor_identity']
    result={'status':'implemented_and_verified','scope':'M7 FG-036 through FG-040; no M8 learning',
        'completed_m6_gate':read('experiments/results/milestone6-gate-completed.json'),
        'pilot':pilot,'recordings':videos,'verification':verification,
        'recomputed':recomputed,'physics':read('experiments/results/milestone7-physics.json'),
        'preserved_m6_sources':preserved,'preserved_m5_sources_and_configs':frozen,
        'preservation':read('experiments/results/milestone7-preservation.json'),
        'source_sha256':{str(p).replace('\\','/'):file_hash(p) for pattern in ('src/failguard/recovery*.py',
            'scripts/*recovery.py','scripts/summarize_milestone7.py','tests/test_recovery.py','configs/recovery*.json','scripts/verify.ps1') for p in Path('.').glob(pattern)},
        'limitations':['Three development seeds, two medium disturbance families, six matched scenarios and one random selector seed',
            'Controlled confirmed-failure triggers are oracle-assisted and kept separate from detector-triggered runs',
            'No held-out recovery efficacy, no general collision-free guarantee, no arbitrary pose or obstacle coverage',
            'M6 core false-alarm limitation remains; post-intervention detector histories are shifted',
            'A completed realignment can still end in task failure; an incomplete regrasp can be followed by policy success',
            'Abort is terminal hold control, not a physical rescue attempt; all controls still consume the shared budget',
            'Exploratory v1 is superseded by final v2 after an accounting correction; no frozen model/data were changed']}
    write_json(Path('experiments/results/milestone7.json'),result)
    print(json.dumps({'status':result['status'],'tests':verification['tests'],'pilot':pilot['aggregate']}))


if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--verification',required=True); run(p.parse_args().verification)
