"""Fixed-budget independent BC training for the pre-M5 seed-variation study."""

import argparse
import json
from pathlib import Path

import torch

from failguard.bc import fit_bc
from failguard.demonstrations import file_hash
from failguard.runtime import write_json


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    settings = json.loads(Path("configs/pre_m5_hardening.json").read_text())["replicas"]
    root = Path("data/checkpoints/bc-replicas-v1")
    root.mkdir(parents=True, exist_ok=args.resume)
    rows = []
    for seed in settings["training_seeds"]:
        directory = root / f"seed-{seed}"
        existing = directory / "last.pt"
        start = 0
        if existing.exists():
            saved = torch.load(existing, map_location="cpu", weights_only=False)
            if saved["settings"]["seed"] != seed or saved["settings"]["demonstrations"] != settings["demonstrations"]:
                raise ValueError("Replica metadata differs")
            start = saved["step"]
        if start < settings["updates"]:
            fit_bc("data/processed/StackCube-v1/ee-v1", directory,
                   demonstrations=settings["demonstrations"], seed=seed, updates=settings["updates"],
                   resume=existing.exists(), features=settings["features"], chunk_size=settings["chunk_size"])
        saved = torch.load(existing, map_location="cpu", weights_only=False)
        assert saved["step"] == settings["updates"]
        assert saved["settings"]["development_evaluation_protocol"] == "fresh_scene_per_episode"
        rows.append({"seed": seed, "checkpoint": str(existing), "checkpoint_sha256": file_hash(existing),
                     "step": saved["step"], "settings": saved["settings"]})
        write_json(root / "manifest.json", {"status": "complete" if len(rows) == 3 else "training",
                                           "rule": settings["checkpoint_rule"], "replicas": rows})
        print(json.dumps({"seed_complete": seed, "checkpoint": str(existing)}), flush=True)
