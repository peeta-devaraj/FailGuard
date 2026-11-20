from copy import deepcopy
import json
from pathlib import Path

import numpy as np
import pytest

from failguard.incremental_descent import IncrementalDescentExecutor, migrate_boundary
from failguard.near_target_recovery import NearTargetExecutor


def configs():
    return (json.loads(Path('configs/recovery_v1.json').read_text()),
            json.loads(Path('configs/v2_near_target_pilot.json').read_text())['behavior'],
            json.loads(Path('configs/v2_incremental_descent.json').read_text())['profile'])


def observation(z=.15,tcp_z=.16,x=0):
    a=np.zeros((1,48),np.float32); a[0,7:9]=.0225; a[0,18:21]=[x,0,tcp_z]
    a[0,25:28]=[0,0,z]; a[0,32:35]=[0,0,.02]; a[0,28]=a[0,35]=1
    return a


def active_executor():
    e=IncrementalDescentExecutor(*configs()); initial=observation(.065,.075)
    e.start('lift_place',initial,0,'test'); e.active.update(stage='lower',stage_controls=0,duration=24,
        column_xy=[0.,0.],last_source=[0,0,.15]); e.next_step=24
    return e


def test_large_descent_becomes_five_mm_target_without_xy_or_gripper_change():
    e=active_executor(); action=e.command(observation(),np.zeros(4),24)
    assert action==pytest.approx([0,0,-.05,-1])
    assert abs(action[2])*.1==pytest.approx(.005)


def test_near_goal_feedback_is_causal_and_never_commands_upward_motion():
    e=active_executor(); goal=e.active['lower_goal'][2]
    assert e.command(observation(goal-.01,goal),np.zeros(4),24)[2]==0
    assert e.command(observation(goal-.009,goal+.001),np.zeros(4),24)[2]==pytest.approx(-.008,abs=1e-6)


@pytest.mark.parametrize('guard',['column','tilt','target','carry'])
def test_original_guards_stop_incremental_descent(guard):
    e=active_executor(); a=observation()
    if guard=='column': a[0,18]=.0031
    elif guard=='tilt': a[0,28:32]=[.9238795,.3826834,0,0]
    elif guard=='target': a[0,32]=.0031
    else: a[0,27]-=.03
    assert not e.command(a,np.zeros(4),24)[:3].any()
    result=e.after_step(a,24)
    assert result is not None and not result['primitive_completed'] and e.interventions==1


def test_duration_is_registered_up_front_and_original_option_stays_54():
    frozen,behavior,profile=configs(); old=NearTargetExecutor(frozen,behavior)
    new=IncrementalDescentExecutor(frozen,behavior,profile)
    assert behavior['duration']==old.behavior['duration']==54
    assert new.behavior['duration']==106 and new.behavior['stages']['lower']==64
    a=observation(.065,.075)
    assert new.eligibility(a,94)['lift_place']['eligible']
    assert new.eligibility(a,95)['lift_place']['reason']=='insufficient_budget'
    new.interventions=2
    assert new.eligibility(a,0)['lift_place']['reason']=='intervention_limit'


def test_deadline_fails_without_extending_budget():
    e=active_executor(); e.active['stage_controls']=63; e.active['duration']=87; e.next_step=87
    e.command(observation(),np.zeros(4),87); result=e.after_step(observation(),87)
    assert result['reason']=='stage_failed_lower' and result['duration']==88


def test_lower_to_release_transition_uses_original_geometry_check():
    e=active_executor(); e.active['stage_controls']=63; e.active['duration']=87; e.next_step=87
    goal=e.active['lower_goal'][2]; a=observation(goal-.01,goal)
    assert e.after_step(a,87) is None
    assert e.active['stage']=='release_retreat' and e.active['stage_controls']==0


def test_boundary_migration_only_changes_version_and_reserved_time():
    e=active_executor(); old=e.get_state(); old['identity']=e.frozen_identity
    old['active']['eligibility']['lift_place']['reserved_controls']=54
    source={'snapshot':{'physical_state':{'x':[1,2,3]},'policy_state':{'executor':old}},'step':24}
    untouched=deepcopy(source); migrated=migrate_boundary(source,e)
    assert source==untouched and migrated['snapshot']['physical_state']==source['snapshot']['physical_state']
    restored=IncrementalDescentExecutor(*configs()); restored.set_state(migrated['snapshot']['policy_state']['executor'])
    assert restored.interventions==1 and restored.next_step==24
    assert np.array_equal(restored.command(observation(),np.zeros(4),24),e.command(observation(),np.zeros(4),24))
    bad=deepcopy(source); bad['step']=124; bad['snapshot']['policy_state']['executor']['next_step']=124
    bad['snapshot']['policy_state']['executor']['active']['start_step']=100
    with pytest.raises(ValueError): migrate_boundary(bad,e)


def test_full_descent_still_checks_source_column_workspace_and_action_bounds():
    e=active_executor(); a=observation(); a[0,25]=.0121
    e.active['carry_offset']=[-.0121,0,.01]
    assert not e.command(a,np.zeros(4),24)[:3].any()
    assert e.active['guard_failure']=='placement_column_lost'
    e=active_executor(); a=observation(); a[0,18]=.4
    assert not e.command(a,np.zeros(4),24)[:3].any()
