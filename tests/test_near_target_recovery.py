from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from failguard.near_target_recovery import NearTargetExecutor, progress_eligible
from failguard.recovery import RecoveryExecutor, RecoverySession


def configs():
    return (json.loads(Path('configs/recovery_v1.json').read_text()),
            json.loads(Path('configs/v2_near_target_pilot.json').read_text())['behavior'])


def obs(source=(.02,0,.065),target=(0,0,.02),tcp=(.02,0,.075),width=.045):
    x=np.zeros((1,48),np.float32); x[0,7:9]=width/2
    x[0,18:21]=tcp; x[0,25:28]=source; x[0,32:35]=target
    x[0,28]=x[0,35]=1.
    return x


def executor(): return NearTargetExecutor(*configs())


@pytest.mark.parametrize('step',[0,100,146,147,199])
def test_original_guards_and_priorities_are_unchanged(step):
    old=RecoveryExecutor(configs()[0]); new=executor()
    for x in (obs(),obs(source=(.02,0,.02)),obs(source=(.15,0,.02)),obs(tcp=(.4,0,.1))):
        before=old.eligibility(x,step); after=new.eligibility(x,step)
        assert {a:after[a] for a in before}==before
        assert RecoverySession(None,new).choose('fixed_retry',after)==RecoverySession(None,old).choose('fixed_retry',before)


def test_raised_option_reserves_54_controls_and_counts_attempts():
    e=executor(); x=obs()
    assert e.eligibility(x,146)['lift_place']['eligible']
    assert e.eligibility(x,147)['lift_place']['reason']=='insufficient_budget'
    e.next_step=146; e.start('lift_place',x,146,'test')
    assert e.interventions==1
    assert e.eligibility(x,146)['lift_place']['reason']=='busy'
    e.active=None; e.interventions=2
    assert e.eligibility(x,100)['lift_place']['reason']=='intervention_limit'
    with pytest.raises(ValueError): e.start('lift_place',x,100,'test')


@pytest.mark.parametrize('x,reason',[(obs(source=(.02,0,.02)),'source_not_raised'),
    (obs(width=.08),'holding_proxy_absent'),(obs(tcp=(.4,0,.1)),'unreachable'),
    (obs(source=(.15,0,.065),tcp=(.15,0,.075)),'source_not_near_target')])
def test_invalid_states_do_not_enable_near_target_recovery(x,reason):
    assert executor().eligibility(x,0)['lift_place']['reason']==reason


def test_lift_is_vertical_closed_and_bounded_without_pose_assignment():
    e=executor(); x=obs(); original=x.copy(); e.start('lift_place',x,0,'test')
    command=e.command(x,np.zeros(4),0)
    assert np.array_equal(x,original)
    assert np.array_equal(command[:2],np.zeros(2)) and command[2]>0 and command[3]==-1
    assert np.linalg.norm(command[:3])<=.500001


@pytest.mark.parametrize('stage',['lower','release_retreat'])
def test_placement_corridor_has_no_horizontal_motion(stage):
    e=executor(); x=obs(source=(0,0,.065),tcp=(0,0,.075)); e.start('lift_place',x,0,'test')
    e.active.update(stage=stage,column_xy=[0.,0.])
    command=e.command(x,np.zeros(4),0)
    assert command[0]==command[1]==0
    moved=obs(source=(.02,0,.065),tcp=(0,0,.075))
    stopped=e.command(moved,np.zeros(4),0)
    assert e.active['guard_failure']=='placement_column_lost'
    assert not stopped[:3].any()


def test_alignment_rejects_transport_below_clearance():
    e=executor(); x=obs(); e.start('lift_place',x,0,'test'); e.active['stage']='align'
    assert not e.command(x,np.zeros(4),0)[:3].any()
    assert e.active['guard_failure']=='transport_clearance_lost'


def test_target_movement_and_lost_carry_stop_the_attempt():
    e=executor(); x=obs(); e.start('lift_place',x,0,'test')
    moved=obs(target=(.004,0,.02)); e.command(moved,np.zeros(4),0)
    result=e.after_step(moved,0)
    assert result['reason']=='target_moved' and not result['primitive_completed']
    assert e.interventions==1
    e=executor(); e.start('lift_place',x,0,'test')
    slipped=obs(source=(.02,0,.03)); e.command(slipped,np.zeros(4),0)
    assert e.active['guard_failure']=='carry_offset_lost'


def test_active_option_state_round_trips_without_losing_budget_or_command():
    e=executor(); x=obs(); e.start('lift_place',x,0,'test'); e.active['duration']=4
    e.active['stage_controls']=4; e.next_step=4
    state=deepcopy(e.get_state()); restored=executor(); restored.set_state(state)
    assert restored.interventions==1 and restored.next_step==4
    assert restored.active==e.active
    assert np.array_equal(restored.command(x,np.zeros(4),4),e.command(x,np.zeros(4),4))


def test_native_end_does_not_fabricate_primitive_completion():
    e=executor(); x=obs(); e.start('lift_place',x,0,'test')
    result=e.after_step(x,0,native_ended=True)
    assert not result['primitive_completed'] and result['reason']=='native_episode_ended'


def test_progress_triggers_are_reachable_before_absolute_late_time():
    phases=SimpleNamespace(ever_lifted=True,holding_frames=3)
    x=obs(); base=np.array([0,0,0,1.])
    for trigger in ('transport_progress','near_target','release_progress'):
        assert progress_eligible({'trigger':trigger},x,phases,base)
    assert not progress_eligible({'trigger':'release_progress'},x,phases,-base)
    phases.ever_lifted=False
    assert not progress_eligible({'trigger':'transport_progress'},x,phases,base)


def test_full_observed_path_completes_without_native_success_information():
    e=executor(); current=obs(); e.start('lift_place',current,0,'test'); result=None
    for step in range(54):
        stage=e.active['stage']; command=e.command(current,np.zeros(4),step)
        assert np.linalg.norm(command[:3])<=.500001
        following=(obs(source=(.02,0,.15),tcp=(.02,0,.16)) if stage=='lift' else
                   obs(source=(0,0,.15),tcp=(0,0,.16)) if stage=='align' else
                   obs(source=(0,0,.064),tcp=(0,0,.074)) if stage=='lower' else
                   obs(source=(0,0,.06),tcp=(0,0,.16),width=.08))
        result=e.after_step(following,step,native_ended=False); current=following
        if result: break
    assert result['primitive_completed'] and result['duration']<=54
    assert result['reason']=='observed_release_and_clearance_proxy' and e.interventions==1


def test_unresponsive_physics_fails_at_stage_deadline_without_extra_budget():
    e=executor(); x=obs(); e.start('lift_place',x,0,'test'); result=None
    for step in range(12):
        e.command(x,np.zeros(4),step); result=e.after_step(x,step)
    assert result['reason']=='stage_failed_lift' and not result['primitive_completed']
    assert result['duration']==12 and e.interventions==1 and e.next_step==12


def test_tilt_and_tcp_below_source_are_rejected_before_descent():
    e=executor(); tilted=obs(); tilted[0,28:32]=[.9238795,.3826834,0,0]
    assert e.eligibility(tilted,0)['lift_place']['reason']=='pose_not_upright'
    below=obs(tcp=(.02,0,.06))
    assert e.eligibility(below,0)['lift_place']['reason']=='tcp_below_source'
