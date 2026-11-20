"""M9 cold-snapshot branches with frozen policies, detectors and physical options."""

from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
import time
import traceback
import numpy as np
import torch

from . import snapshot
from .bc import policy_from_checkpoint
from .config import EpisodeConfig
from .demonstrations import file_hash
from .detection import AlertState, SIGNALS
from .detector_runtime import load_detector
from .disturbances import DisturbanceConfig, DisturbanceExperiment
from .evaluation import PHYSICAL, read_json, scenarios, planned_jobs, write_episode, validate_episode, verify_pair
from .phases import geometry
from .recovery import RecoveryExecutor, RecoverySession
from .recovery_mdp import ACTIONS, selector_features
from .recovery_selector import FrozenSelector, load_selector
from .recovery_dqn import QNetwork
from .rollout_dataset import physical_digest
from .runtime import write_json
from .simulation import make_env, environment_contract, seed_everything, json_value


def utc():
    return datetime.now(timezone.utc).isoformat()


def frozen_inputs():
    paths = set()
    def add(path):
        path = str(path).replace('\\','/')
        if path in paths: return
        paths.add(path)
        if Path(path).suffix == '.json':
            def visit(value):
                if isinstance(value, dict):
                    for v in value.values(): visit(v)
                elif isinstance(value, list):
                    for v in value: visit(v)
                elif isinstance(value, str) and Path(value).suffix in ('.json','.pt') and Path(value).is_file():
                    add(value)
            visit(read_json(path))
    for path in ('configs/evaluation_v1.json','configs/recovery_selector_v1.json','configs/detector_v1.json',
                 'configs/recovery_v1.json','configs/monitors_v1.json','configs/disturbances/protocol_v1.json',
                 'configs/rollouts_v1.json','configs/rollouts_nominal_supplement_v1.json',
                 'configs/rollouts_geometry_stress_v1.json','configs/placement_geometry_rule_v1.json',
                 'data/checkpoints/stackcube-bc-v1/policy.pt'):
        add(path)
    for seed in (0,1,2): add(f'experiments/recovery-rl/m8-v1-seed-{seed}/best.pt')
    for name in ('recovery','recovery_mdp','recovery_dqn','recovery_selector','bc','phases','events',
                 'disturbances','monitors','detection','detector_runtime','simulation','snapshot',
                 'evaluation','evaluation_runtime'):
        paths.add(f'src/failguard/{name}.py')
    paths.add('scripts/evaluate.py')
    return {p:file_hash(p) for p in sorted(paths)}


def freeze(output, settings_path='configs/evaluation_v1.json'):
    output = Path(output); output.mkdir(parents=True, exist_ok=False)
    settings = read_json(settings_path); cases = scenarios(settings); jobs = planned_jobs(settings,cases)
    if len(jobs) != settings['runtime_plan']['planned_episodes']:
        raise ValueError('Declared episode budget differs from job manifest')
    inputs = frozen_inputs()
    # Preserve every pre-existing result, model and setting independently of suite outputs.
    protected = {}
    for root in ('configs','experiments/results','experiments/recovery-rl'):
        for p in Path(root).rglob('*'):
            if p.is_file() and '__pycache__' not in p.parts and not p.name.startswith('milestone9'):
                protected[p.as_posix()] = file_hash(p)
    manifest = {'version':1,'frozen_at_utc':utc(),'settings':settings,'cases':cases,'jobs':jobs,
                'input_sha256':inputs,'protected_sha256':protected,'status':'frozen_before_m9_execution'}
    write_json(output/'manifest.json',manifest)
    for name in ('episodes','states','attempts'): (output/name).mkdir()
    print(json.dumps({'frozen':str(output/'manifest.json'),'cases':len(cases),'jobs':len(jobs),'inputs':len(inputs)}),flush=True)
    return manifest


def verify_frozen(manifest, root=None):
    corrections=read_json(Path(root)/'runtime-correction.json') if root and (Path(root)/'runtime-correction.json').exists() else None
    for path, expected in manifest['input_sha256'].items():
        if corrections and path in corrections['source_changes']:
            if path != 'src/failguard/evaluation_runtime.py': raise ValueError('Correction may only change the M9 runtime')
            change=corrections['source_changes'][path]
            if change['before'] != expected: raise ValueError('Correction does not match the original freeze')
            expected=change['after']
        if file_hash(path) != expected: raise ValueError(f'Frozen input changed: {path}')


def phase_eligible(experiment, observation):
    g = geometry(observation)
    if experiment.config.family == 'source_impulse':
        return bool(not experiment.phases.ever_held and g['source'][2] <= .03 and .035 < g['tcp'][2]
                    and g['width'] > .065 and np.linalg.norm(g['tcp']-g['source']) < .07)
    return bool(experiment.phases.holding_frames >= 2 and g['source'][2] > .05
                and experiment.phases.phase == 'lift')


class EvaluationRunner:
    def __init__(self, settings, render=False):
        self.settings = settings; self.rl = read_json('configs/recovery_rl_v1.json')
        saved = torch.load('data/checkpoints/stackcube-bc-v1/policy.pt',map_location='cpu',weights_only=False)
        self.policy = policy_from_checkpoint(saved)
        self.detector = load_detector('configs/detector_v1.json')
        self.executor = RecoveryExecutor(read_json('configs/recovery_v1.json'))
        self.session = RecoverySession(self.policy,self.executor,settings['selector_seed'])
        self.generator = np.random.default_rng(0)
        self.selectors = {1:load_selector()}
        for seed in settings['diagnostic_dqn_seeds']:
            state = torch.load(f'experiments/recovery-rl/m8-v1-seed-{seed}/best.pt',map_location='cpu',weights_only=False)
            network = QNetwork(); network.load_state_dict(state['agent']['online'])
            self.selectors[seed] = FrozenSelector(network)
        self.config = EpisodeConfig(task=settings['task'],controller=settings['controller'],render=render)
        self.env = make_env(self.config); self.env.reset(seed=0,options={'reconfigure':True})
        self.contract = environment_contract(self.env,self.config)
        if self.contract['id'] != saved['settings']['contract']['id']:
            raise ValueError('M9 differs from the frozen M8 controller/environment contract')
        self.base_sha = file_hash('data/checkpoints/stackcube-bc-v1/policy.pt')

    def reset(self, case):
        seed_everything(self.settings['policy_seed']); self.policy.reset(); self.detector.reset(); self.executor.reset()
        self.session.rng = np.random.default_rng(self.settings['selector_seed'])
        self.observation,_ = self.env.reset(seed=case['seed'],options={'reconfigure':True})
        self.experiment = DisturbanceExperiment(DisturbanceConfig(family=case['family'],
            severity='low' if case['severity']=='none' else case['severity'],seed=case['seed']))
        self.experiment.reset(self.observation)
        self.step = 0; self.pending = None; self.rows = []; self.done = False
        self.timing = {'policy_seconds':0.,'monitor_seconds':0.,'selector_seconds':0.,'physics_seconds':0.}
        self.activated = False; self.previous_action = None; self.completed = False; self.decisions = 0

    def capture(self):
        return {'snapshot':snapshot.capture(self.env,self.contract,self.generator,self.session,self.experiment,self.detector),
                'step':self.step,'pending':deepcopy(self.pending),'rows':deepcopy(self.rows),
                'timing':deepcopy(self.timing),'done':self.done}

    def restore(self, state, case):
        self.experiment = DisturbanceExperiment(DisturbanceConfig(family=case['family'],
            severity='low' if case['severity']=='none' else case['severity'],seed=case['seed']))
        self.observation = snapshot.restore(self.env,self.contract,self.generator,state['snapshot'],
                                            self.session,experiment=self.experiment,monitor=self.detector)
        self.restore_observation_delta=0.
        if state['rows']:
            captured=np.asarray(state['rows'][-1]['next_observation'],dtype=np.float32)
            self.restore_observation_delta=float(np.max(abs(self.observation.detach().cpu().numpy()-captured)))
            if self.restore_observation_delta > 1e-6:
                raise ValueError('Restored branch observation exceeds the declared numerical tolerance')
            # The snapshot contains a cached prediction and history for this exact causal observation.
            self.observation=torch.as_tensor(captured).clone()
        self.step=state['step']; self.pending=deepcopy(state['pending']); self.rows=deepcopy(state['rows'])
        self.timing=deepcopy(state['timing']); self.done=state['done']
        self.activated=False; self.previous_action=None; self.completed=False; self.decisions=0

    def prepare(self):
        if self.pending is None:
            started=time.perf_counter()
            with torch.inference_mode(): base=self.policy.act(self.observation).numpy()[0]
            self.timing['policy_seconds'] += time.perf_counter()-started
            started=time.perf_counter(); scores=self.detector.observe(self.observation,base,self.step)
            self.timing['monitor_seconds'] += time.perf_counter()-started
            self.pending=(base,scores)

    def advance(self, method, trigger_state, video_writer=None):
        self.prepare(); base,scores=self.pending
        removed_signal=method.removeprefix('without_') if method.removeprefix('without_') in SIGNALS else None
        used_scores=deepcopy(scores)
        retained=[s for s in SIGNALS if s != removed_signal]
        values=[scores['detector_scores'][s] for s in retained]
        fused=max(values) if all(v is not None for v in values) else None
        alert=trigger_state.observe(fused,self.step)
        if removed_signal:
            used_scores['detector_scores'][removed_signal]=None; used_scores[removed_signal]=None
        used_scores['detector_states']['combined']=alert
        used_scores['alert_active']=alert['alert']
        used_scores['detector_scores']['combined']=fused
        if method == 'oracle_fixed':
            self.activated |= any(e['type'] in PHYSICAL for e in self.experiment.labels.events)
        else:
            self.activated |= alert['alert']
        decision=None
        if self.activated and self.executor.active is None and method != 'no_recovery':
            choices=self.executor.eligibility(self.observation,self.step)
            mask=np.asarray([choices[a]['eligible'] for a in ACTIONS])
            if method.removeprefix('without_') in ACTIONS:
                mask[ACTIONS.index(method.removeprefix('without_'))]=False
            started=time.perf_counter()
            if method in ('fixed_retry','oracle_fixed'):
                action=ACTIONS.index(self.session.choose('fixed_retry',choices))
            elif method == 'random_valid':
                action=ACTIONS.index(self.session.choose('random_valid',choices))
            else:
                seed=int(method.rsplit('_',1)[-1]) if method.startswith('dqn_seed_') else self.settings['selected_dqn_seed']
                features=selector_features(self.observation,base,used_scores,self.detector.monitor.statistics,self.step,
                    self.executor.interventions,self.previous_action,self.completed,alert['cooldown_until'])
                action=self.selectors[seed].act(features,mask)
            self.timing['selector_seconds'] += time.perf_counter()-started
            decision={'action':ACTIONS[action],'mask':mask.tolist(),'trigger':'confirmed_failure' if method=='oracle_fixed' else 'detector_smdp'}
            self.executor.start(ACTIONS[action],self.observation,self.step,decision['trigger']); self.decisions+=1
        active=json_value(self.executor.active)
        selected=self.executor.command(self.observation,base,self.step)
        phase=self.experiment.phases.phase
        executed,disturbance=self.experiment.before_step(self.env,self.observation,selected,self.step)
        started=time.perf_counter(); following,_,term,trunc,info=self.env.step(executed)
        self.timing['physics_seconds'] += time.perf_counter()-started
        failures=self.experiment.after_step(following,selected,info,self.step,bool(trunc))
        result=self.executor.after_step(following,self.step,bool(term or trunc))
        if result:
            self.previous_action=result['name']; self.completed=result['primitive_completed']
            if result['return_to_policy']: self.policy.reset()
        self.done=bool(term or trunc or self.executor.aborted or self.step+1>=200)
        self.rows.append(json_value({'step':self.step,'observation':self.observation,'base_action':base,
            'selected_action':selected,'executed_action':executed,'next_observation':following,
            'success':bool(info['success']),'terminated':bool(term),'truncated':bool(trunc),'aborted':self.executor.aborted,
            'evaluator_info':info,'scores':scores,'used_alert':alert,'decision':decision,
            'phase':phase,'disturbance_event':disturbance,'failure_event':failures,
            'recovery':active,'primitive_result':result,'interventions':self.executor.interventions}))
        if video_writer: video_writer.append_data(self.env.render()[0].cpu().numpy())
        self.step+=1; self.observation=following; self.pending=None

    def branch_state(self, initial, case):
        self.restore(initial,case)
        trigger=AlertState(self.detector.bundle['thresholds']['combined'],20)
        while not self.done:
            self.prepare()
            if phase_eligible(self.experiment,self.observation): break
            self.advance('no_recovery',trigger)
        return self.capture()

    def run(self, case, job, initial, branch=None, video_writer=None):
        started=time.perf_counter(); state=branch if job['protocol']=='strict' else initial
        self.restore(state,case)
        start_step=self.step; branch_hash=physical_digest(state['snapshot']['physical_state'])
        threshold=self.detector.bundle['protocol']['fixed_normalized_threshold'] if job['method']=='fixed_threshold' else self.detector.bundle['thresholds']['combined']
        trigger=AlertState(threshold,self.detector.bundle['protocol']['cooldown_controls'])
        # Reconstruct only alert history, without advancing cached policy/detector rows.
        for row in self.rows: trigger.observe(row['scores']['detector_scores']['combined'],row['step'])
        reached=not self.done
        while not self.done: self.advance(job['method'],trigger,video_writer)
        summary={**case,'case_id':case['id'],'job_id':job['id'],'method':job['method'],'protocol':job['protocol'],
            'success':self.rows[-1]['success'],'controls':len(self.rows),'interventions':self.executor.interventions,
            'aborted':self.executor.aborted,'truncated':self.rows[-1]['truncated'],'decisions':self.decisions,
            'primitive_outcomes':self.executor.completed,'alerts':[r['step'] for r in self.rows if r['used_alert']['alert']],
            'experiment':self.experiment.summary(),'timing':self.timing,'episode_wall_seconds':time.perf_counter()-started,
            'initial_physical_sha256':physical_digest(initial['snapshot']['physical_state']),
            'branch_physical_sha256':branch_hash,'branch_step':start_step,
            'branch_reached':reached,'branch_executed':reached,'executed_continuation_controls':self.step-start_step,
            'restore_observation_max_abs_difference':self.restore_observation_delta,
            'contract_id':self.contract['id'],'base_sha256':self.base_sha,'budget':200,
            'scope':'oracle-assisted feasibility' if job['protocol']=='oracle' else 'deployed frozen controller'}
        data={'summary':json_value(summary),'controls':self.rows}
        validate_episode(data)
        return data

    def close(self): self.env.close()


def execute(output, resume=False):
    output=Path(output); manifest=read_json(output/'manifest.json'); verify_frozen(manifest,output)
    if (output/'run.json').exists() and not resume: raise FileExistsError('Use --resume for an existing M9 run')
    started=time.perf_counter(); runner=EvaluationRunner(manifest['settings'])
    write_json(output/'environment.json',{'contract':runner.contract,'started_at_utc':utc(),
        'torch_threads':torch.get_num_threads(),'startup_seconds':time.perf_counter()-started})
    completed=0; case_by_id={c['id']:c for c in manifest['cases']}; current=None
    try:
        for index,job in enumerate(manifest['jobs']):
            destination=output/'episodes'/f"{job['id']}.json.gz"
            if destination.exists():
                validate_episode(read_json(destination)); completed+=1; continue
            case=case_by_id[job['case_id']]
            if current != case['id']:
                initial_path=output/'states'/f"{case['id']}-initial.pt"
                if initial_path.exists(): initial=snapshot.load(initial_path)
                else:
                    runner.reset(case); initial=runner.capture(); snapshot.save(initial_path,initial)
                branch=None; current=case['id']
            if job['protocol']=='strict' and branch is None:
                branch_path=output/'states'/f"{case['id']}-branch.pt"
                if branch_path.exists(): branch=snapshot.load(branch_path)
                else:
                    branch=runner.branch_state(initial,case); snapshot.save(branch_path,branch)
            stamp=time.time_ns(); attempt=output/'attempts'/f"{job['id']}-{stamp}.json"
            write_json(attempt,{'status':'started','job':job,'at_utc':utc()})
            try:
                result=runner.run(case,job,initial,branch)
                write_episode(destination,result)
                baseline=output/'episodes'/f"{case['id']}--{job['protocol']}--no_recovery.json.gz"
                if baseline.exists() and job['protocol']!='oracle':
                    verify_pair(read_json(baseline),result,job['protocol']=='strict')
                write_json(attempt,{'status':'complete','job':job,'at_utc':utc(),'record_sha256':file_hash(destination)})
            except Exception:
                write_episode(output/'attempts'/f"{job['id']}-{stamp}-failed.json.gz",{'controls':runner.rows,'error':traceback.format_exc()})
                write_json(attempt,{'status':'error','job':job,'at_utc':utc(),'error':traceback.format_exc()})
                raise
            completed+=1
            write_json(output/'run.json',{'status':'running','completed':completed,'planned':len(manifest['jobs']),
                'last_job':job['id'],'process_seconds_this_invocation':time.perf_counter()-started})
            print(json.dumps({'completed':completed,'planned':len(manifest['jobs']),'job':job['id'],
                'success':result['summary']['success'],'controls':result['summary']['controls']}),flush=True)
        verify_frozen(manifest,output)
        write_json(output/'run.json',{'status':'complete','completed':completed,'planned':len(manifest['jobs']),
            'process_seconds_this_invocation':time.perf_counter()-started,'finished_at_utc':utc()})
    finally: runner.close()
