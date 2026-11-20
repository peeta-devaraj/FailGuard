from copy import deepcopy
import numpy as np
import pytest
from failguard.evaluation import (read_json, scenarios, planned_jobs, paired_estimate,
    estimate, passive_detection, episode_values, validate_episode, verify_pair)


def settings(): return read_json('configs/evaluation_v1.json')


def test_manifest_uses_test_populations_and_predeclared_count():
    config=settings(); cases=scenarios(config); jobs=planned_jobs(config,cases)
    assert len(cases)==82 and len(jobs)==828
    assert len({j['id'] for j in jobs})==828
    config['core_seeds']=[40000]
    with pytest.raises(ValueError): scenarios(config)
    config=settings(); config['nominal_seeds']=[70000]
    with pytest.raises(ValueError): scenarios(config)
    config=settings(); config['selected_dqn_seed']=2
    with pytest.raises(ValueError): scenarios(config)


def summary(seed=1, success=False, controls=200, interventions=0):
    return {'case_id':str(seed),'seed':seed,'success':success,'controls':controls,
        'interventions':interventions,'aborted':False,'family':'none','alerts':[],
        'experiment':{'failure_events':[],'onset_step':None},'decisions':0,
        'timing':{'monitor_seconds':.1,'policy_seconds':.01,'selector_seconds':0.}}


def test_paired_lift_retains_failures_and_clusters_whole_seeds():
    a=[summary(1,True),summary(1,False),summary(2,False),summary(2,False)]
    for i,r in enumerate(a): r['case_id']=str(i)
    b=deepcopy(a)
    for r in b: r['success']=False
    result=paired_estimate(a,b,1000,3)
    assert result['episodes']==4 and result['estimates']['success_lift']==.25
    assert result['seed_cluster_bootstrap']['groups']==2
    assert result['seed_cluster_bootstrap']['percentile_95']['success_lift']==[0.,.5]
    with pytest.raises(ValueError): paired_estimate(a,b[:-1])
    b[0]['seed']=99
    with pytest.raises(ValueError): paired_estimate(a,b)


def test_conditional_success_and_unnecessary_aborts_are_not_primitive_success():
    baseline=summary(success=True,controls=90)
    guarded=summary(success=False,controls=70,interventions=1); guarded['aborted']=True
    guarded['primitive_outcomes']=[{'primitive_completed':True}]
    values=episode_values(guarded,baseline)
    assert values['conditional_recovery_success']==0
    assert values['unnecessary_abort_rate']==1
    assert values['additional_controls']==-20
    assert values['mean_success_completion_controls'] is None
    assert values['baseline_failed_intervention_success'] is None
    baseline['experiment']['failure_events']=[{'type':'grasp_failure','onset_frame':20}]
    assert episode_values(guarded,baseline)['clean_reference_false_alarm_rate'] is None


def test_passive_lead_uses_baseline_event_and_keeps_misses():
    base=summary(); base['experiment']={'onset_step':10,'failure_events':[
        {'type':'object_drop','onset_frame':30,'confirmation_frame':35}]}
    result=passive_detection(base,[3,20,31])
    assert result['lead_steps']==10 and result['pre_disturbance_alerts']==1
    assert result['post_onset_alerts']==1
    result=passive_detection(base,[3,31])
    assert not result['detected'] and result['lead_steps'] is None


def test_undefined_conditional_bootstrap_draws_are_counted():
    result=estimate([(1,{'rate':None}),(2,{'rate':1.})],1000,5)
    assert result['denominators']['rate']==1
    assert 0<result['seed_cluster_bootstrap']['defined']['rate']<1000


def trace():
    s=summary(); s.update(controls=1,protocol='full',branch_executed=True,primitive_outcomes=[],
        initial_physical_sha256='same',contract_id='contract',budget=200,base_sha256='policy')
    s['experiment'].update(disturbances=[],trigger_reached=False)
    return {'summary':s,'controls':[{'step':0,'observation':[[0]],'next_observation':[[1]],
        'executed_action':[0,0,0,1],'success':False,'terminated':False,'truncated':True,'aborted':False}]}


def test_pairing_rejects_drift_and_retains_unreached_strict_branches():
    a=trace(); b=deepcopy(a)
    assert verify_pair(a,b)['initial_state_matched']
    b['controls'][0]['next_observation']=[[2]]
    with pytest.raises(ValueError): verify_pair(a,b)
    b=deepcopy(a); b['summary']['initial_physical_sha256']='different'
    with pytest.raises(ValueError): verify_pair(a,b)
    a['summary'].update(protocol='strict',branch_executed=False,branch_reached=False,
        branch_physical_sha256='branch',branch_step=1)
    validate_episode(a); verify_pair(a,deepcopy(a),strict=True)
    a['summary']['interventions']=1
    with pytest.raises(ValueError): validate_episode(a)


def test_cached_strict_branch_does_not_consume_policy_or_detector_twice():
    # Exercise the M9 runner at the cached boundary without loading native physics.
    from types import SimpleNamespace
    from failguard.evaluation_runtime import EvaluationRunner
    r=EvaluationRunner.__new__(EvaluationRunner)
    r.pending=(np.zeros(4),{'already_observed':True})
    r.policy=SimpleNamespace(act=lambda _:pytest.fail('Consumed cached policy twice'))
    r.detector=SimpleNamespace(observe=lambda *_:pytest.fail('Consumed detector twice'))
    r.prepare(); assert r.pending[1]['already_observed']


def test_strict_restore_uses_captured_causal_observation_and_reports_roundoff(monkeypatch):
    import torch
    from failguard import snapshot
    from failguard.evaluation_runtime import EvaluationRunner
    r=EvaluationRunner.__new__(EvaluationRunner)
    for key in ('env','contract','generator','session','detector'): setattr(r,key,None)
    restored=torch.zeros(1,48); restored[0,20]=2**-24
    monkeypatch.setattr(snapshot,'restore',lambda *args,**kwargs:restored)
    state={'snapshot':{},'step':1,'pending':None,'rows':[{'next_observation':[[0.]*48]}],
           'timing':{},'done':False}
    case={'family':'grasp_disruption','severity':'low','seed':70001}
    r.restore(state,case)
    assert not r.observation.any() and r.restore_observation_delta==2**-24
    restored[0,20]=.01
    with pytest.raises(ValueError): r.restore(state,case)
