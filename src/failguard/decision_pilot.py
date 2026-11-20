"""Pure rules and accounting for the separate V2 development decision pilot."""

from itertools import combinations
import numpy as np

from .phases import geometry

ACTIONS = ('continue', 'realign', 'regrasp', 'abort')


def validate_protocol(p, forbidden_seeds=()):
    seeds = [s for c in p['categories'] for s in c['seeds']]
    g = p['geometry_selection']
    candidates = list(range(g['candidate_start'], g['candidate_start'] + g['candidate_count']))
    lo, hi = p['seed_interval']
    if (p['partition'] != 'v2-development' or lo < 200000 or hi >= 300000
            or len(set(seeds + candidates)) != len(seeds + candidates)
            or any(not lo <= s <= hi for s in seeds + candidates)
            or set(seeds+candidates).intersection(forbidden_seeds)
            or p['budget'] != 200 or p['max_states'] > 20
            or len(seeds) + g['take'] > p['max_states']
            or 6 * p['max_states'] + 8 > p['max_continuations']
            or p['max_continuations'] > 128):
        raise ValueError('Pilot split or continuation budget is invalid')


def verify_pairing(expected, actual):
    if expected != actual:
        raise ValueError('Physical/controller/monitor/policy/RNG pairing mismatch')


def geometry_selected(observation, rule):
    g = geometry(observation)
    distance = float(np.linalg.norm((g['source'] - g['target'])[:2]))
    return bool(rule['minimum_xy'] <= distance <= rule['maximum_xy']
                and (not rule['target_left'] or g['target'][0] < g['source'][0]))


def trigger_eligible(case, observation, phases, step):
    g = geometry(observation)
    held = (g['source'][2] > .05 and g['width'] < .07
            and np.linalg.norm(g['tcp'] - g['source']) < .05)
    if case['trigger'] == 'held_after_100':
        return bool(step >= 100 and held)
    if case['trigger'] == 'held_near_target':
        return bool(held and np.linalg.norm((g['source'] - g['target'])[:2]) < .045)
    if case['trigger'] == 'pregrasp':
        return bool(not phases.ever_held and g['source'][2] <= .03 and g['tcp'][2] > .035
                    and g['width'] > .065 and np.linalg.norm(g['tcp'] - g['source']) < .07)
    return bool(phases.holding_frames >= 2 and g['source'][2] > .05 and phases.phase == 'lift')


def rule_action(method, choices, step, reserve=90):
    if method == 'budget_aware' and 200 - step < reserve:
        return 'continue'
    return next(a for a in ('regrasp', 'realign', 'continue') if choices[a]['eligible'])


def causal_summary(observation, scores, step):
    g = geometry(observation)
    return {'remaining_controls': 200-step, 'source_height': float(g['source'][2]),
            'source_target_xy': float(np.linalg.norm((g['source']-g['target'])[:2])),
            'tcp_source_distance': float(np.linalg.norm(g['tcp']-g['source'])),
            'gripper_width': g['width'], 'phase': scores['monitor_phase'],
            'combined_risk': scores['detector_scores']['combined']}


def outcome(rows, start, primitives, aborted):
    success = bool(rows and rows[-1]['success'] and not aborted)
    attempts = sum(o['name'] in ('realign', 'regrasp') for o in primitives)
    # Ended native episodes can interrupt an option. Count starts, not completions.
    if rows:
        attempts = rows[-1]['interventions']
    controls = len(rows) - start
    return {'success': success, 'aborted': bool(aborted), 'controls': len(rows),
            'continuation_controls': controls, 'interventions': attempts,
            'cost': .001*controls + .05*attempts,
            'primitive_completed': sum(o['primitive_completed'] for o in primitives
                                       if o['name'] in ('realign','regrasp')),
            'failure_causes': [o['reason'] for o in primitives if not o['primitive_completed']],
            'end_cause': 'abort' if aborted else 'task_success' if success else
                         'horizon' if len(rows) >= 200 else 'native_termination'}


def analyze(protocol, states, records):
    primary = [r for r in records if not r.get('repeat_of')]
    by_state = {}
    for r in primary:
        by_state.setdefault(r['state_id'], {})[r['method']] = r
    categories = []
    for category in protocol['categories']:
        ss = [s for s in states if s['category'] == category['name'] and s['reached']]
        comparisons = []
        for a, b in combinations(ACTIONS[:-1], 2):
            pairs = [(s, by_state[s['id']][a], by_state[s['id']][b]) for s in ss
                     if a in by_state.get(s['id'], {}) and b in by_state.get(s['id'], {})]
            wins = [s['seed'] for s,x,y in pairs if x['success'] and not y['success']]
            losses = [s['seed'] for s,x,y in pairs if y['success'] and not x['success']]
            costs = [x['cost']-y['cost'] for _,x,y in pairs if x['success'] and y['success']]
            controls = [x['continuation_controls']-y['continuation_controls'] for _,x,y in pairs
                        if x['success'] and y['success']]
            comparisons.append({'a':a,'b':b,'eligible_pairs':len(pairs),'wins':wins,'losses':losses,
                                'joint_success_cost_differences':costs,
                                'joint_success_control_differences':controls,
                                'cost_wins_a':sum(d <= -.001*protocol['gate']['cost_controls_margin'] for d in costs),
                                'cost_wins_b':sum(d >= .001*protocol['gate']['cost_controls_margin'] for d in costs)})
        categories.append({'category':category['name'],'reached':len(ss),'comparisons':comparisons})
    witnesses = []
    gate = protocol['gate']
    def supported(c, reverse=False):
        wins, losses = (c['losses'], c['wins']) if reverse else (c['wins'], c['losses'])
        return (c['eligible_pairs'] >= gate['minimum_states_per_category']
                and len(wins) >= gate['minimum_wins'] and len(set(wins)) >= gate['minimum_winning_seeds']
                and len(losses) <= gate['maximum_losses'])
    for left, right in combinations(categories, 2):
        for x in left['comparisons']:
            y = next(c for c in right['comparisons'] if (c['a'],c['b']) == (x['a'],x['b']))
            if (supported(x) and supported(y,True)) or (supported(x,True) and supported(y)):
                witnesses.append({'categories':[left['category'],right['category']], 'actions':[x['a'],x['b']]})
    methods = {}
    for name in (*ACTIONS,'fixed_retry','budget_aware'):
        rr = [r for r in primary if r['method']==name]
        methods[name] = {'eligible_states':len(rr),'successes':sum(r['success'] for r in rr),
                         'mean_cost':float(np.mean([r['cost'] for r in rr])) if rr else None}
    baselines = []
    for s in states:
        rr = by_state.get(s['id'], {})
        if 'fixed_retry' in rr and 'budget_aware' in rr:
            x,y=rr['fixed_retry'],rr['budget_aware']
            baselines.append({'state_id':s['id'],'fixed_success':x['success'],'budget_success':y['success'],
                              'budget_minus_fixed_cost':y['cost']-x['cost'] if x['success'] and y['success'] else None})
    return {'decision':'GO' if witnesses else 'NO-GO', 'witnesses':witnesses, 'categories':categories,
            'methods':methods,'baseline_pairs':baselines,
            'qualification':'Development feasibility only; eligible-action denominators differ. No population efficacy claim.'}
