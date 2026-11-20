"""Recompute M6 operating metrics from saved predictions, without scoring or fitting."""

import json
from pathlib import Path
import numpy as np
from sklearn.metrics import average_precision_score, roc_auc_score
from failguard.demonstrations import file_hash
from failguard.detection_evaluation import read_records
from failguard.monitors import load_monitor, content_identity
from failguard.runtime import write_json


def check():
    import torch
    torch.set_num_threads(1)
    pointer=json.loads(Path('configs/detector_v1.json').read_text())
    assert file_hash(pointer['detector'])==pointer['sha256']
    bundle=json.loads(Path(pointer['detector']).read_text())
    identity=bundle.pop('identity'); assert content_identity(bundle)==identity
    assert load_monitor(bundle['protocol']['monitor_config']).identity==bundle['monitor_identity']
    assert file_hash('configs/detector_protocol_v1.json')==bundle['protocol_sha256']
    directory=Path(pointer['detector']).parent
    calibration=read_records(directory/'calibration.jsonl')
    validation=read_records(directory/'validation.jsonl')
    assert all(e['partition']=='calibration' for e in calibration)
    assert all(e['partition']=='validation' for e in validation)
    for part in ('validation','calibration'):
        assert file_hash(directory/f'{part}.jsonl')==bundle['score_sha256'][part]
    refs=[e for e in calibration if e['reference_eligible']]
    def normalized(e,d):
        if d!='combined': return [None if r[d] is None else r[d]/bundle['scales'][d] for r in e['scores']]
        return [max(r[s]/bundle['scales'][s] for s in bundle['scales'])
                if all(r[s] is not None for s in bundle['scales']) else None for r in e['scores']]
    for d in bundle['thresholds']:
        maxima=[max(v for v in normalized(e,d) if v is not None) for e in refs]
        rank=int(np.ceil((len(refs)+1)*.95))
        assert sorted(maxima)[rank-1]==bundle['thresholds'][d]
        assert sum(v>bundle['thresholds'][d] for v in maxima)<=len(refs)*.05
    test_dir=Path(pointer['evaluation'])
    report=json.loads((test_dir/'metrics.json').read_text())
    assert report['detector_sha256']==pointer['sha256']
    assert file_hash(test_dir/'scores.jsonl')==report['scores_sha256']
    assert file_hash(test_dir/'episodes.jsonl')==report['episode_records_sha256']
    episodes=read_records(test_dir/'scores.jsonl'); records=read_records(test_dir/'episodes.jsonl')
    cases={ (e['dataset'],e['case_id']):e for e in episodes}
    seen={e['environment_seed'] for e in episodes}
    assert not seen & {e['environment_seed'] for e in calibration+validation}
    from failguard.detector_runtime import load_detector
    from failguard.rollout_dataset import iter_causal_episodes
    settings=json.loads(Path(bundle['protocol']['registry']).read_text())
    adapter=load_detector('configs/detector_v1.json')
    episode=next(iter_causal_episodes(settings['datasets']['core_v1'],'test'))
    expected=cases['core_v1',episode['case_id']]
    adapter.reset(); actual=[]
    for t,f in enumerate(episode['features']):
        actual.append(adapter.observe(f[:48],f[48:],t))
    assert all(all(a[s]==b[s] for s in bundle['scales']) for a,b in zip(actual,expected['scores']))
    expected_alerts=next(r['alerts'] for r in records if r['dataset']=='core_v1' and r['case_id']==episode['case_id'] and r['method']=='calibrated' and r['detector']=='combined')
    assert [t for t,r in enumerate(actual) if r['alert_active']]==expected_alerts
    for record in records:
        e=cases[record['dataset'],record['case_id']]
        values=normalized(e,record['detector'])
        threshold=bundle['thresholds'][record['detector']] if record['method']=='calibrated' else 1.
        eligible_after=0; alerts=[]
        for t,value in enumerate(values):
            if value is not None and value>threshold and t>=eligible_after:
                alerts.append(t); eligible_after=t+20
        assert alerts==record['alerts']
        onset=e['first_event']['onset_frame'] if e['first_event'] else None
        candidates=[t for t in alerts if onset is not None and (e['disturbance_step'] is None or t>=e['disturbance_step']) and t<onset]
        assert record['detected']==bool(candidates)
        assert record['lead_steps']==(onset-min(candidates) if candidates else None)
    checks={}
    for pop,names in settings['evaluation_groups'].items():
        checks[pop]={}
        for d,metrics in report['populations'][pop]['detectors'].items():
            ys=[]; zs=[]
            for e in episodes:
                if e['dataset'] not in names: continue
                z=normalized(e,d)
                for t in range(9,len(z)):
                    if e['valid'][t]: ys.append(e['labels'][t]); zs.append(z[t])
            assert abs(roc_auc_score(ys,zs)-metrics['ranking']['auroc'])<1e-12
            assert abs(average_precision_score(ys,zs)-metrics['ranking']['auprc'])<1e-12
            checks[pop][d]={}
            for method in ('fixed','calibrated'):
                rows=[r for r in records if r['dataset'] in names and r['detector']==d and r['method']==method]
                physical=[r for r in rows if r['physical']]; clean=[r for r in rows if r['clean_reference']]
                a=metrics[method]
                assert a['physical_episodes']==len(physical)
                assert a['missed_episodes']==sum(not r['detected'] for r in physical)
                assert a['clean_reference_false_alarms']==sum(bool(r['alerts']) for r in clean)
                assert a['clean_reference_episodes']==len(clean)
                assert a['episode_sensitivity']==(sum(r['detected'] for r in physical)/len(physical) if physical else None)
                checks[pop][d][method]={'detected':a['detected_episodes'],'failures':len(physical),
                    'false_alarms':a['clean_reference_false_alarms'],'clean':len(clean)}
    result={'status':'passed','reference_episodes':len(refs),'test_episodes':len(episodes),
            'episode_detector_records':len(records),'recomputed':checks}
    write_json(Path('experiments/results/milestone6-recomputed.json'),result)
    print(json.dumps(result,indent=2))


if __name__=='__main__': check()
