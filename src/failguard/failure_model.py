"""Ten-control physical-failure prediction with training-only normalization."""

import json
from pathlib import Path
import random
import time

import numpy as np
import torch
from torch import nn

from .bc import save_checkpoint
from .dataset_registry import load_monitor_windows
from .demonstrations import file_hash
from .monitors import registry_provenance, validate_statistics
from .runtime import write_json


class FailureGRU(nn.Module):
    def __init__(self, mean, std, hidden_size=64):
        super().__init__()
        self.register_buffer("feature_mean", torch.as_tensor(mean, dtype=torch.float32))
        self.register_buffer("feature_std", torch.as_tensor(std, dtype=torch.float32))
        self.gru = nn.GRU(52, hidden_size, batch_first=True)
        self.output = nn.Linear(hidden_size, 1)

    def forward(self, histories):
        _, hidden = self.gru((histories - self.feature_mean) / self.feature_std)
        return self.output(hidden[-1]).squeeze(-1)


def load_failure_model(path):
    saved = torch.load(path, map_location="cpu", weights_only=False)
    settings, state = saved["settings"], saved["model"]
    if (settings["history_steps"] != 10 or settings["input_size"] != 52 or settings["hidden_size"] != 64
            or settings["horizon"] != 15 or settings["target"] != "physical"):
        raise ValueError("Unsupported temporal failure model contract")
    model = FailureGRU(state["feature_mean"], state["feature_std"])
    model.load_state_dict(state)
    if (not all(torch.isfinite(value).all() for value in model.state_dict().values())
            or torch.any(model.feature_std <= 0)):
        raise ValueError("Non-finite or invalid failure-model parameters")
    model.eval().requires_grad_(False)
    return model, saved


def validation_metrics(model, observations, targets, batch_size=512):
    from sklearn.metrics import average_precision_score, roc_auc_score

    model.eval()
    with torch.inference_mode():
        logits = torch.cat([model(observations[start:start + batch_size])
                            for start in range(0, len(observations), batch_size)])
        loss = nn.functional.binary_cross_entropy_with_logits(logits, targets).item()
        scores = logits.sigmoid().numpy()
    if not np.isfinite(scores).all() or not np.isfinite(loss):
        raise ValueError("Non-finite validation predictions")
    labels = targets.numpy()
    return {"bce": loss, "auroc": float(roc_auc_score(labels, scores)) if len(np.unique(labels)) == 2 else None,
            "auprc": float(average_precision_score(labels, scores)) if labels.sum() else None,
            "prevalence": float(labels.mean()), "histories": len(labels), "positives": int(labels.sum())}


def train_failure_model(registry, statistics_path, output, seed=0, updates=100, batch_size=256,
                        validation_interval=50, resume=False):
    if any(type(value) is not int or value < 1 for value in (updates, batch_size, validation_interval)):
        raise ValueError("Training counts must be positive integers")
    if type(seed) is not int or not 0 <= seed < 2**32:
        raise ValueError("Invalid training seed")
    torch.set_num_threads(1)
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.use_deterministic_algorithms(True)
    statistics = json.loads(Path(statistics_path).read_text())
    validate_statistics(statistics)
    _, provenance = registry_provenance(registry)
    if provenance != statistics["provenance"]:
        raise ValueError("Training registry differs from statistics provenance")
    x, y, train_ids, _ = load_monitor_windows(registry, "train", 15, 10)
    vx, vy, valid_ids, _ = load_monitor_windows(registry, "validation", 15, 10)
    positives = int(y.sum())
    if (positives != statistics["training_positive_histories"] or len(y) != statistics["training_histories"]
            or positives == 0 or positives == len(y)
            or statistics["positive_weight"] != (len(y) - positives) / positives):
        raise ValueError("Training class weights do not match eligible physical histories")
    if (x.shape[1:] != (10, 52) or vx.shape[1:] != (10, 52) or not np.isfinite(x).all()
            or not np.isfinite(vx).all() or not set(np.unique(y)).issubset({0, 1})
            or not set(np.unique(vy)).issubset({0, 1}) or set(train_ids) & set(valid_ids)):
        raise ValueError("Invalid or overlapping temporal training data")
    x, y = torch.from_numpy(x), torch.as_tensor(y, dtype=torch.float32)
    vx, vy = torch.from_numpy(vx), torch.as_tensor(vy, dtype=torch.float32)
    settings = {"seed": seed, "device": "cpu", "torch_threads": 1, "registry": str(registry),
                "statistics_sha256": file_hash(statistics_path), "statistics_identity": statistics["identity"],
                "provenance": provenance, "history_steps": 10, "input_size": 52, "hidden_size": 64,
                "horizon": 15, "target": "physical", "batch_size": batch_size, "learning_rate": .001,
                "gradient_clip": 10., "positive_weight": statistics["positive_weight"],
                "validation_interval": validation_interval, "selection": "validation AUPRC, then unweighted BCE",
                "train_histories": len(y), "validation_histories": len(vy),
                "train_case_ids": sorted(set(train_ids.tolist())), "validation_case_ids": sorted(set(valid_ids.tolist())),
                "normalization_partition": "train", "normalization_rows": "unique complete causal controls",
                "torch_version": str(torch.__version__)}
    output = Path(output)
    output.mkdir(parents=True, exist_ok=resume)
    model = FailureGRU(statistics["feature_mean"], statistics["feature_std"])
    optimizer = torch.optim.Adam(model.parameters(), lr=settings["learning_rate"])
    sampler = torch.Generator().manual_seed(seed)
    loss_function = nn.BCEWithLogitsLoss(pos_weight=torch.tensor(settings["positive_weight"]))
    step, best_score, best_step, baseline, accumulated_seconds = 0, (-float("inf"), -float("inf")), 0, None, 0.
    if resume:
        saved = torch.load(output / "last.pt", map_location="cpu", weights_only=False)
        if saved["settings"] != settings or saved["statistics_identity"] != statistics["identity"]:
            raise ValueError("Resume configuration or data identity changed")
        step = saved["step"]
        if updates <= step:
            raise ValueError("Resume cap must exceed saved update")
        model.load_state_dict(saved["model"])
        optimizer.load_state_dict(saved["optimizer"])
        sampler.set_state(saved["sampler_rng"])
        torch.set_rng_state(saved["torch_rng"])
        np.random.set_state(saved["numpy_rng"])
        random.setstate(saved["python_rng"])
        best_score, best_step = tuple(saved["best_score"]), saved["best_step"]
        baseline, accumulated_seconds = saved["baseline"], saved["training_seconds"]
    else:
        write_json(output / "config.json", settings)
    started = time.perf_counter()

    def checkpoint(current_step):
        return {"schema_version": 1, "model": model.state_dict(), "settings": settings,
                "statistics_identity": statistics["identity"], "step": current_step,
                "optimizer": optimizer.state_dict(), "sampler_rng": sampler.get_state(),
                "torch_rng": torch.get_rng_state(), "numpy_rng": np.random.get_state(),
                "python_rng": random.getstate(), "best_score": best_score, "best_step": best_step,
                "baseline": baseline, "training_seconds": accumulated_seconds + time.perf_counter() - started}

    with (output / "training.jsonl").open("a" if resume else "x") as log:
        if not resume:
            baseline = validation_metrics(model, vx, vy)
            best_score, best_step = (baseline["auprc"] or 0., -baseline["bce"]), 0
            save_checkpoint(output / "best.pt", checkpoint(0))
            log.write(json.dumps({"step": 0, "validation": baseline}) + "\n")
        for step in range(step + 1, updates + 1):
            model.train()
            positions = torch.randint(len(x), (batch_size,), generator=sampler)
            logits = model(x[positions])
            loss = loss_function(logits, y[positions])
            if not torch.isfinite(loss):
                raise ValueError("Non-finite failure-model training loss")
            optimizer.zero_grad(set_to_none=True)
            loss.backward()
            gradient_norm = nn.utils.clip_grad_norm_(model.parameters(), settings["gradient_clip"], error_if_nonfinite=True)
            optimizer.step()
            if step % validation_interval == 0 or step == updates:
                metrics = validation_metrics(model, vx, vy)
                score = (metrics["auprc"] or 0., -metrics["bce"])
                if score > best_score:
                    best_score, best_step = score, step
                    save_checkpoint(output / "best.pt", checkpoint(step))
                record = {"step": step, "train_loss": float(loss.item()), "gradient_norm": float(gradient_norm),
                          "validation": metrics, "training_seconds": accumulated_seconds + time.perf_counter() - started}
                log.write(json.dumps(record, allow_nan=False) + "\n")
                log.flush()
                save_checkpoint(output / "last.pt", checkpoint(step))
                print(json.dumps(record), flush=True)
    summary = {"status": "trained", "updates": step, "selected_update": best_step,
               "selected_validation_auprc": best_score[0], "selected_validation_bce": -best_score[1],
               "baseline": baseline, "training_seconds": accumulated_seconds + time.perf_counter() - started,
               "best_checkpoint_sha256": file_hash(output / "best.pt"),
               "statistics_identity": statistics["identity"], "settings": settings}
    write_json(output / "summary.json", summary)
    return summary
