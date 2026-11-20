import pytest
from failguard.detection import (SIGNALS, AlertState, episode_threshold, fit_scales,
                                calibrate, detector_scores, episode_detection)


def episode(partition, values, reference=True):
    return {'partition':partition, 'reference_eligible':reference,
            'scores':[{s:v for s in SIGNALS} for v in values]}


def test_partition_isolation_and_maximum_tail_exposure():
    scales=fit_scales([episode('validation',[1,2,100])])
    assert set(scales.values())=={100}
    for partition in ('train','test','calibration'):
        with pytest.raises(ValueError,match='validation'):
            fit_scales([episode(partition,[1])])
    for partition in ('train','test','validation'):
        with pytest.raises(ValueError,match='calibration'):
            calibrate([episode(partition,[1])],scales)
    refs=[episode('calibration',[0,i]) for i in range(1,21)]
    thresholds,maxima=calibrate(refs+[episode('calibration',[10000],False)],{s:1 for s in SIGNALS})
    assert set(thresholds.values())=={20}
    assert all(v==list(range(1,21)) for v in maxima.values())


def test_episode_quantile_counts_episodes_and_strict_ties():
    assert episode_threshold(range(100))==95
    with pytest.raises(ValueError,match='Too few'):
        episode_threshold([1,2])
    state=AlertState(2)
    assert not state.observe(2,0)['alert']
    assert state.observe(3,1)['alert']


def test_cooldown_sustained_scores_warmup_and_episode_reset():
    state=AlertState(1,3)
    assert [state.observe(v,t)['alert'] for t,v in enumerate([None,2,2,2,2,0,2])]==[False,True,False,False,True,False,False]
    state.reset()
    assert state.observe(2,0)['alert']
    with pytest.raises(ValueError,match='Contiguous'):
        state.observe(2,2)


def test_fusion_requires_all_ready_and_uses_frozen_scales():
    rows=[dict(zip(SIGNALS,[2,None,3])),dict(zip(SIGNALS,[2,8,3]))]
    result=detector_scores(rows,dict(zip(SIGNALS,[2,4,3])))
    assert result[0]['combined'] is None
    assert result[1]['combined']==2


def test_lead_excludes_post_onset_and_pre_disturbance_preserves_miss():
    r=episode_detection([3,12,20,31],30,10)
    assert r['lead_steps']==18 and r['timely_lead_steps']==10
    assert r['pre_disturbance_alerts']==1 and r['post_onset_alerts']==1
    assert not episode_detection([3,30,31],30,10)['detected']
    assert episode_detection([],30,None)['lead_steps'] is None
    assert not episode_detection([3],None,None)['detected']


def test_full_episode_false_alarm_is_binary_and_misses_are_denominated():
    from failguard.detection_evaluation import episode_records, aggregate
    bundle={'scales':{s:1 for s in SIGNALS},'thresholds':{s:1 for s in (*SIGNALS,'combined')},
            'protocol':{'fixed_normalized_threshold':1,'cooldown_controls':2}}
    e={**episode('test',[0]*10+[3]*5), 'dataset':'test','case_id':'a','environment_seed':1,
       'first_event':None,'placement':False,'timeout_only':False,'family':'none','severity':'none',
       'success':True,'trigger_reached':False,'disturbance_step':None,'valid':[False]*15,'labels':[-1]*15}
    records=episode_records([e],bundle)
    r=next(r for r in records if r['method']=='calibrated' and r['detector']=='combined')
    assert r['alerts']==[10,12,14]
    summary=aggregate([r])
    assert summary['clean_reference_false_alarms']==1 and summary['clean_episode_false_alarm_rate']==1
    miss={**r,'physical':True,'clean_reference':False,'detected':False,'timely_detected':False,'lead_steps':None}
    assert aggregate([miss])['episode_sensitivity']==0


def test_passive_adapter_restores_alert_cooldown_and_underlying_monitor():
    from failguard.detector_runtime import DetectorMonitor
    from failguard.monitors import content_identity
    class Monitor:
        identity='frozen'
        base_policy_identity={'checkpoint_sha256':'base'}
        def reset(self): self.step=0
        def observe(self,o,a,t):
            assert t==self.step
            self.step+=1
            return {s:2 for s in SIGNALS}
        def get_state(self): return self.step
        def set_state(self,v): self.step=v
    bundle={'monitor_identity':'frozen','scales':{s:1 for s in SIGNALS},
            'thresholds':{s:1 for s in (*SIGNALS,'combined')},'protocol':{'cooldown_controls':3}}
    bundle['identity']=content_identity(bundle)
    m=DetectorMonitor(Monitor(),bundle); m.reset()
    assert m.observe(None,None,0)['alert_active']
    state=m.get_state()
    expected=[m.observe(None,None,t) for t in range(1,5)]
    m.set_state(state)
    assert expected==[m.observe(None,None,t) for t in range(1,5)]
    m.reset()
    assert m.observe(None,None,0)['alert_active']
