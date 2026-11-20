"""Experimental V2 placement option. Frozen V1 actions retain their guards."""

from copy import deepcopy
import numpy as np

from .monitors import content_identity
from .phases import geometry
from .recovery import RecoveryExecutor


def upright(observation, minimum_cosine):
    value=np.asarray(observation.detach().cpu().numpy() if hasattr(observation,'detach') else observation).reshape(-1)
    for q in (value[28:32],value[35:39]):
        if abs(np.linalg.norm(q)-1)>.001 or 1-2*(q[1]**2+q[2]**2)<minimum_cosine:
            return False
    return True


def progress_eligible(case, observation, phases, base_action):
    g=geometry(observation)
    held=(phases.ever_lifted and phases.holding_frames>=2 and g['source'][2]>.05
          and g['width']<.07 and np.linalg.norm(g['tcp']-g['source'])<.045)
    xy=np.linalg.norm((g['source']-g['target'])[:2])
    if case['trigger']=='transport_progress': return bool(held and xy<=.085)
    if case['trigger']=='release_progress':
        return bool(held and xy<=.035 and .035<=g['source'][2]-g['target'][2]<=.065
                    and base_action[-1]>0)
    return bool(held and xy<=.045)


class NearTargetExecutor(RecoveryExecutor):
    def __init__(self, frozen_config, behavior):
        self.behavior=deepcopy(behavior)
        super().__init__(frozen_config)
        if sum(behavior['stages'].values())!=behavior['duration'] or behavior['duration']!=54:
            raise ValueError('Placement option must reserve its full bounded duration')
        self.identity=content_identity({'frozen':self.identity,'lift_place':behavior})

    def _waypoints(self,g):
        offset=g['tcp']-g['source']
        height=max(self.behavior['safe_height'],float(g['tcp'][2])+.08)
        lift=np.r_[g['tcp'][:2],height]
        align=np.r_[g['target'][:2]+offset[:2],height]
        lower=np.r_[align[:2],g['target'][2]+.04+offset[2]+self.behavior['release_height_margin']]
        return offset,lift,align,lower

    def eligibility(self,observation,step):
        result=super().eligibility(observation,step)
        b=self.behavior; g=geometry(observation); remaining=200-step
        _,lift,align,lower=self._waypoints(g)
        low,high=np.array(self.config['workspace_low']),np.array(self.config['workspace_high'])
        reachable=all(np.all(v>=low) and np.all(v<=high)
                      for v in (g['source'],g['tcp'],g['target'],lift,align,lower))
        reason=('episode_ended' if remaining<=0 or self.aborted else
                'busy' if self.active else
                'intervention_limit' if self.interventions>=2 else
                'insufficient_budget' if remaining<b['duration'] else
                'unreachable' if not reachable else
                'source_not_raised' if not b['source_height_min']<g['source'][2]<=b['source_height_max'] else
                'target_not_on_table' if g['target'][2]>b['target_height_max'] else
                'source_below_target_corridor' if g['source'][2]-g['target'][2]<b['minimum_source_target_height'] else
                'source_not_near_target' if np.linalg.norm((g['source']-g['target'])[:2])>b['maximum_source_target_xy'] else
                'holding_proxy_absent' if g['width']>=b['maximum_gripper_width'] or
                    np.linalg.norm(g['tcp']-g['source'])>b['maximum_tcp_source_distance'] else
                'tcp_below_source' if g['tcp'][2]-g['source'][2]<b['minimum_tcp_source_vertical_offset'] else
                'pose_not_upright' if not upright(observation,b['minimum_upright_axis_cosine']) else None)
        result['lift_place']={'eligible':reason is None,'reason':reason,
                              'reserved_controls':min(b['duration'],max(0,remaining))}
        return result

    def start(self,name,observation,step,trigger):
        if name!='lift_place': return super().start(name,observation,step,trigger)
        choices=self.eligibility(observation,step)
        if not choices[name]['eligible']: raise ValueError('Ineligible lift_place action')
        g=geometry(observation); offset,lift,align,lower=self._waypoints(g)
        self.interventions+=1
        self.active={'name':name,'start_step':step,'trigger':trigger,'duration':0,'stage':'lift',
            'stage_controls':0,'eligibility':choices,'index':len(self.completed),
            'intervention_index':self.interventions,'target_anchor':g['target'].tolist(),
            'carry_offset':offset.tolist(),'lift_goal':lift.tolist(),'align_goal':align.tolist(),
            'lower_goal':lower.tolist(),'column_xy':None,'last_source':g['source'].tolist(),
            'stable_frames':0,'max_target_motion':0.}

    def guard_reason(self,observation):
        g=geometry(observation); a=self.active; b=self.behavior
        target_motion=np.linalg.norm(g['target']-a['target_anchor'])
        if target_motion>b['maximum_target_motion']: return 'target_moved'
        low,high=np.array(self.config['workspace_low']),np.array(self.config['workspace_high'])
        if any(np.any(v<low) or np.any(v>high) for v in (g['source'],g['target'],g['tcp'])):
            return 'observation_outside_workspace'
        if a['stage'] in ('lift','align','lower'):
            if not upright(observation,b['minimum_upright_axis_cosine']): return 'pose_tilted'
            if np.linalg.norm(g['tcp']-g['source']-a['carry_offset'])>b['maximum_carry_offset_drift']:
                return 'carry_offset_lost'
            if g['width']>=b['maximum_gripper_width'] or np.linalg.norm(g['tcp']-g['source'])>b['maximum_tcp_source_distance']:
                return 'holding_proxy_lost'
        if a['stage']=='align' and min(g['source'][2],g['tcp'][2])-g['target'][2]<b['minimum_transport_clearance']:
            return 'transport_clearance_lost'
        if a['stage'] in ('lower','release_retreat'):
            if (np.linalg.norm((g['source']-g['target'])[:2])>b['placement_column_radius']
                    or np.linalg.norm(g['tcp'][:2]-a['column_xy'])>.003):
                return 'placement_column_lost'
        return None

    def command(self,observation,base_action,step):
        if self.active is None or self.active['name']!='lift_place':
            return super().command(observation,base_action,step)
        if step!=self.next_step or not 0<=step<200: raise ValueError('Noncontiguous placement controls')
        g=geometry(observation); a=self.active
        reason=self.guard_reason(observation)
        if reason: a['guard_failure']=reason
        stage=a['stage']
        if a.get('guard_failure'):
            return np.r_[np.zeros(3),-1. if stage!='release_retreat' else 1.].astype(np.float32)
        target=np.array(a['lift_goal'] if stage=='lift' else a['align_goal'] if stage=='align' else
                        a['lower_goal'] if stage=='lower' else np.r_[a['column_xy'],a['lift_goal'][2]])
        if stage in ('lift','lower','release_retreat'):
            # No lateral correction anywhere below the transport corridor.
            target[:2]=g['tcp'][:2]
        low,high=np.array(self.config['workspace_low']),np.array(self.config['workspace_high'])
        if np.any(target<low) or np.any(target>high):
            a['guard_failure']='target_outside_workspace'
            target=g['tcp']
        return self._move(target,g['tcp'],1 if stage=='release_retreat' else -1)

    def after_step(self,observation,step,native_ended=False):
        if self.active is None or self.active['name']!='lift_place':
            return super().after_step(observation,step,native_ended)
        if step!=self.next_step: raise ValueError('Noncontiguous placement result')
        self.next_step+=1; a=self.active; b=self.behavior; g=geometry(observation)
        a['duration']+=1; a['stage_controls']+=1
        a['max_target_motion']=max(a['max_target_motion'],float(np.linalg.norm(g['target']-a['target_anchor'])))
        a['stable_frames']=(a['stable_frames']+1 if np.linalg.norm(g['source']-a['last_source'])<=b['proxy_motion_tolerance'] else 0)
        a['last_source']=g['source'].tolist()
        reason=a.get('guard_failure') or self.guard_reason(observation)
        done=reason is not None; complete=False; stage=a['stage']
        if not done and stage=='release_retreat':
            complete=bool(np.linalg.norm((g['source']-g['target'])[:2])<=b['proxy_xy_tolerance']
                and abs(g['source'][2]-g['target'][2]-.04)<=b['proxy_height_tolerance']
                and a['stable_frames']>=2 and g['width']>b['proxy_minimum_width'] and g['tcp'][2]>=.14)
            if complete: done=True; reason='observed_release_and_clearance_proxy'
        if not done and a['stage_controls']>=b['stages'][stage]:
            ready=(g['tcp'][2]>=a['lift_goal'][2]-.012 and
                   min(g['tcp'][2],g['source'][2])-g['target'][2]>=b['minimum_transport_clearance'] if stage=='lift' else
                   np.linalg.norm(g['tcp']-a['align_goal'])<.012 and
                   np.linalg.norm((g['source']-g['target'])[:2])<=b['placement_column_radius'] if stage=='align' else
                   np.linalg.norm(g['tcp']-a['lower_goal'])<.012 if stage=='lower' else False)
            if not ready: done=True; reason='stage_failed_'+stage
            else:
                a['stage']={'lift':'align','align':'lower','lower':'release_retreat'}[stage]
                a['stage_controls']=0
                if stage=='align':
                    a['column_xy']=g['tcp'][:2].tolist()
                    a['lower_goal'][:2]=a['column_xy']
        if not done and (native_ended or self.next_step>=200):
            done=True; reason='native_episode_ended' if native_ended else 'horizon'
        if done:
            a.update(end_step=step+1,primitive_completed=complete,reason=reason,
                return_to_policy=not native_ended and self.next_step<200,
                cost=self.config['intervention_cost']+a['duration']*self.config['control_cost'])
            result=deepcopy(a); self.completed.append(result); self.active=None
            return result
        return None
