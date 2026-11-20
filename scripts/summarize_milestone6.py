"""Assemble frozen M6 results and inspect every calibrated combined false alarm."""

import json
from pathlib import Path
from failguard.demonstrations import file_hash
from failguard.detection_evaluation import read_records
from failguard.runtime import write_json


def summarize(verification):
    pointer=json.loads(Path('configs/detector_v1.json').read_text())
    bundle=json.loads(Path(pointer['detector']).read_text())
    report=json.loads((Path(pointer['evaluation'])/'metrics.json').read_text())
    episodes=read_records(Path(pointer['evaluation'])/'scores.jsonl')
    records=read_records(Path(pointer['evaluation'])/'episodes.jsonl')
    cases={(e['dataset'],e['case_id']):e for e in episodes}
    inspection=[]
    for r in records:
        if r['method']!='calibrated' or r['detector']!='combined' or not r['clean_reference'] or not r['alerts']: continue
        e=cases[r['dataset'],r['case_id']]; t=r['alerts'][0]; row=e['scores'][t]
        z={s:row[s]/scale for s,scale in bundle['scales'].items()}
        inspection.append({'dataset':r['dataset'],'case_id':r['case_id'],'environment_seed':r['environment_seed'],
            'first_alert_step':t,'phase':row['monitor_phase'],'normalized_components':z,
            'largest_component':max(z,key=z.get),'within_final_h15':t>=len(e['scores'])-15,
            'supervised_label_valid':bool(e['valid'][t]),'alerts':r['alerts']})
    old=json.loads(Path('experiments/results/milestone5.json').read_text())
    preserved={p:file_hash(p)==old['source_sha256'][p] for p in ('src/failguard/bc.py','src/failguard/monitors.py',
        'src/failguard/failure_model.py','src/failguard/runtime.py','src/failguard/snapshot.py','src/failguard/verification.py',
        'configs/monitor_ensemble_v1.json','configs/monitors_v1.json','configs/failure_model_v1.json')}
    assert all(preserved.values())
    receipt=json.loads(Path(verification).read_text())
    assert receipt['status']=='passed' and receipt['detector_artifacts']==receipt['detector_physics']=='passed'
    result={'status':'implemented_and_verified','scope':'FG-032 through FG-035 only','detector':pointer,
        'calibration':{'validation_episodes':bundle['validation_episodes'],'pool_episodes':bundle['calibration_pool_episodes'],
            'reference_episodes':bundle['reference_episodes'],'scales':bundle['scales'],'thresholds':bundle['thresholds'],
            'reference_exceedance_episodes':{d:sum(v>bundle['thresholds'][d] for v in values)
                for d,values in bundle['calibration_maxima'].items()}},
        'evaluation':report,'verification':receipt,
        'metric_reproduction':json.loads(Path('experiments/results/milestone6-recomputed.json').read_text()),
        'physics':json.loads(Path('experiments/results/milestone6-physics.json').read_text()),
        'false_alarm_inspection':inspection,'m5_sources_and_configs_unchanged':preserved,
        'source_sha256':{str(p).replace('\\','/'):file_hash(p) for pattern in ('src/failguard/detect*.py','scripts/*detect*.py',
            'scripts/calibrate_monitor.py','scripts/summarize_milestone6.py','tests/test_detection.py','configs/detector*.json') for p in Path('.').glob(pattern)},
        'limitations':['Core combined false alarms 5/18 exceed the 5% calibration target; no held-out retuning',
            'Only four nominal and five geometry positive episodes; percentile bootstrap at 4/4 can degenerate to [1,1]',
            'Only one held-out placement case; operational deadline labels do not imply irreversible failure',
            'Lead-time medians exclude misses; full miss counts and timely H15 sensitivity are also reported',
            'First pre-onset alerts beyond H15 are counted only in unrestricted sensitivity, not H15 timely sensitivity',
            'Calibration is success/event-free reference conditioned; evaluation clean references exclude physical failures but may include prior stall events',
            'No claim of exchangeability under geometry shift, probability calibration, recovery benefit, or hard realtime behavior']}
    write_json(Path('experiments/results/milestone6.json'),result)
    print(json.dumps({'status':result['status'],'false_alarm_cases':len(inspection),'tests':receipt['tests']}))


if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(); p.add_argument('--verification',required=True)
    summarize(p.parse_args().verification)
