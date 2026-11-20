import json
import hashlib
import platform
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import imageio.v2 as imageio
import numpy as np
import psutil
import torch

from . import snapshot
from .simulation import environment_contract, hold_action, json_value, make_env, seed_everything


def gpu_memory():
    import pynvml

    try:
        pynvml.nvmlInit()
    except pynvml.NVMLError as error:
        return {"status": str(error)}
    try:
        memory = pynvml.nvmlDeviceGetMemoryInfo(pynvml.nvmlDeviceGetHandleByIndex(0))
        return {"total_bytes": memory.total, "used_bytes": memory.used,
                "scope": "whole NVIDIA device at episode end, including other processes"}
    except pynvml.NVMLError as error:
        return {"status": str(error)}
    finally:
        pynvml.nvmlShutdown()


def write_json(path, value):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(json_value(value), indent=2, allow_nan=False), encoding="utf-8")
    temporary.replace(path)


def run_episode(config, policy=None, policy_metadata=None, experiment=None, monitor=None):
    if experiment is not None and (config.task != "StackCube-v1" or config.controller != "pd_ee_delta_pos"):
        raise ValueError("Disturbance protocol requires StackCube end-effector control")
    if monitor is not None and (config.task != "StackCube-v1" or config.controller != "pd_ee_delta_pos" or policy is None):
        raise ValueError("Passive monitors require the learned StackCube end-effector policy")
    if monitor is not None and (monitor.base_policy_identity is None or policy_metadata is None
            or any(policy_metadata.get(key) != value for key, value in monitor.base_policy_identity.items())):
        raise ValueError("Passive monitor requires its frozen base checkpoint and controller contract")
    directory = Path(config.output_dir) / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
                                           + "-" + uuid.uuid4().hex[:10])
    directory.mkdir(parents=True, exist_ok=False)
    metadata = {"status": "running", "config": config.to_dict(), "platform": platform.platform(),
                "python": platform.python_version(),
                "policy": policy_metadata or "hold-position setup controller"}
    if experiment is not None:
        metadata["experiment"] = experiment.config.to_dict()
    if monitor is not None:
        metadata["monitor"] = {"identity": monitor.identity, "role": "passive scores only"}
    write_json(directory / "manifest.json", metadata)
    env = None
    video = None
    started = time.perf_counter()
    durations = []
    monitor_durations = []
    render_seconds = 0.0
    encode_seconds = 0.0
    try:
        seed_everything(config.policy_seed)
        generator = np.random.default_rng(config.policy_seed)
        if policy is not None:
            policy.reset()
        if monitor is not None:
            monitor.reset()
        env = make_env(config)
        observation, _ = env.reset(seed=config.seed)
        if experiment is not None:
            experiment.reset(observation)
        env.action_space.seed(config.policy_seed)
        env.observation_space.seed(config.seed)
        contract = environment_contract(env, config)
        if policy_metadata is not None and policy_metadata["contract_id"] != contract["id"]:
            raise ValueError("Learned-policy environment contract differs from this runtime")
        write_json(directory / "contract.json", contract)
        snapshot.save(directory / "initial-state.pt", snapshot.capture(env, contract, generator, policy, experiment, monitor))
        metadata["contract_id"] = contract["id"]
        with (directory / "initial-state.pt").open("rb") as stream:
            metadata["initial_state_file_sha256"] = hashlib.sha256(stream.read()).hexdigest()
        if config.render:
            video = imageio.get_writer(directory / "rollout.mp4", fps=env.unwrapped.control_freq)
        success = False
        terminated = truncated = False
        total_reward = 0.0
        with (directory / "steps.jsonl").open("x", encoding="utf-8") as log:
            for step in range(config.max_episode_steps):
                if policy is None:
                    action = hold_action(env)
                else:
                    with torch.inference_mode():
                        action = policy.act(observation).cpu().numpy()[0]
                action = np.clip(action, env.action_space.low, env.action_space.high)
                if not np.isfinite(action).all():
                    raise ValueError("Non-finite controller action")
                phase = experiment.phases.phase if experiment is not None else None
                scores = {}
                if monitor is not None:
                    tick = time.perf_counter()
                    scores = monitor.observe(observation, action, step)
                    monitor_durations.append((time.perf_counter() - tick) * 1000)
                executed, disturbances = (experiment.before_step(env, observation, action, step)
                                         if experiment is not None else (action, []))
                if (executed.shape != env.action_space.shape or not np.isfinite(executed).all()
                        or np.any(executed < env.action_space.low) or np.any(executed > env.action_space.high)):
                    raise ValueError("Disturbance produced an invalid controller action")
                tick = time.perf_counter()
                following, reward, termination, truncation, info = env.step(executed)
                durations.append(time.perf_counter() - tick)
                if not torch.isfinite(following).all():
                    raise ValueError("Non-finite simulator observation")
                success = bool(info["success"].item())
                terminated, truncated = bool(termination.item()), bool(truncation.item())
                failures = (experiment.after_step(following, action, info, step, truncated)
                            if experiment is not None else [])
                total_reward += float(reward.item())
                record = {
                    "episode_id": directory.name, "environment_seed": config.seed,
                    "policy_seed": config.policy_seed, "step_index": step,
                    "simulation_time": step / env.unwrapped.control_freq,
                    "task_phase": phase, "observation": observation,
                    "base_action": action, "executed_action": executed,
                    "next_observation": following, "reward": reward.item(),
                    "task_success": success, "terminated": terminated, "truncated": truncated,
                    "ensemble_score": None, "volatility_score": None,
                    "failure_classifier_score": None, "calibrated_risk": None,
                    "alert_threshold": None, "alert_active": False, "recovery_action": None,
                    "recovery_decision_index": None, "failure_event": failures,
                    "disturbance_event": disturbances, "evaluator_info": info,
                }
                if monitor is not None:
                    record.update(scores, monitor_latency_ms=monitor_durations[-1])
                log.write(json.dumps(json_value(record), allow_nan=False) + "\n")
                log.flush()
                if video is not None:
                    tick = time.perf_counter()
                    pixels = env.render()[0].cpu().numpy()
                    render_seconds += time.perf_counter() - tick
                    tick = time.perf_counter()
                    video.append_data(pixels)
                    encode_seconds += time.perf_counter() - tick
                observation = following
                if terminated or truncated:
                    break
        if video is not None:
            tick = time.perf_counter()
            video.close()
            video = None
            encode_seconds += time.perf_counter() - tick
        summary = {
            "steps": len(durations), "success": success, "terminated": terminated,
            "truncated": truncated, "reward": total_reward,
            "physics_steps_per_second": len(durations) / sum(durations),
            "step_latency_ms_p50": float(np.percentile(durations, 50) * 1000),
            "step_latency_ms_p95": float(np.percentile(durations, 95) * 1000),
            "render_seconds": render_seconds, "video_encode_seconds": encode_seconds,
            "wall_seconds": time.perf_counter() - started,
            "resident_ram_bytes_at_end": psutil.Process().memory_info().rss,
            "system_ram_available_bytes_at_end": psutil.virtual_memory().available,
            "torch_cuda_allocated_bytes_at_end": torch.cuda.memory_allocated() if torch.cuda.is_available() else None,
            "gpu_memory_at_end": gpu_memory(),
        }
        if experiment is not None:
            summary["experiment"] = experiment.summary()
        if monitor is not None:
            summary["monitor"] = {"identity": monitor.identity, "decisions": len(monitor_durations),
                                  "latency_ms_p50": float(np.percentile(monitor_durations, 50)),
                                  "latency_ms_p95": float(np.percentile(monitor_durations, 95)),
                                  "total_seconds": sum(monitor_durations) / 1000}
        write_json(directory / "summary.json", summary)
        metadata["status"] = "complete"
        return directory, summary
    except BaseException as error:
        metadata.update(status="failed", error=f"{type(error).__name__}: {error}",
                        completed_steps=len(durations))
        raise
    finally:
        write_json(directory / "manifest.json", metadata)
        if video is not None:
            video.close()
        if env is not None:
            env.close()
