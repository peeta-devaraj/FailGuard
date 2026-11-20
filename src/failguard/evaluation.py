"""Frozen M9 design, episode accounting, and paired seed-cluster estimates."""

import gzip
import json
from pathlib import Path
import numpy as np
from .detection import episode_detection

PHYSICAL = ('grasp_failure', 'object_drop', 'placement_failure')


def read_json(path):
    path = Path(path)
    if path.suffix == '.gz':
        with gzip.open(path, 'rt', encoding='utf-8') as stream:
            return json.load(stream)
    return json.loads(path.read_text())


def write_episode(path, value):
    path = Path(path)
    temporary = path.with_suffix('.partial')
    with gzip.open(temporary, 'wt', encoding='utf-8') as stream:
        json.dump(value, stream, allow_nan=False, separators=(',', ':'))
    temporary.replace(path)


def partition_seeds(path, partition):
    value = read_json(path)['partitions'][partition]
    return set(value.get('explicit_environment_seeds',
                         range(value['start_seed'], value['start_seed'] + value['seed_count'])))


def scenarios(settings):
    if settings['partition'] != 'test' or settings['budget'] != 200 or settings['selected_dqn_seed'] != 1:
        raise ValueError('M9 requires the frozen test partition, budget and selector')
    configurations = {'core': 'configs/rollouts_v1.json',
                      'nominal': 'configs/rollouts_nominal_supplement_v1.json',
                      'geometry': 'configs/rollouts_geometry_stress_v1.json'}
    geometry = sorted(partition_seeds(configurations['geometry'], 'test'))[:settings['geometry_seed_count']]
    populations = {'core': settings['core_seeds'], 'nominal': settings['nominal_seeds'], 'geometry': geometry}
    used = set()
    for population, seeds in populations.items():
        test = partition_seeds(configurations[population], 'test')
        if len(seeds) != len(set(seeds)) or not set(seeds) <= test or used & set(seeds):
            raise ValueError('M9 seeds duplicate or escape their frozen test population')
        used.update(seeds)
        for partition in ('train', 'validation', 'calibration'):
            if set(seeds) & partition_seeds(configurations[population], partition):
                raise ValueError('Evaluation overlaps a fitting partition')
    rl = read_json('configs/recovery_rl_v1.json')
    if used & set(rl['train_environment_seeds'] + rl['development_environment_seeds']):
        raise ValueError('Evaluation overlaps RL fitting or selection')
    rows = []
    for population, seeds in populations.items():
        for seed in seeds:
            conditions = [('none', 'none')]
            if population == 'core':
                conditions += [(f, s) for f in settings['families'] for s in settings['severities']]
            for family, severity in conditions:
                rows.append({'id': f'{population}-{seed}-{family}-{severity}', 'population': population,
                             'seed': seed, 'family': family, 'severity': severity, 'partition': 'test'})
    return rows


def planned_jobs(settings, cases):
    jobs = []
    for case in cases:
        for method in settings['methods']:
            jobs.append({'case_id': case['id'], 'protocol': 'full', 'method': method})
        if case['population'] == 'core' and case['family'] != 'none':
            for method in settings['ablations']:
                jobs.append({'case_id': case['id'], 'protocol': 'full', 'method': method})
            if case['seed'] in settings['core_seeds'][:settings['strict_branch_core_seed_count']]:
                for method in settings['strict_methods']:
                    jobs.append({'case_id': case['id'], 'protocol': 'strict', 'method': method})
            if case['seed'] in settings['core_seeds'][:settings['oracle_core_seed_count']]:
                jobs.append({'case_id': case['id'], 'protocol': 'oracle', 'method': 'oracle_fixed'})
    for row in jobs:
        row['id'] = f"{row['case_id']}--{row['protocol']}--{row['method']}"
    return jobs


def validate_episode(data):
    s, rows = data['summary'], data['controls']
    if not 1 <= len(rows) <= 200 or len(rows) != s['controls'] or s['interventions'] > 2:
        raise ValueError('Invalid episode denominator or budget')
    if not s['branch_executed'] and s['protocol'] != 'strict':
        raise ValueError('Only unreached strict branches can lack a continuation')
    physical = [p for p in s['primitive_outcomes'] if p['name'] in ('realign', 'regrasp')]
    if len(physical) != s['interventions']:
        raise ValueError('Intervention count differs from attempts')
    for i, row in enumerate(rows):
        if row['step'] != i or (i and row['observation'] != rows[i-1]['next_observation']):
            raise ValueError('Discontinuous controls')
        ended = row['terminated'] or row['truncated'] or row['aborted'] or i + 1 == 200
        if bool(ended) != (i == len(rows)-1):
            raise ValueError('Incorrect terminal accounting')
    if bool(rows[-1]['success']) != s['success'] or bool(rows[-1]['aborted']) != s['aborted']:
        raise ValueError('Summary outcome differs from physical trace')
    return s


def verify_pair(baseline, guarded, strict=False):
    a, b = baseline['summary'], guarded['summary']
    for key in ('case_id', 'initial_physical_sha256', 'contract_id', 'budget', 'base_sha256'):
        if a[key] != b[key]:
            raise ValueError(f'Pair differs in {key}')
    if strict:
        for key in ('branch_physical_sha256', 'branch_step', 'branch_reached'):
            if a[key] != b[key]:
                raise ValueError(f'Strict branch differs in {key}')
        if a['experiment']['disturbances'] != b['experiment']['disturbances']:
            raise ValueError('Strict disturbance timing or magnitude differs')
    # Full episodes must be identical up to the first selector intervention.
    stop = min([p['start_step'] for s in (a,b) for p in s['primitive_outcomes']
                if p['name'] != 'continue'], default=min(a['controls'], b['controls']))
    for x, y in zip(baseline['controls'][:stop], guarded['controls'][:stop]):
        if x['executed_action'] != y['executed_action'] or x['next_observation'] != y['next_observation']:
            raise ValueError('Paired prefix drift before intervention')
    return {'initial_state_matched': True, 'prefix_controls_checked': stop,
            'disturbance_onset_matched': a['experiment']['onset_step'] == b['experiment']['onset_step'],
            'trigger_reach_matched': a['experiment']['trigger_reached'] == b['experiment']['trigger_reached']}


def episode_values(s, baseline):
    events = baseline['experiment']['failure_events']
    physical = [e for e in events if e['type'] in PHYSICAL]
    clean_reference = s['family'] == 'none' and baseline['success'] and not physical
    return {'success_rate': float(s['success']), 'mean_controls': float(s['controls']),
            'mean_interventions': float(s['interventions']),
            'intervention_episode_rate': float(s['interventions'] > 0),
            'abort_rate': float(s['aborted']),
            'unnecessary_abort_rate': float(s['aborted'] and baseline['success']),
            'mean_success_completion_controls': float(s['controls']) if s['success'] else None,
            'conditional_recovery_success': float(s['success']) if s['interventions'] > 0 else None,
            'baseline_failed_intervention_success': float(s['success']) if s['interventions'] > 0 and not baseline['success'] else None,
            'clean_reference_false_alarm_rate': float(bool(s['alerts'])) if clean_reference else None,
            'all_clean_alert_rate': float(bool(s['alerts'])) if s['family'] == 'none' else None,
            'additional_controls': float(s['controls'] - baseline['controls']),
            'additional_simulated_seconds': (s['controls'] - baseline['controls']) * .05,
            'mean_monitor_ms_per_control': s['timing']['monitor_seconds'] / s['controls'] * 1000,
            'mean_policy_ms_per_control': s['timing']['policy_seconds'] / s['controls'] * 1000,
            'mean_selector_ms_per_decision': s['timing']['selector_seconds'] / s['decisions'] * 1000 if s['decisions'] else None}


def estimate(rows, repetitions=1000, seed=20261119):
    """Rows are (environment seed, per-episode metric dictionary)."""
    if not rows:
        return {'episodes': 0, 'estimates': {}, 'seed_cluster_bootstrap': {'groups': 0}}
    keys = list(rows[0][1])
    def means(sample):
        return {k: float(np.mean([r[1][k] for r in sample if r[1][k] is not None]))
                if any(r[1][k] is not None for r in sample) else None for k in keys}
    seeds = sorted({r[0] for r in rows}); groups = {s:[r for r in rows if r[0] == s] for s in seeds}
    rng = np.random.default_rng(seed); draws = {k:[] for k in keys}
    for _ in range(repetitions):
        sample = [r for s in rng.choice(seeds, size=len(seeds)) for r in groups[s]]
        for k,v in means(sample).items():
            if v is not None: draws[k].append(v)
    return {'episodes': len(rows), 'estimates': means(rows),
            'denominators': {k:sum(r[1][k] is not None for r in rows) for k in keys},
            'seed_cluster_bootstrap': {'groups': len(seeds), 'requested': repetitions,
                'defined': {k:len(v) for k,v in draws.items()},
                'percentile_95': {k:np.percentile(v,[2.5,97.5]).tolist() if v else None for k,v in draws.items()}}}


def paired_estimate(a, b, repetitions=1000, seed=20261119):
    if len(a) != len(b) or {r['case_id'] for r in a} != {r['case_id'] for r in b}:
        raise ValueError('Paired estimate requires every matched case')
    reference = {r['case_id']:r for r in b}
    values = []
    for r in a:
        base = reference[r['case_id']]
        if r['seed'] != base['seed']: raise ValueError('Pair seed differs')
        values.append((r['seed'], {'success_lift': int(r['success'])-int(base['success']),
            'additional_controls': r['controls']-base['controls'],
            'additional_interventions': r['interventions']-base['interventions']}))
    return estimate(values, repetitions, seed)


def passive_detection(summary, alerts):
    physical = [e for e in summary['experiment']['failure_events'] if e['type'] in PHYSICAL]
    onset = min((e['onset_frame'] for e in physical), default=None)
    return {'physical': bool(physical), 'first_onset': onset,
            **episode_detection(alerts, onset, summary['experiment']['onset_step'])}
