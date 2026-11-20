"""Versioned experimental descent profile. All inherited safety guards remain."""

from copy import deepcopy
import numpy as np

from .monitors import content_identity
from .near_target_recovery import NearTargetExecutor


class IncrementalDescentExecutor(NearTargetExecutor):
    def __init__(self,frozen_config,frozen_behavior,profile):
        super().__init__(frozen_config,frozen_behavior)
        self.frozen_identity=self.identity
        self.profile=deepcopy(profile)
        if (profile['maximum_target_step_metres']!=.005 or profile['maximum_normalized_descent']!=.05
                or profile['controller_metres_per_normalized_unit']!=.1
                or profile['lower_controls']!=64 or profile['option_controls']!=106
                or sum(self.behavior['stages'].values())!=54):
            raise ValueError('Incremental profile differs from its fixed physical/control budget')
        self.behavior['stages']['lower']=profile['lower_controls']
        self.behavior['duration']=profile['option_controls']
        assert sum(self.behavior['stages'].values())==self.behavior['duration']
        self.identity=content_identity({'frozen_behavior':self.frozen_identity,'descent_profile':profile})

    def command(self,observation,base_action,step):
        action=super().command(observation,base_action,step)
        if self.active and self.active['name']=='lift_place' and self.active['stage']=='lower':
            # Parent evaluates every unchanged guard before producing this action.
            action=np.asarray(action).copy()
            action[2]=np.clip(action[2],-self.profile['maximum_normalized_descent'],0.)
        return action


def migrate_boundary(state,executor):
    """Copy a trusted V2-03 boundary; only version/reservation metadata changes."""
    result=deepcopy(state); old=result['snapshot']['policy_state']['executor']
    if old['identity']!=executor.frozen_identity: raise ValueError('Wrong source recovery version')
    option=old['active']
    if (option is None or option['name']!='lift_place' or option['stage']!='lower'
            or option['stage_controls']!=0 or option['duration']!=24
            or old['next_step']!=result['step'] or old['interventions']!=1):
        raise ValueError('Not a saved first-lowering boundary')
    if option['start_step']+executor.behavior['duration']>200:
        raise ValueError('New option reservation exceeds the original episode horizon')
    old['identity']=executor.identity
    option['eligibility']['lift_place']['reserved_controls']=executor.behavior['duration']
    return result
