"""Complete exposure, episode records and seed-cluster uncertainty for M6."""

import json
from pathlib import Path
import h5py
import numpy as np

from .dataset_registry import validate_registry
from .monitors import score_episode
from .rollout_dataset import iter_causal_episodes, validated_index
from .detection import DETECTORS, AlertState, detector_scores, episode_detection


def collect_scores(registry, partition, monitor):
    settings, _ = validate_registry(registry)
    names = (settings['sources'][partition] if partition != 'test' else
             list(dict.fromkeys(n for group in settings['evaluation_groups'].values() for n in group)))
    records = []
    for name in names:
        directory = Path(settings['datasets'][name])
        index = validated_index(directory)
        entries = {e['case_id']: e for e in index['episodes']}
        with h5py.File(directory / 'episodes.h5', 'r') as data:
            for e in iter_causal_episodes(directory, partition):
                entry = entries[e['case_id']]
                experiment = entry['summary']['experiment']
                events = [v for v in experiment['failure_events'] if v['type'] in index['settings']['primary_events']]
                first = min(events, key=lambda v: v['onset_frame']) if events else None
                group = data[entry['group']]
                records.append({'dataset': name, 'case_id': e['case_id'], 'partition': partition,
                    'environment_seed': e['environment_seed'], 'reference_eligible': entry['calibration_reference_eligible'],
                    'success': entry['summary']['success'], 'family': entry['disturbance']['family'],
                    'severity': entry['disturbance']['severity'], 'disturbance_step': experiment['onset_step'],
                    'trigger_reached': experiment['trigger_reached'], 'first_event': first,
                    'placement': any(v['type'] == 'placement_failure' for v in events),
                    'timeout_only': not events and any(v['type'] == 'timeout' for v in experiment['failure_events']),
                    'labels': group['labels/physical/h15/values'][:].tolist(),
                    'valid': group['labels/physical/h15/valid'][:].tolist(),
                    'scores': score_episode(monitor, e['features'])})
    return records


def save_records(path, records):
    with Path(path).open('x', encoding='utf-8') as f:
        for r in records:
            f.write(json.dumps(r, allow_nan=False) + '\n')


def read_records(path):
    return [json.loads(line) for line in Path(path).read_text().splitlines()]


def episode_records(episodes, bundle):
    result = []
    for e in episodes:
        rows = detector_scores(e['scores'], bundle['scales'])
        event = e['first_event']
        for method, thresholds in (('fixed', {d: bundle['protocol']['fixed_normalized_threshold'] for d in DETECTORS}),
                                   ('calibrated', bundle['thresholds'])):
            for detector in DETECTORS:
                state = AlertState(thresholds[detector], bundle['protocol']['cooldown_controls'])
                outputs = [state.observe(row[detector], t) for t, row in enumerate(rows)]
                alerts = [t for t, r in enumerate(outputs) if r['alert']]
                active = [t for t, r in enumerate(outputs) if r['exceeds']]
                eligible = [t for t in range(9, len(rows)) if e['valid'][t]]
                positives = [t for t in eligible if e['labels'][t] == 1]
                result.append({'dataset': e['dataset'], 'case_id': e['case_id'], 'environment_seed': e['environment_seed'],
                    'method': method, 'detector': detector, 'family': e['family'], 'severity': e['severity'],
                    'physical': event is not None, 'placement': e['placement'], 'timeout_only': e['timeout_only'],
                    'clean': e['family'] == 'none', 'success': e['success'],
                    'clean_reference': e['family'] == 'none' and e['success'] and event is None,
                    'trigger_reached': e['trigger_reached'], 'controls': len(rows),
                    'alerts': alerts, 'exceedance_steps': active,
                    'positive_decisions': len(positives), 'positive_exceedances': sum(t in active for t in positives),
                    'eligible_decisions': len(eligible),
                    **episode_detection(alerts, event['onset_frame'] if event else None, e['disturbance_step'])})
    return result


def aggregate(records):
    physical = [r for r in records if r['physical']]
    clean = [r for r in records if r['clean_reference']]
    clean_all = [r for r in records if r['clean']]
    timeout = [r for r in records if r['timeout_only']]
    def rate(rows, key):
        return sum(bool(r[key]) for r in rows) / len(rows) if rows else None
    leads = [r['lead_steps'] for r in physical if r['lead_steps'] is not None]
    positives = sum(r['positive_decisions'] for r in records)
    return {'episodes': len(records), 'physical_episodes': len(physical),
        'detected_episodes': sum(r['detected'] for r in physical),
        'missed_episodes': sum(not r['detected'] for r in physical),
        'episode_sensitivity': rate(physical, 'detected'), 'timely_episode_sensitivity_h15': rate(physical, 'timely_detected'),
        'positive_decisions': positives,
        'decision_sensitivity': sum(r['positive_exceedances'] for r in records) / positives if positives else None,
        'clean_reference_episodes': len(clean), 'clean_reference_false_alarms': sum(bool(r['alerts']) for r in clean),
        'clean_episode_false_alarm_rate': rate(clean, 'alerts'),
        'all_clean_episodes': len(clean_all), 'all_clean_alert_rate': rate(clean_all, 'alerts'),
        'timeout_only_episodes': len(timeout), 'timeout_only_alert_rate': rate(timeout, 'alerts'),
        'placement_episodes': sum(r['placement'] for r in records),
        'unreached_disturbance_episodes': sum(r['family'] != 'none' and not r['trigger_reached'] for r in records),
        'lead_steps_detected_only': leads, 'median_lead_steps': float(np.median(leads)) if leads else None,
        'median_lead_seconds': float(np.median(leads)) * .05 if leads else None,
        'post_onset_alerts': sum(r['post_onset_alerts'] for r in records),
        'pre_disturbance_alerts': sum(r['pre_disturbance_alerts'] for r in records)}


def clustered_summary(records, repetitions=1000, seed=20261118):
    result = aggregate(records)
    seeds = sorted(set(r['environment_seed'] for r in records))
    groups = [[r for r in records if r['environment_seed'] == s] for s in seeds]
    rng = np.random.default_rng(seed)
    metrics = ('episode_sensitivity', 'timely_episode_sensitivity_h15', 'clean_episode_false_alarm_rate', 'median_lead_steps')
    estimates = {k: [] for k in metrics}
    for _ in range(repetitions):
        sample = [r for i in rng.integers(len(groups), size=len(groups)) for r in groups[i]]
        a = aggregate(sample)
        for k in metrics:
            if a[k] is not None:
                estimates[k].append(a[k])
    result['seed_cluster_bootstrap'] = {'groups': len(groups), 'requested': repetitions,
        'defined': {k: len(v) for k, v in estimates.items()},
        'percentile_95': {k: np.percentile(v, [2.5,97.5]).tolist() if v else None for k,v in estimates.items()}}
    return result
