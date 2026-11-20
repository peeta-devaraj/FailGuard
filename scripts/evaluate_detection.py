"""Evaluate a frozen M6 detector without changing thresholds or fusion."""

import argparse
import json
from pathlib import Path
import numpy as np
import torch
from sklearn.metrics import average_precision_score, roc_auc_score
from failguard.detection import DETECTORS, detector_scores
from failguard.detection_evaluation import collect_scores, save_records, episode_records, clustered_summary
from failguard.monitors import load_monitor, registry_provenance, content_identity
from failguard.demonstrations import file_hash
from failguard.runtime import write_json


def ranking(episodes, bundle, detector):
    y, scores, seeds = [], [], []
    for e in episodes:
        rows = detector_scores(e['scores'], bundle['scales'])
        for t in range(9, len(rows)):
            if e['valid'][t]:
                y.append(e['labels'][t]); scores.append(rows[t][detector]); seeds.append(e['environment_seed'])
    y, scores, seeds = map(np.asarray, (y, scores, seeds))
    def metrics(pos):
        labels, values = y[pos], scores[pos]
        return {'auroc': float(roc_auc_score(labels, values)) if len(np.unique(labels)) == 2 else None,
                'auprc': float(average_precision_score(labels, values)) if labels.any() else None}
    result = metrics(np.arange(len(y)))
    groups = [np.flatnonzero(seeds == s) for s in np.unique(seeds)]
    rng = np.random.default_rng(bundle['protocol']['bootstrap_seed'])
    samples = {k: [] for k in ('auroc','auprc')}
    for _ in range(200):
        draw = np.concatenate([groups[i] for i in rng.integers(len(groups), size=len(groups))])
        for k,v in metrics(draw).items():
            if v is not None: samples[k].append(v)
    result.update(decisions=len(y), positive_decisions=int(y.sum()), prevalence=float(y.mean()),
        seed_cluster_bootstrap={'requested':200, 'groups':len(groups),
          'defined':{k:len(v) for k,v in samples.items()},
          'percentile_95':{k:np.percentile(v,[2.5,97.5]).tolist() if v else None for k,v in samples.items()}})
    return result


def run(detector_path, output):
    bundle = json.loads(Path(detector_path).read_text())
    identity = bundle.pop('identity')
    if content_identity(bundle) != identity:
        raise ValueError('Detector identity changed')
    bundle['identity'] = identity
    protocol = bundle['protocol']
    monitor = load_monitor(protocol['monitor_config'])
    settings, provenance = registry_provenance(protocol['registry'])
    if monitor.identity != bundle['monitor_identity'] or provenance != bundle['provenance']:
        raise ValueError('Frozen monitor/data identity changed')
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    episodes = collect_scores(protocol['registry'], 'test', monitor)
    fit_ids = {x for v in bundle['fit_partition_ids'].values() for x in v}
    if any(f"{e['dataset']}:{e['case_id']}" in fit_ids for e in episodes):
        raise ValueError('Evaluation overlaps detector fitting')
    save_records(output / 'scores.jsonl', episodes)
    records = episode_records(episodes, bundle)
    save_records(output / 'episodes.jsonl', records)
    report = {'detector_sha256': file_hash(detector_path), 'detector_identity':identity,
              'populations':{}, 'partition':'test',
              'definitions': {'ranking':'Common valid H15 rows at t>=9, AP is average precision',
              'episode_sensitivity':'At least one emitted alert after disturbance onset and strictly before first physical event; all physical episodes in denominator',
              'timely':'Emitted alert also within 15 controls before first onset',
              'decision_sensitivity':'Positive H15 rows exceeding threshold, before cooldown suppression',
              'false_alarm':'Any emitted alert over full successful event-free no-disturbance episode',
              'all_clean_alert_rate':'Includes clean physical failures and timeout-only outcomes; not a false-alarm estimate',
              'lead':'First post-disturbance pre-onset emitted alert; misses retained separately; seconds = controls*0.05',
              'uncertainty':'Resample whole environment seeds with matched conditions and overlapping windows retained; undefined draws counted'},
              'limits':['No physical recovery or causal-effect claim', 'Operational placement deadlines can precede eventual success',
                        'Calibration reference selection conditions on success and event absence',
                        'Nominal/geometry positives and placement coverage are sparse; no shift guarantee',
                        'Percentile intervals can degenerate at zero observed events; do not imply zero population risk']}
    for population,names in settings['evaluation_groups'].items():
        selected = [e for e in episodes if e['dataset'] in names]
        summary = {'episodes':len(selected), 'controls':sum(len(e['scores']) for e in selected), 'detectors':{}}
        for d in DETECTORS:
            summary['detectors'][d] = {'ranking': ranking(selected,bundle,d),
                **{method:clustered_summary([r for r in records if r['dataset'] in names and r['detector']==d and r['method']==method],
                            protocol['bootstrap_repetitions'],protocol['bootstrap_seed']) for method in ('fixed','calibrated')}}
        report['populations'][population] = summary
        print(population, json.dumps({d:{m:summary['detectors'][d][m]['episode_sensitivity'] for m in ('fixed','calibrated')} for d in DETECTORS}), flush=True)
    report.update(status='passed', scores_sha256=file_hash(output/'scores.jsonl'), episode_records_sha256=file_hash(output/'episodes.jsonl'))
    write_json(output/'metrics.json',report)
    return report


if __name__ == '__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--detector',required=True); p.add_argument('--output',required=True)
    args=p.parse_args()
    torch.set_num_threads(1)
    run(args.detector,args.output)
