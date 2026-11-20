"""State-based behavior cloning with training-only normalization."""

import json
from pathlib import Path
import random
import time

import numpy as np
import torch
from torch import nn

from .config import EpisodeConfig
from .demonstrations import file_hash, load_partition
from .runtime import write_json
from .simulation import environment_contract, make_env, seed_everything


def select_features(observations, indices, gate_goals=False, grasp_flag=False):
    selected = observations.index_select(-1, indices)
    if gate_goals:
        selected = selected.clone()
        if grasp_flag:
            holding = selected[..., 2] > 0.5
        else:
            holding = ((selected[..., :2].sum(-1) < 0.07)
                       & (torch.linalg.vector_norm(selected[..., 3:6], dim=-1) < 0.08))
        selected[..., 6:9] *= holding.unsqueeze(-1)
    return selected


class BCPolicy(nn.Module):
    def __init__(self, observation_mean, observation_std, action_mean, action_std, low, high,
                 residual_actions=False, feature_indices=None, gate_goals=False, grasp_flag=False, chunk_size=1):
        super().__init__()
        for name, value in (("observation_mean", observation_mean), ("observation_std", observation_std),
                            ("action_mean", action_mean), ("action_std", action_std),
                            ("low", low), ("high", high)):
            self.register_buffer(name, torch.as_tensor(value, dtype=torch.float32))
        self.network = nn.Sequential(nn.Linear(len(observation_mean), 256), nn.ReLU(),
                                     nn.Linear(256, 256), nn.ReLU(), nn.Linear(256, len(low)))
        self.register_buffer("residual_actions", torch.tensor(residual_actions))
        self.register_buffer("feature_indices", torch.as_tensor(
            list(range(len(observation_mean))) if feature_indices is None else feature_indices, dtype=torch.long))
        self.register_buffer("gate_goals", torch.tensor(gate_goals))
        self.register_buffer("grasp_flag", torch.tensor(grasp_flag))
        self.register_buffer("chunk_size", torch.tensor(chunk_size))
        self._pending = []

    def forward(self, observations):
        selected = select_features(observations, self.feature_indices, self.gate_goals.item(), self.grasp_flag.item())
        return self.network((selected - self.observation_mean) / self.observation_std)

    def act(self, observations):
        if self._pending:
            return self._pending.pop(0)
        actions = self(observations) * self.action_std + self.action_mean
        if self.residual_actions.item():
            actions = torch.cat((actions[..., :7] + observations[..., :7], actions[..., 7:]), dim=-1)
        actions = torch.clamp(actions, min=self.low, max=self.high)
        if self.chunk_size.item() > 1:
            if len(observations) != 1:
                raise ValueError("Sequential chunk execution supports one environment")
            sequence = actions.reshape(1, self.chunk_size.item(), -1)
            self._pending = [sequence[:, index].detach().clone() for index in range(1, self.chunk_size.item())]
            return sequence[:, 0]
        return actions

    def predict_actions(self, observations):
        """Decode current-observation predictions without advancing queued execution."""
        actions = self(observations) * self.action_std + self.action_mean
        if self.residual_actions.item():
            actions = torch.cat((actions[..., :7] + observations[..., :7], actions[..., 7:]), dim=-1)
        actions = torch.clamp(actions, min=self.low, max=self.high)
        return actions.reshape(len(observations), self.chunk_size.item(), -1)

    def reset(self):
        self._pending = []

    def get_state(self):
        return {"pending_actions": [action.clone() for action in self._pending]}

    def set_state(self, state):
        self._pending = [action.to(self.low.device).clone() for action in state["pending_actions"]]


def policy_from_checkpoint(checkpoint, device="cpu"):
    state = dict(checkpoint["policy"])
    policy = BCPolicy(*(state[name] for name in ("observation_mean", "observation_std", "action_mean",
                                               "action_std", "low", "high")),
                      residual_actions=bool(state.get("residual_actions", False)),
                      feature_indices=state.get("feature_indices"),
                      gate_goals=bool(state.get("gate_goals", False)), grasp_flag=bool(state.get("grasp_flag", False)),
                      chunk_size=int(state.get("chunk_size", 1)))
    state.setdefault("residual_actions", policy.residual_actions)
    state.setdefault("feature_indices", policy.feature_indices)
    state.setdefault("gate_goals", policy.gate_goals)
    state.setdefault("grasp_flag", policy.grasp_flag)
    state.setdefault("chunk_size", policy.chunk_size)
    policy.load_state_dict(state)
    return policy.to(device).eval()


def save_checkpoint(path, value):
    temporary = path.with_suffix(".pt.partial")
    torch.save(value, temporary)
    temporary.replace(path)


def evaluate_policy(policy, task, seeds, render_dir=None, controller="pd_joint_pos"):
    import imageio.v2 as imageio

    config = EpisodeConfig(task=task, render=render_dir is not None, controller=controller)
    env = make_env(config)
    results = []
    try:
        for seed in seeds:
            policy.reset()
            obs, _ = env.reset(seed=seed, options={"reconfigure": True})
            writer = None
            if render_dir is not None:
                Path(render_dir).mkdir(parents=True, exist_ok=True)
                writer = imageio.get_writer(Path(render_dir) / f"seed-{seed}.mp4", fps=env.unwrapped.control_freq)
            started = time.perf_counter()
            success = False
            try:
                for step in range(config.max_episode_steps):
                    with torch.inference_mode():
                        action = policy.act(obs).cpu().numpy()[0]
                    if not np.isfinite(action).all():
                        raise ValueError("Non-finite learned action")
                    obs, _, terminated, truncated, info = env.step(action)
                    success = bool(info["success"].item())
                    if writer is not None:
                        writer.append_data(env.render()[0].cpu().numpy())
                    if terminated.item() or truncated.item():
                        break
                results.append({"seed": seed, "success": success, "steps": step + 1,
                                "wall_seconds": time.perf_counter() - started})
            finally:
                if writer is not None:
                    writer.close()
    finally:
        env.close()
    return results


def action_chunks(actions, episodes, chunk_size):
    chunks = []
    offset = 0
    for episode in episodes:
        size = episode["steps"]
        segment = actions[offset:offset + size]
        positions = np.minimum(np.arange(size)[:, None] + np.arange(chunk_size)[None, :], size - 1)
        chunks.append(segment[positions].reshape(size, -1))
        offset += size
    if offset != len(actions):
        raise ValueError("Episode lengths do not cover the training actions")
    return np.concatenate(chunks)


def fit_bc(dataset, output, demonstrations=100, seed=0, updates=30000, resume=False, features="full", chunk_size=1):
    if updates < 1 or demonstrations < 1 or chunk_size < 1:
        raise ValueError("Training counts must be positive")
    output, dataset = Path(output), Path(dataset)
    output.mkdir(parents=True, exist_ok=resume)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    torch.set_num_threads(1)
    seed_everything(seed)
    observations, actions, episodes, manifest = load_partition(dataset, "train", demonstrations)
    valid_obs, valid_actions, valid_episodes, _ = load_partition(dataset, "validation")
    fingerprint = file_hash(dataset / "manifest.json")
    if file_hash(dataset / "episodes.h5") != manifest["dataset_sha256"]:
        raise ValueError("Processed dataset checksum mismatch")
    train_seeds = {e["seed"] for e in episodes}
    validation_seeds = {e["seed"] for e in manifest["episodes"] if e["split"] == "validation"}
    test_seeds = {e["seed"] for e in manifest["episodes"] if e["split"] == "test"}
    if train_seeds & (validation_seeds | test_seeds) or validation_seeds & test_seeds:
        raise ValueError("Initialization seeds overlap between partitions")
    contract = manifest["contract"]
    feature_indices = list(range(observations.shape[1]))
    if features == "task":
        # Root-frame translation control does not require all arm joints and pose quaternions.
        feature_indices = ([7, 8, 18, 19, 20, 21, 26, 27, 28, 29, 30, 31, 36, 37, 38, 39, 40, 41]
                           if manifest["task"] == "PickCube-v1" else
                           [7, 8, 18, 19, 20, 25, 26, 27, 32, 33, 34, *range(39, 48)])
    elif features in ("relative", "gated"):
        feature_indices = ([7, 8, 18, *range(36, 42)] if manifest["task"] == "PickCube-v1"
                           else [7, 8, 27, *range(39, 42), *range(45, 48)])
    residual_actions = manifest.get("controller", "pd_joint_pos") == "pd_joint_pos" and actions.shape[1] == 8
    if chunk_size > 1:
        if residual_actions:
            raise ValueError("Action chunks currently require end-effector control")
        actions = action_chunks(actions, episodes, chunk_size)
        valid_actions = action_chunks(valid_actions, valid_episodes, chunk_size)
    if residual_actions:
        actions = actions.copy()
        valid_actions = valid_actions.copy()
        actions[:, :7] -= observations[:, :7]
        valid_actions[:, :7] -= valid_obs[:, :7]
    gate_goals = features == "gated"
    grasp_flag = manifest["task"] == "PickCube-v1"
    selected = select_features(torch.as_tensor(observations), torch.tensor(feature_indices),
                               gate_goals, grasp_flag).numpy()
    policy = BCPolicy(selected.mean(0), np.maximum(selected.std(0), 1e-3),
                      actions.mean(0), np.maximum(actions.std(0), 1e-3),
                      np.tile(contract["action_low"], chunk_size), np.tile(contract["action_high"], chunk_size),
                      residual_actions=residual_actions, feature_indices=feature_indices,
                      gate_goals=gate_goals, grasp_flag=grasp_flag, chunk_size=chunk_size).to(device)
    optimizer = torch.optim.Adam(policy.parameters(), lr=3e-4)
    x, y = torch.as_tensor(observations, device=device), torch.as_tensor(actions, device=device)
    vx, vy = torch.as_tensor(valid_obs, device=device), torch.as_tensor(valid_actions, device=device)
    batch_rng = torch.Generator(device=device).manual_seed(seed)
    settings = {"task": manifest["task"], "dataset": str(dataset.resolve()),
                "dataset_manifest_sha256": fingerprint, "demonstrations": demonstrations,
                "train_episode_ids": [e["episode_id"] for e in episodes], "seed": seed,
                "learning_rate": 3e-4, "batch_size": 256, "hidden_layers": [256, 256],
                "device": device, "controller": manifest.get("controller", "pd_joint_pos"), "updates_cap": updates,
                "action_parameterization": "joint_target_offset" if residual_actions else "absolute",
                "features": features, "feature_indices": feature_indices,
                "chunk_size": chunk_size,
                "normalized_observation_noise_std": {"full": 0.0, "task": 0.02, "relative": 0.05, "gated": 0.05}[features],
                "checkpoint_selection": "development success, then validation normalized MSE",
                "development_evaluation_protocol": "fresh_scene_per_episode",
                "development_seeds": manifest["development_seeds"],
                "held_out_seeds": manifest["held_out_seeds"], "contract": contract}
    start_step, best_score, stale, best_validation = 0, (-1.0, float("-inf")), 0, float("inf")
    if resume:
        saved = torch.load(output / "last.pt", map_location=device, weights_only=False)
        for name in ("dataset_manifest_sha256", "demonstrations", "seed", "device"):
            if saved["settings"][name] != settings[name]:
                raise ValueError(f"Resume configuration changed {name}")
        if saved["settings"].get("action_parameterization", "absolute") != settings["action_parameterization"]:
            raise ValueError("Resume action parameterization changed")
        if saved["settings"].get("features", "full") != features:
            raise ValueError("Resume feature selection changed")
        if saved["settings"].get("chunk_size", 1) != chunk_size:
            raise ValueError("Resume chunk size changed")
        if saved["settings"].get("development_evaluation_protocol", "shared_scene_reset") != settings["development_evaluation_protocol"]:
            raise ValueError("Resume development evaluation protocol changed")
        policy.load_state_dict(saved["policy"])
        optimizer.load_state_dict(saved["optimizer"])
        start_step, best_score = saved["step"], tuple(saved["best_score"])
        if start_step >= updates:
            raise ValueError("Resume updates cap must exceed the saved step")
        stale, best_validation = saved["stale"], saved["best_validation"]
        batch_rng.set_state(saved["batch_rng"].cpu())
        torch.set_rng_state(saved["torch_rng"].cpu())
        if saved["cuda_rng"] is not None and device == "cuda":
            torch.cuda.set_rng_state_all([state.cpu() for state in saved["cuda_rng"]])
        random.setstate(saved["python_rng"])
        np.random.set_state(saved["numpy_rng"])
    write_json(output / "config.json", settings)
    started = time.perf_counter()
    loss_log = output / "training.jsonl"
    with loss_log.open("a" if resume else "x", encoding="utf-8") as log:
        for step in range(start_step + 1, updates + 1):
            policy.train()
            indices = torch.randint(len(x), (256,), generator=batch_rng, device=device)
            target = (y[indices] - policy.action_mean) / policy.action_std
            batch = x[indices].clone()
            if settings["normalized_observation_noise_std"]:
                noise = torch.randn((len(batch), len(feature_indices)), generator=batch_rng, device=device)
                batch[:, feature_indices] += noise * policy.observation_std * settings["normalized_observation_noise_std"]
            loss = nn.functional.mse_loss(policy(batch), target)
            if not torch.isfinite(loss):
                raise ValueError("Training loss is non-finite")
            optimizer.zero_grad(set_to_none=True)
            loss.backward()
            nn.utils.clip_grad_norm_(policy.parameters(), 10.0)
            optimizer.step()
            if step % 1000 != 0 and step != updates:
                continue
            policy.eval()
            with torch.inference_mode():
                val_loss = nn.functional.mse_loss(policy(vx), (vy - policy.action_mean) / policy.action_std).item()
            if val_loss < best_validation - 1e-5:
                best_validation, stale = val_loss, 0
            else:
                stale += 1
            record = {"step": step, "train_loss": loss.item(), "validation_loss": val_loss,
                      "training_wall_seconds": time.perf_counter() - started}
            if step % 5000 == 0 or step == updates:
                # CPU inference matches the foundation's measured rollout workflow.
                copy = policy_from_checkpoint({"policy": policy.state_dict()})
                episodes_result = evaluate_policy(copy, settings["task"], settings["development_seeds"],
                                                   controller=settings["controller"])
                success = sum(e["success"] for e in episodes_result) / len(episodes_result)
                record.update(development_success_rate=success, development_episodes=episodes_result)
                score = (success, -val_loss)
                if score > best_score:
                    best_score = score
                    save_checkpoint(output / "best.pt", {"policy": policy.state_dict(), "settings": settings,
                                                         "step": step, "development_score": score})
            checkpoint = {"policy": policy.state_dict(), "settings": settings, "step": step,
                          "optimizer": optimizer.state_dict(), "best_score": best_score,
                          "stale": stale, "best_validation": best_validation,
                          "batch_rng": batch_rng.get_state(), "torch_rng": torch.get_rng_state(),
                          "cuda_rng": torch.cuda.get_rng_state_all() if device == "cuda" else None,
                          "python_rng": random.getstate(), "numpy_rng": np.random.get_state()}
            save_checkpoint(output / "last.pt", checkpoint)
            log.write(json.dumps(record) + "\n")
            log.flush()
            print(json.dumps({key: value for key, value in record.items() if key != "development_episodes"}), flush=True)
            if stale >= 15 and step >= 15000 and (output / "best.pt").exists():
                print("Early stopping after 15 validation checks without improvement", flush=True)
                break
    write_json(output / "summary.json", {"step": step, "best_development_score": best_score,
                                         "wall_seconds": time.perf_counter() - started,
                                         "peak_cuda_bytes": torch.cuda.max_memory_allocated() if device == "cuda" else None})


def evaluate_checkpoint(checkpoint_path, output, videos=4):
    if videos < 0:
        raise ValueError("Video count must be nonnegative")
    checkpoint_path, output = Path(checkpoint_path), Path(output)
    output.mkdir(parents=True, exist_ok=False)
    torch.set_num_threads(1)
    checkpoint = torch.load(checkpoint_path, map_location="cpu", weights_only=False)
    settings = checkpoint["settings"]
    seed_everything(settings["seed"])
    policy = policy_from_checkpoint(checkpoint)
    config = EpisodeConfig(task=settings["task"], controller=settings["controller"])
    env = make_env(config)
    try:
        env.reset(seed=0)
        if environment_contract(env, config)["id"] != settings["contract"]["id"]:
            raise ValueError("Checkpoint environment contract differs from evaluation runtime")
    finally:
        env.close()
    results = evaluate_policy(policy, settings["task"], settings["held_out_seeds"], controller=settings["controller"])
    successes = sum(e["success"] for e in results)
    rate = successes / len(results)
    z, n = 1.96, len(results)
    center = (rate + z * z / (2 * n)) / (1 + z * z / n)
    radius = z * np.sqrt(rate * (1 - rate) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    selected = []
    for outcome in (True, False):
        selected.extend([e["seed"] for e in results if e["success"] == outcome][:max(1, videos // 2)])
    selected = selected[:videos]
    recorded = evaluate_policy(policy, settings["task"], selected, output / "videos",
                               controller=settings["controller"]) if videos else []
    expected = {e["seed"]: e["success"] for e in results}
    if any(expected[e["seed"]] != e["success"] for e in recorded):
        raise AssertionError("Video replay outcome differs from evaluation")
    report = {"task": settings["task"], "checkpoint_sha256": file_hash(checkpoint_path),
              "evaluation_protocol": "fresh_scene_per_episode",
              "checkpoint": str(checkpoint_path.resolve()), "training_seed": settings["seed"],
              "demonstrations": settings["demonstrations"], "checkpoint_step": checkpoint["step"],
              "successes": successes, "episodes": len(results), "success_rate": rate,
              "success_rate_wilson_95": [float(center - radius), float(center + radius)],
              "results": results, "recorded_episodes": recorded,
              "mean_completion_steps_successes": float(np.mean([e["steps"] for e in results if e["success"]])) if successes else None}
    write_json(output / "results.json", report)
    print(json.dumps({k: v for k, v in report.items() if k not in ("results", "recorded_episodes")}), flush=True)
