"""Run and account for the approved P1 study using the frozen simulator."""

import time

START_WALL = time.perf_counter()
START_CPU = time.process_time()

import errno
import gzip
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import sys
import traceback
from collections import Counter
from datetime import datetime, timezone

os.environ["CUDA_VISIBLE_DEVICES"] = ""
for variable in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[variable] = "1"
if hasattr(os, "sched_getaffinity"):
    os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})

import numpy as np
import torch
from mani_skill.utils.structs.pose import Pose

from failguard.detection import AlertState, episode_threshold
from failguard.evaluation import PHYSICAL as PHYSICAL_EVENTS
from failguard.evaluation_runtime import EvaluationRunner
from failguard.opportunity_window import disturbance_complete
from failguard.phases import geometry
from failguard.simulation import json_value

sys.path.insert(0, str(Path("scripts").resolve()))
from pilot_v2_decisions import component_hashes, max_difference

ROOT = Path(__file__).resolve().parent
TRIGGERS = ("frozen", "phase_geometry", "classifier", "volatility")
SIGNALS = {"frozen": "combined", "classifier": "failure_classifier_score", "volatility": "volatility_score"}
SELECTORS = ("fixed_priority", "geometry")
PHYSICAL = ("regrasp", "realign")
DELAYS = (0, 2, 5, 10, 20)
HISTORY_FIELDS = ("observation", "base_action", "selected_action", "executed_action",
                  "next_observation", "scores", "success", "terminated", "truncated",
                  "evaluator_info", "failure_event", "disturbance_event")


class IntegrityError(RuntimeError):
    def __init__(self, message, details=None):
        super().__init__(message)
        self.details = details


class Blocked(RuntimeError):
    pass


def require(predicate, message, details=None):
    if not predicate:
        raise IntegrityError(message, details)


def now():
    return datetime.now(timezone.utc).isoformat()


def read(path):
    return json.loads(path.read_bytes())


def encoded(value):
    return json.dumps(json_value(value), sort_keys=True, allow_nan=False, separators=(",", ":")).encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def file_digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def append(name, value):
    with (ROOT / name).open("ab") as stream:
        stream.write(encoded(value) + b"\n")


def write(name, value):
    with (ROOT / name).open("xb") as stream:
        stream.write(encoded(value) + b"\n")


def elapsed():
    return {"wall_seconds": time.perf_counter() - START_WALL, "cpu_seconds": time.process_time() - START_CPU}


class Budget:
    def __init__(self, caps, implementation):
        self.caps = caps
        self.implementation = implementation
        self.slots = self.primary = self.retries = self.controls = 0
        self.runtime = None

    def totals(self):
        return {"slots": self.slots, "primary_slots": self.primary, "retry_slots": self.retries,
                "native_controls": self.controls, **elapsed()}

    def clock_guard(self):
        clock = elapsed()
        if clock["wall_seconds"] >= self.caps["wall_hours"] * 3600 or clock["cpu_seconds"] >= self.caps["cpu_hours"] * 3600:
            raise Blocked("Wall or CPU budget exhausted")

    def step(self, native, action):
        self.clock_guard()
        if self.controls >= self.caps["controls"]:
            raise Blocked("Simulator control cap exhausted")
        self.controls += 1
        return native(action)

    def run(self, stage, case, arm, operation):
        for retry in (False, True):
            self.clock_guard()
            if self.slots >= self.caps["slots"]:
                raise Blocked("Episode slot cap exhausted")
            if retry and self.retries >= self.caps["retries"]:
                raise Blocked("Technical retry cap exhausted")
            if not retry and self.primary >= self.caps["primary_slots"]:
                raise Blocked("Primary slot cap exhausted")
            self.slots += 1
            self.primary += int(not retry)
            self.retries += int(retry)
            job = {"slot": self.slots, "stage": stage, "case": case["id"], "arm": arm,
                   "retry": retry, "implementation_sha256": self.implementation, "runtime": self.runtime}
            start = self.totals()
            append("attempts.jsonl", {**job, "status": "started", "utc": now(), **start})
            try:
                result, rows, captures = operation()
                if rows is not None:
                    data = gzip.compress(encoded({"summary": result, "controls": rows}), compresslevel=1, mtime=0)
                    name = f"traces/{self.slots:04d}.json.gz"
                    (ROOT / name).write_bytes(data)
                    result.update(trace=name, trace_file_sha256=digest(data))
                append("records.jsonl", {**result, **job})
                self.finish(job, start, "completed", {"trace_file_sha256": result["trace_file_sha256"]})
                self.clock_guard()
                return result, rows, captures
            except (Exception, KeyboardInterrupt) as error:
                self.finish(job, start, "stopped" if isinstance(error, (IntegrityError, Blocked)) else "error",
                            {"error": str(error), "details": getattr(error, "details", None)})
                transient = isinstance(error, OSError) and error.errno in (errno.EAGAIN, errno.EINTR, errno.ETIMEDOUT)
                if retry or not transient:
                    raise
        raise AssertionError("Unreachable retry state")

    def finish(self, job, start, status, extra):
        total = self.totals()
        append("attempts.jsonl", {**job, "status": status, "utc": now(), **total, **extra,
                                 "controls_this_slot": total["native_controls"] - start["native_controls"],
                                 "wall_seconds_this_slot": total["wall_seconds"] - start["wall_seconds"],
                                 "cpu_seconds_this_slot": total["cpu_seconds"] - start["cpu_seconds"]})


def hold(g):
    return g["width"] < .07 and np.linalg.norm(g["tcp"] - g["source"]) < .045


def phase_score(current, previous, reset_xy, prior_gripper, ever_held):
    if not ever_held:
        return float(current["source"][2] <= .030
                     and np.linalg.norm(current["tcp"] - current["source"]) <= .100
                     and np.linalg.norm(current["source"][:2] - reset_xy) >= .025)
    return float(previous is not None and not hold(current) and not hold(previous) and prior_gripper <= 0
                 and np.linalg.norm((current["source"] - current["target"])[:2]) > .045)


def signal(name, row):
    if name == "phase_geometry":
        return row["phase_geometry_score"]
    return row["scores"]["detector_scores"][SIGNALS[name]]


def alert_steps(name, threshold, rows):
    state = AlertState(threshold, 20)
    return [row["step"] for row in rows if state.observe(signal(name, row), row["step"])["alert"]]


def choose(available, selector, g):
    if selector == "geometry" and len(available) == 2:
        if np.linalg.norm((g["tcp"] - g["source"])[:2]) > .040 or np.linalg.norm((g["source"] - g["target"])[:2]) < .085:
            return "realign"
    return available[0]


class Runner(EvaluationRunner):
    def __init__(self, budget):
        settings = read(Path("configs/evaluation_v1.json"))
        settings["diagnostic_dqn_seeds"] = []
        super().__init__(settings)
        self.budget = budget
        self.combined = self.detector.bundle["thresholds"]["combined"]
        native_step = self.env.step
        self.env.step = lambda action: self.budget.step(native_step, action)
        self.original_command = self.executor.command
        self.executor.command = self.audited_command
        self.case = None
        self.arm = None

    def audited_command(self, observation, base_action, step):
        active = self.executor.active
        if active and active["name"] in PHYSICAL:
            require(active["eligibility"][active["name"]]["eligible"],
                    "Physical primitive started while ineligible", {"case": self.case, "arm": self.arm, "step": step})
        action = self.original_command(observation, base_action, step)
        if active and active.get("guard_failure"):
            stationary = bool(np.all(action[:3] == 0))
            rejected_close = active["stage"] == "close" and action[-1] < 0
            require(stationary and not rejected_close, "Frozen primitive proposed a command rejected by its guard",
                    {"case": self.case, "arm": self.arm, "step": step, "primitive": json_value(active),
                     "selected_action": action.tolist(), "observation": json_value(observation),
                     "dispatched": False})
        require(self.executor.interventions <= 2 and 0 <= step < 200, "Episode budget violation")
        require(np.isfinite(action).all() and np.max(np.abs(action)) <= 1, "Invalid normalized control")
        return action

    def initial(self, case):
        self.reset(case)
        if case["layout"] == "shifted":
            base = self.env.unwrapped
            cube = base.cubeA
            positions = ((-.09, -.14), (.09, -.14), (.09, .14), (-.09, .14))
            offset = case["seed"] % 4
            target = base.cubeB.pose.p[0, :2].tolist()
            point = next((xy for xy in positions[offset:] + positions[:offset]
                          if math.dist(xy, target) >= .065), None)
            require(point is not None, "Registered layout has no valid source position", case)
            xyz = cube.pose.p.clone()
            xyz[0, :2] = xyz.new_tensor(point)
            cube.set_pose(Pose.create_from_pq(xyz, cube.pose.q))
            self.observation = base.get_obs()
            self.experiment.reset(self.observation)
        return self.capture_checked()

    def capture_checked(self):
        state = self.capture()
        state["expected_observation"] = self.observation.detach().cpu().numpy().copy()
        state["components"] = component_hashes(state)
        return state

    def restore_checked(self, state, case):
        self.restore(state, case)
        direct = self.env.unwrapped.get_obs().detach().cpu().numpy()
        difference = float(np.max(np.abs(direct - state["expected_observation"])))
        require(difference <= 1e-6, "Restored observation exceeds tolerance", {"case": case, "delta": difference})
        restored = self.capture()
        observed = component_hashes(restored)
        physical_delta = max_difference(restored["snapshot"]["physical_state"], state["snapshot"]["physical_state"])
        mismatches = sorted(k for k, old in state["components"].items()
                            if k != "physical_state" and observed[k] != old)
        require(physical_delta <= 1e-6 and not mismatches, "Snapshot components differ after restore",
                {"case": case, "keys": mismatches, "physical_max_abs_delta": physical_delta})
        self.observation = torch.as_tensor(state["expected_observation"]).clone()
        return max(difference, self.restore_observation_delta)

    def execute(self, case, arm, state=None, *, name=None, threshold=None, selector=None,
                due=None, forced=None, capture_anchor=False, capture_decision=False, paired=None, anchor=None):
        self.case = case
        self.arm = arm
        if state is None:
            state = self.initial(case)
        delta = self.restore_checked(state, case)
        initial_step = self.step
        initial_components = state["components"]
        if self.rows:
            reset_xy = geometry(self.rows[0]["observation"])["source"][:2]
        else:
            reset_xy = geometry(self.observation)["source"][:2]
        exact = arm == "frozen_fixed_retry"
        combined = AlertState(self.combined, 20)
        trigger = AlertState(threshold, 20) if name else None
        activation = None
        onset_of_eligibility = None
        captures = {}
        decisions = [row["step"] for row in self.rows
                     if row["decision"] and row["decision"]["action"] in PHYSICAL]
        for row in self.rows:
            combined.observe(signal("frozen", row), row["step"])
            if trigger and trigger.observe(signal(name, row), row["step"])["alert"] and activation is None:
                activation = max(row["step"], anchor) if anchor is not None else row["step"]
        while not self.done:
            self.prepare()
            if capture_anchor and "anchor" not in captures:
                completion = disturbance_complete(self.experiment.config.to_dict(), self.experiment.onset)
                if self.step == completion:
                    captures["anchor"] = self.capture_checked()
                    delta = max(delta, self.restore_checked(captures["anchor"], case))
            current = geometry(self.observation)
            previous = geometry(self.rows[-1]["observation"]) if self.rows else None
            prior_gripper = self.rows[-1]["base_action"][-1] if self.rows else 0.
            current_signal = phase_score(current, previous, reset_xy, prior_gripper, self.experiment.phases.ever_held)
            row_input = {"scores": self.pending[1], "phase_geometry_score": current_signal}
            emitted = bool(trigger and trigger.observe(signal(name, row_input), self.step)["alert"])
            if activation is None and (emitted or (due is not None and self.step >= due)):
                activation = self.step
            decision = None
            if selector and activation is not None and self.executor.active is None:
                legal = self.executor.eligibility(self.observation, self.step)
                available = [action for action in PHYSICAL if legal[action]["eligible"]]
                if available:
                    if not decisions:
                        onset_of_eligibility = self.step
                        if capture_decision:
                            captures["decision"] = self.capture_checked()
                            captures["eligible"] = available
                        if forced is not None:
                            require(forced in available, "Forced first action is ineligible after restore",
                                    {"case": case, "arm": arm, "available": available, "step": self.step})
                    action = forced if forced and not decisions else choose(available, selector, current)
                    decision = {"action": action, "eligible": available, "trigger": "p1_causal_scheduler"}
                    self.executor.start(action, self.observation, self.step, "p1_causal_scheduler")
                    decisions.append(self.step)
            self.advance("fixed_retry" if exact else "no_recovery", combined)
            row = self.rows[-1]
            row["phase_geometry_score"] = current_signal
            row["p1_trigger_alert"] = emitted
            if decision is not None:
                row["decision"] = decision
            if paired is not None:
                require(not row["disturbance_event"], "Disturbance re-executed after the shared anchor", case)
                if not decisions:
                    t = row["step"]
                    require(t < len(paired) and all(row[k] == paired[t][k] for k in HISTORY_FIELDS),
                            "Common history differs before the first physical action", {"case": case, "arm": arm, "step": t})
        require(bool(self.rows), "Empty registered episode", case)
        require(self.step == len(self.rows) <= 200 and self.executor.interventions <= 2, "Outcome exceeds episode budget")
        decisions = [row["step"] for row in self.rows if row["decision"] and row["decision"]["action"] in PHYSICAL]
        event_rows = self.experiment.summary()
        summary = {**case, "arm": arm, "success": self.rows[-1]["success"],
                   "episode_controls": self.step, "interventions": self.executor.interventions,
                   "cost": .001 * self.step + .05 * self.executor.interventions,
                   "disturbance_onset": event_rows["onset_step"], "experiment": event_rows,
                   "terminated": self.rows[-1]["terminated"], "truncated": self.rows[-1]["truncated"],
                   "activation_step": activation, "scheduled_activation_step": due,
                   "first_eligible_after_activation": onset_of_eligibility,
                   "first_physical_step": decisions[0] if decisions else None, "physical_steps": decisions,
                   "primitive_outcomes": json_value(self.executor.completed), "restore_observation_delta": delta,
                   "start_snapshot_components": initial_components, "start_step": initial_step,
                   "reference_alert_steps": alert_steps(name, threshold, self.rows) if name else [],
                   "trace_sha256": digest(encoded(self.rows))}
        return summary, self.rows, captures


def clean_eligible(record):
    return record["success"] and not any(x["type"] in PHYSICAL_EVENTS for x in record["experiment"]["failure_events"])


def inherit(reference, arm, reason, due=None):
    inherited = {**reference, "arm": arm, "inherited": reason, "scheduled_activation_step": due}
    return inherited, None, {}


def run_calibration(runner, budget, cases):
    maxima = {key: [] for key in ("classifier", "volatility")}
    eligible = 0
    for i, case in enumerate(cases, 1):
        record, rows, _ = budget.run("calibration", case, "unprotected", lambda: runner.execute(case, "unprotected"))
        if clean_eligible(record):
            eligible += 1
            for name, values in maxima.items():
                ready = [signal(name, row) for row in rows if signal(name, row) is not None]
                if ready:
                    values.append(max(ready))
        if i % 25 == 0:
            print(json.dumps({"stage": "calibration", "completed": i, **budget.totals()}), flush=True)
    report = {"unprotected_eligible": eligible, "signals": {}}
    thresholds = {"frozen": runner.combined, "phase_geometry": .5}
    for name, values in maxima.items():
        enough = len(values) >= 100
        rank = math.ceil(.95 * (len(values) + 1))
        threshold = episode_threshold(values) if enough else None
        report["signals"][name] = {"eligible": len(values), "rank": rank, "threshold": threshold, "maxima": values}
        if enough:
            thresholds[name] = threshold
    report["thresholds"] = thresholds
    write("calibration.json", report)
    if len(thresholds) != 4:
        raise Blocked("A registered single-signal baseline has fewer than 100 eligible calibration traces")
    return thresholds


def run_development(runner, budget, cases, thresholds):
    clean = {name: 0 for name in TRIGGERS}
    eligible = 0
    counts = {arm: {"disturbed_success": 0, "clean_success": 0, "disturbed_cost": 0.,
                    "disturbed_cost_units": 0, "disturbed_cases": 0, "clean_cases": 0}
              for arm in ("unprotected", "frozen_fixed_retry", *(f"{t}--{s}" for t in TRIGGERS for s in SELECTORS))}
    for i, case in enumerate(cases, 1):
        state = runner.initial(case)
        no_recovery, rows, _ = budget.run("development", case, "unprotected",
                                         lambda: runner.execute(case, "unprotected", state))
        if case["family"] == "none" and clean_eligible(no_recovery):
            eligible += 1
            for name in TRIGGERS:
                clean[name] += bool(alert_steps(name, thresholds[name], rows))
        records = {"unprotected": no_recovery}
        exact, _, _ = budget.run("development", case, "frozen_fixed_retry",
                                 lambda: runner.execute(case, "frozen_fixed_retry", state))
        records["frozen_fixed_retry"] = exact
        for name in TRIGGERS:
            for selector in SELECTORS:
                arm = f"{name}--{selector}"
                record, _, _ = budget.run("development", case, arm, lambda: runner.execute(
                    case, arm, state, name=name, threshold=thresholds[name], selector=selector))
                records[arm] = record
        for arm, record in records.items():
            target = counts[arm]
            if case["family"] == "none":
                target["clean_success"] += record["success"]
                target["clean_cases"] += 1
            else:
                target["disturbed_success"] += record["success"]
                target["disturbed_cost_units"] += record["episode_controls"] + 50 * record["interventions"]
                target["disturbed_cases"] += 1
        if i % 12 == 0:
            print(json.dumps({"stage": "development", "completed": i, **budget.totals()}), flush=True)
    qualified = []
    for trigger_index, name in enumerate(TRIGGERS):
        allowed = eligible >= 40 and 20 * clean[name] <= eligible
        for selector_index, selector in enumerate(SELECTORS):
            arm = f"{name}--{selector}"
            row = counts[arm]
            row.update(false_alerts=clean[name], eligible_clean=eligible, qualified=allowed)
            if allowed:
                qualified.append((-row["disturbed_success"], row["disturbed_cost_units"],
                                  trigger_index, selector_index, name, selector))
    for row in counts.values():
        row["disturbed_cost"] = row["disturbed_cost_units"] / 1000 / row["disturbed_cases"]
    selected = min(qualified)[-2:] if qualified else None
    write("baseline-selection.json", {"selected": selected, "ranking": [list(x) for x in sorted(qualified)],
                                      "eligible_clean": eligible, "false_alerts": clean, "counts": counts})
    if selected is None:
        raise Blocked("No registered causal trigger-selector pair qualified on the clean development gate")
    print(json.dumps({"stage": "baseline_selected", "selected": selected, **budget.totals()}), flush=True)
    return selected


def pilot_case(runner, budget, case, name, threshold, selector, repeat=False):
    prefix = "repeat--" if repeat else ""
    alternate = next(item for item in SELECTORS if item != selector)

    def slot(arm, operation):
        return budget.run("opportunity-repeat" if repeat else "opportunity", case, prefix + arm, operation)

    passive, rows, caps = slot("unprotected", lambda: runner.execute(
        case, "unprotected", name=name, threshold=threshold, capture_anchor=True))
    anchor_state = caps.get("anchor")
    anchor = anchor_state["step"] if anchor_state else None
    result = {"unprotected": passive}
    if anchor is not None:
        passive = {**passive, "anchor": anchor}
        result["unprotected"] = passive

    def branch(arm, other_selector=selector, offset=None, capture_decision=False):
        due = anchor + offset if offset is not None and anchor is not None else None
        if anchor is None:
            return slot(arm, lambda: inherit(passive, arm, "no_live_post_disturbance_anchor"))
        use_trigger = offset is None
        return slot(arm, lambda: runner.execute(case, arm, anchor_state, name=name if use_trigger else None,
                    threshold=threshold if use_trigger else None, selector=other_selector, due=due,
                    capture_decision=capture_decision, paired=rows, anchor=anchor))

    reference, _, decision = branch("reference", capture_decision=True)
    result["reference"] = reference
    if not repeat:
        result["alternate"], _, _ = branch("alternate", alternate)
    for delay in ((0,) if repeat else DELAYS):
        arm = f"delay_{delay}"
        result[arm], _, _ = branch(arm, offset=delay)
    for action in (("regrasp",) if repeat else PHYSICAL):
        arm = f"force_{action}"
        if action in decision.get("eligible", []):
            result[arm], _, _ = slot(arm, lambda: runner.execute(case, arm, decision["decision"],
                                        name=name, threshold=threshold, selector=selector, forced=action,
                                        anchor=anchor, paired=rows))
            require(result[arm]["first_physical_step"] == reference["first_physical_step"],
                    "Forced action differs in first decision time", case)
        else:
            result[arm], _, _ = slot(arm, lambda: inherit(reference, arm, "assigned_action_ineligible"))
    return result


def paired_stats(cases, wins, selector):
    differences = np.array([k in wins for k in cases], dtype=float)
    blocks = {}
    for layout in ("native", "shifted"):
        seeds = sorted({r[selector]["seed"] for r in cases.values() if r[selector]["layout"] == layout})
        blocks[layout] = np.array([np.mean([delta for (key, r), delta in zip(cases.items(), differences)
                                            if r[selector]["seed"] == seed]) for seed in seeds])
    rng = np.random.default_rng(3100901)
    draws = [rng.choice(values, size=(20000, len(values)), replace=True).mean(axis=1) for values in blocks.values()]
    interval = np.quantile(np.mean(draws, axis=0), [.025, .975]).tolist()
    return {"lift": float(np.mean(differences)), "interval_95": interval,
            "winning_seeds": sorted({cases[k][selector]["seed"] for k in wins})}


def analyze(cases, repeat_count):
    reference_successes = sum(x["reference"]["success"] for x in cases.values())
    timing_wins, action_wins = [], []
    regrasp_only, realign_only = set(), set()
    timing_details = []
    for key, arms in cases.items():
        reference = arms["reference"]
        passive = arms["unprotected"]
        timed = [arms[f"delay_{d}"] for d in DELAYS if arms[f"delay_{d}"]["success"]]
        if timed and not reference["success"]:
            timing_wins.append(key)
            events = [e["onset_frame"] for e in passive["experiment"]["failure_events"] if e["type"] in PHYSICAL_EVENTS]
            physical_onset = min(events, default=None)
            alerts = passive["reference_alert_steps"]
            disturbance = passive["disturbance_onset"]
            predictive = [a for a in alerts if physical_onset is not None and disturbance is not None
                          and disturbance < a < physical_onset]
            timing_details.append({"case": key, "seed": reference["seed"], "reference_first_physical": reference["first_physical_step"],
                                   "winning_schedules": [{"arm": b["arm"], "first_physical_step": b["first_physical_step"]}
                                                         for b in timed],
                                   "first_physical_time_changed": any(b["first_physical_step"] != reference["first_physical_step"]
                                                                      for b in timed),
                                   "physical_onset": physical_onset, "predictive_alerts": predictive,
                                   "alert_status": "no_physical_event" if physical_onset is None else
                                       "predictive" if predictive else
                                       "reactive" if any(a >= physical_onset for a in alerts) else "missed",
                                   "reference_alert_steps": alerts})
        regrasp, realign = arms["force_regrasp"], arms["force_realign"]
        if not reference["success"] and (regrasp["success"] or realign["success"]):
            action_wins.append(key)
        if not regrasp.get("inherited") and not realign.get("inherited"):
            if regrasp["success"] and not realign["success"]:
                regrasp_only.add(reference["seed"])
            if realign["success"] and not regrasp["success"]:
                realign_only.add(reference["seed"])
    timing = paired_stats(cases, timing_wins, "reference")
    action = paired_stats(cases, action_wins, "reference")
    differing_seeds = any(a != b for a in regrasp_only for b in realign_only)
    for result, wins in ((timing, timing_wins), (action, action_wins)):
        result.update(reference_successes=reference_successes, oracle_successes=reference_successes + len(wins),
                      cases=len(cases), wins=wins, minimum_lift_pass=len(wins) * 10 >= len(cases),
                      lower_bound_pass=result["interval_95"][0] > 0, seed_spread_pass=len(result["winning_seeds"]) >= 3)
    timing["timing_wins"] = timing_details
    timing["changed_first_physical_time_wins"] = sum(x["first_physical_time_changed"] for x in timing_details)
    timing["win_alert_status_counts"] = dict(Counter(x["alert_status"] for x in timing_details))
    action.update(regrasp_only_seeds=sorted(regrasp_only), realign_only_seeds=sorted(realign_only),
                  state_dependent_choice_pass=differing_seeds)
    for result in (timing, action):
        result["decision"] = "GO" if all(v for k, v in result.items() if k.endswith("_pass")) else "NO-GO"
    return {"timing": timing, "action_selection": action, "repeats_verified": repeat_count,
            "arm_success_counts": {arm: sum(x[arm]["success"] for x in cases.values())
                                   for arm in next(iter(cases.values()))}}


def protect(manifest):
    for name, expected in manifest["files_sha256"].items():
        require(file_digest(ROOT / name) == expected, "Frozen P1 artifact changed", name)
    for name, expected in read(ROOT / "protected-sha256.json").items():
        require(file_digest(Path(name)) == expected, "Protected project artifact changed", name)


def main():
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    registration = read(ROOT / "registration.json")
    exe = read(ROOT / "executable.json")
    require(file_digest(ROOT / "registration.json") == exe["registration_sha256"], "Freeze receipt changed")
    for name, expected in exe["source_sha256"].items():
        require(file_digest(Path(name)) == expected, "Frozen P1 executable input changed", name)
    budget = Budget(registration["caps"], file_digest(Path(__file__)))
    (ROOT / "traces").mkdir(exist_ok=False)
    runner = None
    selected = None
    gates = None
    status, failure = "blocked", None
    try:
        protect(registration)
        write("preservation-before.json", {"checked_utc": now(), **registration["preservation"], "status": "pass"})
        cases = read(ROOT / "p1-cases.json")
        require([len(cases[k]) for k in ("calibration", "development", "opportunity")] == [200, 204, 72],
                "Frozen case counts differ")
        require(not torch.cuda.is_available(), "Accelerator exposed during CPU-only pilot")
        runner = Runner(budget)
        budget.runtime = {"contract_sha256": runner.contract["id"], "python": platform.python_version(),
                          "cpu_affinity": sorted(os.sched_getaffinity(0)), "threads": torch.get_num_threads(),
                          "interop_threads": torch.get_num_interop_threads(), "gpu": 0}
        write("runtime.json", {**budget.runtime, "contract": runner.contract, "model_sha256": runner.base_sha,
                               "detector_identity": runner.detector.identity, "recovery_identity": runner.executor.identity})
        thresholds = run_calibration(runner, budget, cases["calibration"])
        selected = run_development(runner, budget, cases["development"], thresholds)
        name, selector = selected
        results = {}
        for i, case in enumerate(cases["opportunity"], 1):
            results[case["id"]] = pilot_case(runner, budget, case, name, thresholds[name], selector)
            if i % 6 == 0:
                print(json.dumps({"stage": "opportunity", "completed": i, **budget.totals()}), flush=True)
        repeats = {"3100000-source_impulse-high", "3100006-grasp_disruption-high"}
        verified = 0
        for case in cases["opportunity"]:
            if case["id"] in repeats:
                reruns = pilot_case(runner, budget, case, name, thresholds[name], selector, repeat=True)
                for arm, trial in reruns.items():
                    original = results[case["id"]][arm]
                    keys = ("success", "physical_steps", "trace_sha256", "start_snapshot_components", "inherited")
                    require(all(trial.get(k) == original.get(k) for k in keys),
                            "Scheduled repeat differs from original", {"case": case, "arm": arm})
                    verified += 1
        require(verified == 8 and budget.primary == 2968, "Registered repeat or slot count differs")
        gates = analyze(results, verified)
        budget.clock_guard()
        status = "complete"
    except (Exception, KeyboardInterrupt) as error:
        failure = {"type": type(error).__name__, "message": str(error), "details": getattr(error, "details", None)}
        append("errors.jsonl", {**failure, "utc": now(), **budget.totals()})
        traceback.print_exc()
    finally:
        if runner:
            runner.close()
        try:
            protect(registration)
            write("preservation-after.json", {"checked_utc": now(), **registration["preservation"], "status": "pass"})
            budget.clock_guard()
        except (Exception, KeyboardInterrupt) as error:
            status = "blocked"
            failure = {"type": type(error).__name__, "message": str(error), "details": getattr(error, "details", None)}
            append("errors.jsonl", {**failure, "utc": now(), **budget.totals()})
        if status != "complete":
            gates = {"timing": {"decision": "BLOCKED"}, "action_selection": {"decision": "BLOCKED"}}
        receipt = {"status": status, "failure": failure, "selected": selected,
                   "gates": gates, "compute": budget.totals(), "utc": now()}
        write("result.json", receipt)
        print(json.dumps(receipt), flush=True)
    return 0 if status == "complete" else 1


if __name__ == "__main__":
    raise SystemExit(main())
