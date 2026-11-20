"""Bounded physical recovery state machine using declared state geometry only."""

from copy import deepcopy
import numpy as np
from .phases import geometry
from .monitors import content_identity


class RecoveryExecutor:
    def __init__(self, config):
        self.config = deepcopy(config)
        if config['budget'] != 200 or config['max_interventions'] != 2:
            raise ValueError('Recovery requires the frozen 200-control/two-intervention contract')
        self.identity = content_identity(config)
        self.reset()

    def reset(self):
        self.interventions = 0
        self.active = None
        self.completed = []
        self.next_step = 0
        self.aborted = False

    def eligibility(self, observation, step):
        g = geometry(observation)
        remaining = 200 - step
        low, high = np.array(self.config['workspace_low']), np.array(self.config['workspace_high'])
        reachable = all(np.all(v >= low) and np.all(v <= high) for v in (g['source'], g['tcp'], g['target']))
        ground = g['source'][2] <= .045
        clearance = np.linalg.norm((g['source']-g['target'])[:2]) >= self.config['target_clearance']
        result = {}
        for name, limit in self.config['durations'].items():
            reason = ('episode_ended' if remaining <= 0 or self.aborted else
                      'busy' if self.active else
                      'intervention_limit' if name in ('realign','regrasp') and self.interventions >= 2 else
                      'insufficient_budget' if remaining < limit and name in ('realign','regrasp') else
                      'unreachable' if name in ('realign','regrasp') and not reachable else
                      'source_not_grounded' if name in ('realign','regrasp') and not ground else
                      'target_collision_risk' if name == 'regrasp' and not clearance else None)
            result[name] = {'eligible': reason is None, 'reason': reason, 'reserved_controls': min(limit,max(0,remaining))}
        return result

    def start(self, name, observation, step, trigger):
        choices = self.eligibility(observation, step)
        if name not in choices or not choices[name]['eligible']:
            raise ValueError('Ineligible recovery action')
        g = geometry(observation)
        if name in ('realign','regrasp'): self.interventions += 1
        height = min(.29, max(self.config['safe_height'], float(g['tcp'][2])+.1))
        self.active = {'name':name, 'start_step':step, 'trigger':trigger, 'duration':0,
                       'stage':'release' if name == 'regrasp' else name,
                       'stage_controls':0, 'height':height, 'start_tcp':g['tcp'].tolist(),
                       'eligibility':choices, 'index':len(self.completed),
                       'intervention_index':self.interventions if name in ('realign','regrasp') else None}

    def _move(self, target, tcp, gripper):
        command = 8 * (np.asarray(target)-tcp)
        length = np.linalg.norm(command)
        bound = self.config['max_translation_command_norm']
        if length > bound: command *= bound/length
        return np.r_[command, gripper].astype(np.float32)

    def command(self, observation, base_action, step):
        if step != self.next_step or not 0 <= step < 200:
            raise ValueError('Recovery controls must be contiguous within the shared budget')
        g = geometry(observation)
        if self.active is None: return np.asarray(base_action, dtype=np.float32).copy()
        a = self.active; name, stage = a['name'], a['stage']
        if name == 'continue': return np.asarray(base_action,dtype=np.float32).copy()
        if name == 'abort': return np.array([0,0,0,np.clip(g['width']/.04-1,-1,1)],dtype=np.float32)
        if name == 'realign' or stage == 'retract':
            target = np.array(a['start_tcp']); target[2] = a['height']
        elif stage == 'release': target = g['tcp']
        elif stage == 'hover': target = np.r_[g['source'][:2],a['height']]
        elif stage in ('descend','close'): target = np.r_[g['source'][:2],max(.018,g['source'][2])]
        else: target = np.r_[g['source'][:2],.12]
        if name == 'regrasp' and stage in ('descend','close'):
            if (np.linalg.norm((g['source']-g['target'])[:2]) < self.config['target_clearance']
                    or np.linalg.norm((g['tcp']-g['source'])[:2]) > .025):
                a['guard_failure'] = 'unsafe_descent_geometry'
                target = g['tcp']
        low, high = np.array(self.config['workspace_low']), np.array(self.config['workspace_high'])
        if np.any(target < low) or np.any(target > high):
            a['guard_failure'] = 'target_outside_workspace'; target = g['tcp']
        return self._move(target,g['tcp'],-1 if stage in ('close','lift') else 1)

    def after_step(self, observation, step, native_ended=False):
        if step != self.next_step: raise ValueError('Unexpected recovery result step')
        self.next_step += 1
        if self.active is None: return None
        a = self.active; a['duration'] += 1; a['stage_controls'] += 1
        g = geometry(observation); name = a['name']; stage = a['stage']
        done, success, reason = False, False, None
        if a.get('guard_failure'): done, reason = True, a['guard_failure']
        elif name == 'abort': done, success, reason = True, True, 'safe_abort'; self.aborted = True
        elif name == 'continue': done = a['duration'] >= 10 or self.next_step>=200; success = done; reason = 'continue_interval'
        elif name == 'realign':
            done = a['duration'] >= 16
            success = done and g['tcp'][2] >= a['height']-.02 and g['width'] > .065
            reason = 'retracted_open' if success else 'retraction_incomplete'
        else:
            limits = {'release':4,'retract':12,'hover':12,'descend':12,'close':8,'lift':10}
            ready = {'release':g['width']>.065,
                'retract':g['tcp'][2]>=a['height']-.012,
                'hover':np.linalg.norm(g['tcp']-np.r_[g['source'][:2],a['height']])<.012,
                'descend':np.linalg.norm(g['tcp']-g['source'])<.015,
                'close':a['stage_controls']>=8,
                'lift':g['source'][2]>.055 and np.linalg.norm(g['tcp']-g['source'])<.05 and g['width']<.07}[stage]
            if a['stage_controls'] >= limits[stage]:
                if not ready: done, reason = True, 'stage_failed_'+stage
                elif stage == 'lift': done, success, reason = True, True, 'observed_lift_proxy'
                else:
                    a['stage'] = {'release':'retract','retract':'hover','hover':'descend','descend':'close','close':'lift'}[stage]
                    a['stage_controls'] = 0
        if not done and (native_ended or self.next_step >= 200):
            done, reason = True, 'episode_ended'
        if done:
            a.update(end_step=step+1, primitive_completed=bool(success), reason=reason,
                return_to_policy=name not in ('continue','abort') and not native_ended and self.next_step<200,
                cost=(self.config['intervention_cost'] if name in ('realign','regrasp') else 0)+a['duration']*self.config['control_cost'])
            result = deepcopy(a); self.completed.append(result); self.active = None
            return result
        return None

    def get_state(self):
        return deepcopy({'identity':self.identity, 'interventions':self.interventions, 'active':self.active,
                         'completed':self.completed,'next_step':self.next_step,'aborted':self.aborted})

    def set_state(self, state):
        if state['identity'] != self.identity: raise ValueError('Recovery snapshot configuration differs')
        for key in ('interventions','active','completed','next_step','aborted'): setattr(self,key,deepcopy(state[key]))


class RecoverySession:
    """Snapshot-compatible policy session. Restoration itself never counts as recovery."""
    def __init__(self, policy, executor, seed=731):
        self.policy, self.executor = policy, executor
        self.rng = np.random.default_rng(seed)

    def choose(self, method, choices):
        valid = [name for name,item in choices.items() if item['eligible']]
        if method == 'fixed_retry':
            return next((name for name in ('regrasp','realign','continue') if name in valid),None)
        if method == 'random_valid': return str(self.rng.choice(valid)) if valid else None
        if method == 'no_recovery': return None
        raise ValueError('Unknown baseline')

    def get_state(self):
        return {'base':self.policy.get_state(),'executor':self.executor.get_state(),
                'selector_rng':deepcopy(self.rng.bit_generator.state)}

    def set_state(self, state):
        self.policy.set_state(state['base']); self.executor.set_state(state['executor'])
        self.rng.bit_generator.state = deepcopy(state['selector_rng'])
