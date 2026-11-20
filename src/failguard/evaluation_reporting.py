"""Rebuild M9 statistics and E1--E10 evidence from saved physical episodes."""

import json
from datetime import datetime
from pathlib import Path
import numpy as np
from sklearn.metrics import average_precision_score, roc_auc_score, roc_curve
from .demonstrations import file_hash
from .detection import AlertState, DETECTORS, SIGNALS
from .evaluation import (read_json, validate_episode, verify_pair, episode_values,
                         estimate, paired_estimate, passive_detection)
from .labels import future_labels
from .runtime import write_json


def ranking(episodes, detector, repetitions, seed):
    grouped={}
    for data in episodes:
        s=data['summary']; rows=data['controls']
        labels=future_labels(len(rows),s['experiment']['failure_events'],s['experiment']['unconfirmed_at_end'])
        selected=[i for i in range(9,len(rows)) if labels['valid'][i]]
        grouped.setdefault(s['seed'],[]).extend((int(labels['values'][i]),rows[i]['scores']['detector_scores'][detector]) for i in selected)
    def values(rows):
        if not rows: return {'auroc':None,'auprc':None,'empirical_tpr_at_5pct_fpr':None}
        y=np.asarray([r[0] for r in rows]); scores=np.asarray([r[1] for r in rows])
        result={'auroc':None,'auprc':float(average_precision_score(y,scores)) if y.any() else None,
                'empirical_tpr_at_5pct_fpr':None}
        if len(np.unique(y))==2:
            result['auroc']=float(roc_auc_score(y,scores))
            fpr,tpr,_=roc_curve(y,scores)
            result['empirical_tpr_at_5pct_fpr']=float(max(tpr[fpr<=.05]))
        return result
    rows=[r for group in grouped.values() for r in group]; result=values(rows)
    seeds=sorted(grouped); rng=np.random.default_rng(seed); draws={k:[] for k in result}
    for _ in range(repetitions):
        sample=[r for s in rng.choice(seeds,size=len(seeds)) for r in grouped[s]]
        for k,v in values(sample).items():
            if v is not None: draws[k].append(v)
    return {**result,'decisions':len(rows),'positive_decisions':sum(r[0] for r in rows),
            'seed_cluster_bootstrap':{'groups':len(seeds),'requested':repetitions,
                'defined':{k:len(v) for k,v in draws.items()},
                'percentile_95':{k:np.percentile(v,[2.5,97.5]).tolist() if v else None for k,v in draws.items()}},
            'qualification':'Empirical ROC operating point is descriptive only; no threshold is selected or deployed from test results'}


def summarize(output):
    output=Path(output); manifest=read_json(output/'manifest.json'); settings=manifest['settings']
    if read_json(output/'run.json')['status']!='complete': raise ValueError('Cannot summarize an incomplete M9 run')
    summaries=[]; pairing=[]; baselines={}
    for job in manifest['jobs']:
        path=output/'episodes'/f"{job['id']}.json.gz"
        data=read_json(path); s=validate_episode(data)
        if job['method']=='no_recovery': baselines[(s['case_id'],s['protocol'])]=data
        if job['protocol']=='oracle': base=baselines[(s['case_id'],'full')]
        else:
            base=baselines[(s['case_id'],s['protocol'])]
            pair=verify_pair(base,data,job['protocol']=='strict')
            pairing.append({'job_id':job['id'],**pair})
        summaries.append({**s,'record':path.as_posix(),'record_sha256':file_hash(path),
                          'values':episode_values(s,base['summary'])})
    # Remove full traces once per-case pairing has been checked; baseline traces feed passive metrics below.
    methods={}; paired={}; repetitions=settings['bootstrap_repetitions']; seed=settings['bootstrap_seed']
    populations=('core','nominal','geometry')
    def group_key(protocol,population,condition): return f'{protocol}/{population}/{condition}'
    for protocol in ('full','strict','oracle'):
        for population in populations:
            for condition in ('clean','disturbed'):
                subset=[r for r in summaries if r['protocol']==protocol and r['population']==population
                        and (r['family']=='none')==(condition=='clean')]
                if not subset: continue
                key=group_key(protocol,population,condition); methods[key]={}; paired[key]={}
                for method in sorted({r['method'] for r in subset}):
                    rows=[r for r in subset if r['method']==method]
                    methods[key][method]={**estimate([(r['seed'],r['values']) for r in rows],repetitions,seed),
                        'successes':sum(r['success'] for r in rows),'intervention_episodes':sum(r['interventions']>0 for r in rows),
                        'aborts':sum(r['aborted'] for r in rows),
                        'unreached_disturbances':sum(r['family']!='none' and not r['experiment']['trigger_reached'] for r in rows),
                        'unexecuted_strict_branches':sum(not r['branch_executed'] for r in rows),
                        'primitive_attempts':sum(r['interventions'] for r in rows),
                        'primitive_completions':sum(p['primitive_completed'] for r in rows for p in r['primitive_outcomes'] if p['name'] in ('realign','regrasp'))}
                selected=[r for r in subset if r['method']=='dqn_seed_1']
                if selected:
                    for baseline in ('no_recovery','fixed_retry','random_valid'):
                        reference=[r for r in subset if r['method']==baseline]
                        if reference: paired[key][baseline]=paired_estimate(selected,reference,repetitions,seed)
    severity={}
    for family in settings['families']:
        severity[family]={}
        for level in settings['severities']:
            severity[family][level]={}
            for method in settings['methods']:
                rows=[r for r in summaries if r['protocol']=='full' and r['population']=='core'
                      and r['family']==family and r['severity']==level and r['method']==method]
                severity[family][level][method]=estimate([(r['seed'],{'success_rate':float(r['success'])}) for r in rows],repetitions,seed)
    core_selected=[r for r in summaries if r['protocol']=='full' and r['population']=='core'
                   and r['family']!='none' and r['method']=='dqn_seed_1']
    ablations={method:paired_estimate([r for r in summaries if r['protocol']=='full' and r['method']==method],
                                      core_selected,repetitions,seed) for method in settings['ablations']}
    passive={}; passive_rows=[]
    bundle=read_json(read_json('configs/detector_v1.json')['detector'])
    for population in populations:
        episodes=[v for (case,protocol),v in baselines.items() if protocol=='full' and v['summary']['population']==population]
        passive[population]={}
        for detector in DETECTORS:
            passive[population][detector]={'ranking':ranking(episodes,detector,repetitions,seed)}
            for mode in ('fixed','calibrated'):
                values=[]
                for data in episodes:
                    s=data['summary']; state=AlertState(bundle['protocol']['fixed_normalized_threshold'] if mode=='fixed' else bundle['thresholds'][detector],20)
                    alerts=[r['step'] for r in data['controls'] if state.observe(r['scores']['detector_scores'][detector],r['step'])['alert']]
                    detection=passive_detection(s,alerts)
                    clean=s['family']=='none' and s['success'] and not detection['physical']
                    row={'case_id':s['case_id'],'seed':s['seed'],'population':population,'detector':detector,
                         'mode':mode,'alerts':alerts,**detection}
                    passive_rows.append(row)
                    values.append((s['seed'],{'episode_sensitivity':float(detection['detected']) if detection['physical'] else None,
                        'timely_sensitivity_h15':float(detection['timely_detected']) if detection['physical'] else None,
                        'clean_reference_false_alarm_rate':float(bool(alerts)) if clean else None,
                        'all_clean_alert_rate':float(bool(alerts)) if s['family']=='none' else None,
                        'mean_lead_controls_detected_only':detection['lead_steps'],
                        'post_onset_alerts':detection['post_onset_alerts'],'pre_disturbance_alerts':detection['pre_disturbance_alerts']}))
                selected=[r for r in passive_rows if r['population']==population and r['detector']==detector and r['mode']==mode]
                passive[population][detector][mode]={**estimate(values,repetitions,seed),
                    'physical_episodes':sum(r['physical'] for r in selected),
                    'missed_physical_episodes':sum(r['physical'] and not r['detected'] for r in selected),
                    'median_lead_controls_detected_only':float(np.median([r['lead_steps'] for r in selected if r['lead_steps'] is not None])) if any(r['lead_steps'] is not None for r in selected) else None}
    for name, rows in (('records.jsonl',summaries),('passive.jsonl',passive_rows),('pairing.jsonl',pairing)):
        with (output/name).open('w',encoding='utf-8') as stream:
            for r in rows: stream.write(json.dumps(r,allow_nan=False)+'\n')
    attempts=[read_json(p) for p in (output/'attempts').glob('*.json')]
    shared_prefix_controls=sum({r['case_id']:r['branch_step'] for r in summaries if r['protocol']=='strict'}.values())
    branch_steps={r['case_id']:r['branch_step'] for r in summaries if r['protocol']=='strict'}
    failed_controls=0
    for path in (output/'attempts').glob('*.json'):
        attempt=read_json(path)
        if attempt['status']=='error':
            failed=read_json(path.with_name(path.stem+'-failed.json.gz'))
            failed_controls+=len(failed['controls'])-(branch_steps[attempt['job']['case_id']] if attempt['job']['protocol']=='strict' else 0)
    first_invocation_seconds=None
    if (output/'environment-first-invocation.json').exists():
        first=read_json(output/'environment-first-invocation.json')
        error_times=[a['at_utc'] for a in attempts if a['status']=='error']
        if error_times:
            first_invocation_seconds=(datetime.fromisoformat(max(error_times))-datetime.fromisoformat(first['started_at_utc'])).total_seconds()+first['startup_seconds']
    report={'status':'complete','partition':'test','manifest':(output/'manifest.json').as_posix(),
        'manifest_sha256':file_hash(output/'manifest.json'),'selected_seed':1,'episodes':len(summaries),
        'executed_controls_in_records':sum(r['executed_continuation_controls'] for r in summaries),
        'executed_shared_branch_prefix_controls':shared_prefix_controls,
        'completed_job_physical_controls':sum(r['executed_continuation_controls'] for r in summaries)+shared_prefix_controls,
        'failed_attempt_physical_controls':failed_controls,
        'all_attempt_physical_controls':sum(r['executed_continuation_controls'] for r in summaries)+shared_prefix_controls+failed_controls,
        'first_invocation_seconds_from_saved_utc':first_invocation_seconds,
        'recorded_controls_including_shared_prefixes':sum(r['controls'] for r in summaries),
        'technical_error_attempts':sum(r['status']=='error' for r in attempts),
        'methods':methods,'paired_selected_dqn':paired,'severity':severity,'passive_baseline':passive,
        'paired_component_ablations_vs_selected':ablations,
        'runtime_correction':read_json(output/'runtime-correction.json') if (output/'runtime-correction.json').exists() else None,
        'runtime_correction_sha256':file_hash(output/'runtime-correction.json') if (output/'runtime-correction.json').exists() else None,
        'max_restore_observation_difference':max(r.get('restore_observation_max_abs_difference',0.) for r in summaries),
        'pairing':{'checked':len(pairing),'full_disturbance_onset_mismatches':sum(not r['disturbance_onset_matched'] for r in pairing),
            'trigger_reach_mismatches':sum(not r['trigger_reach_matched'] for r in pairing)},
        'experiments':{
            'E1':{'status':'complete','evidence':'methods/full/core/{clean,disturbed}/no_recovery'},
            'E2':{'status':'complete','evidence':'passive_baseline: individual signals, H15 ranking, calibration operating points'},
            'E3':{'status':'complete','evidence':'passive_baseline: all individuals versus combined; no test-selected deployment'},
            'E4':{'status':'complete','evidence':'passive_baseline fixed versus calibrated; methods/full/core/disturbed/fixed_threshold'},
            'E5':{'status':'complete','evidence':'methods and paired_selected_dqn: no_recovery/fixed_retry/dqn_seed_1'},
            'E6':{'status':'complete','evidence':'methods: frozen DQN seeds 0/1/2 and random_valid; fixed_retry is deterministic rule baseline'},
            'E7':{'status':'complete','evidence':'severity: both families and all three levels'},
            'E8':{'status':'complete','evidence':'methods/full/core/disturbed: without_continue/abort/realign/regrasp'},
            'E9':{'status':'complete','evidence':'methods/full/core/disturbed: without each monitor signal, original combined threshold'},
            'E10':{'status':'complete','evidence':'Separate held-out core, nominal and geometry populations; geometry is clean only'}},
        'definitions':{'conditional_recovery_success':'Task success among episodes with at least one physical intervention; not primitive completion or a causal effect estimate',
            'unnecessary_abort':'Abort on a case whose matched unprotected baseline succeeds',
            'clean_false_alarm':'Alert on a no-disturbance case whose baseline succeeds without a confirmed physical event; all-clean alerts reported separately',
            'lead_time':'Unprotected logging-only baseline, first post-disturbance alert strictly before first physical event onset; misses retained, timeout separate',
            'confidence_intervals':'1000 whole-environment-seed bootstrap draws; families, severities and conditions retained together; differences paired by case',
            'completion_time':'Success-only completion controls; mean termination controls includes failures and aborts; 20 Hz conversion',
            'latency':'Observed per-episode inference time normalized by controls or decisions, then averaged across episodes; episode wall time includes restore and controls but excludes final record write. The execution timer includes model initialization and record writes, but excludes interpreter/import startup, later statistics, audits and videos.',
            'full_vs_strict':'Full episodes can change disturbance eligibility/timing after intervention. Strict subset matches the pre-disturbance snapshot and execution. Unreached strict branches remain in planned denominators.'},
        'limits':['Fixed reduced samples: six core environment-seed groups, thirty nominal groups and ten geometry groups',
            'Geometry population is covariate-selected and separate; nominal/geometry tests contain no injected disturbances',
            'No retraining, retuning or held-out model selection; seed 1 remains primary',
            'Random-valid uses one frozen RNG seed, 731; intervals do not estimate variability across random-selector RNG seeds',
            'Signal removal uses unchanged threshold, so ablated fusion is not recalibrated to 5% false alarms',
            'Signal ablations remove trigger/selector contributions; all scores remain computed for audit logging, so they do not measure computational savings',
            'Percentile intervals may degenerate at zero or all successes; this is not certainty about population risk',
            'Oracle-assisted feasibility is separate from deployed detector-triggered performance',
            'Outcome-stratified representative videos are for audit, not outcome frequency estimates',
            'M8 generalizable RL learning remains unproven unless these held-out comparisons support a narrower measured claim'],
        'records_sha256':file_hash(output/'records.jsonl'),'passive_sha256':file_hash(output/'passive.jsonl'),
        'pairing_sha256':file_hash(output/'pairing.jsonl'),'run':read_json(output/'run.json')}
    write_json(output/'metrics.json',report)
    print(json.dumps({'status':'complete','episodes':len(summaries),'metrics':str(output/'metrics.json')}),flush=True)
    return report
