"""Dense control-by-control label audit, including successful hard negatives."""

import json
from pathlib import Path

import imageio.v2 as imageio
import numpy as np
from PIL import Image, ImageDraw
import torch

from failguard.annotation_semantics import event_semantics
from failguard.bc import policy_from_checkpoint
from failguard.config import EpisodeConfig
from failguard.demonstrations import file_hash
from failguard.disturbances import DisturbanceConfig, DisturbanceExperiment
from failguard.events import flag
from failguard.phases import geometry
from failguard.runtime import run_episode, write_json


def trace(root, entry):
    return [json.loads(line) for line in (root / entry["run_directory"] / "steps.jsonl").read_text().splitlines()]


def margins(rows):
    close = stable = opening = None
    streak, held = 0, False
    transient = []
    loss = None
    for row in rows:
        frame = row["step_index"] + 1
        g = geometry(np.asarray(row["next_observation"], dtype=np.float32))
        grasped = flag(row["evaluator_info"], "is_cubeA_grasped")
        if close is None and row["base_action"][-1] < -.5 and np.linalg.norm(g["tcp"]-g["source"]) < .065:
            close = frame
        streak = streak + 1 if grasped else 0
        if streak >= 2:
            held = True
            if stable is None:
                stable = frame
        if opening is None and held and row["base_action"][-1] > 0 and np.linalg.norm((g["source"]-g["target"])[:2]) < .045 and abs(g["source"][2]-g["target"][2]-.04) < .035:
            opening = frame
        if held and not grasped and loss is None and row["base_action"][-1] < 0 and g["source"][2] > .03:
            loss = frame
        if loss is not None and streak >= 2:
            transient.append((loss, frame))
            loss = None
    return {"close": close, "stable": stable, "opening": opening, "transient": transient}


if __name__ == "__main__":
    torch.set_num_threads(1)
    output = Path("data/audits/pre-m5-v1")
    output.mkdir(parents=True, exist_ok=False)
    index = json.loads(Path("data/processed/stackcube-rollouts-v1/manifest.json").read_text())
    core_root = Path("data/processed/stackcube-rollouts-v1") / index["collection_root"]
    by_id = {e["case_id"]: e for e in index["episodes"]}
    chosen, used = [], set()
    def choose(root, entry, role, anchor=None):
        if entry["case_id"] in used:
            return
        used.add(entry["case_id"])
        chosen.append((root, entry, role, anchor))
    # All three placement cases plus contact-noise, drop and stall boundaries.
    for recording in index["video_audit"]["recordings"]:
        if recording["review_event"]["type"] == "placement_failure" or recording["case_id"] in (
            "1b5c015df92bbf9f7bd55612", "9e4d746771296f33423e75a1", "aac62351814aeabe7a1a2630"):
            choose(core_root, by_id[recording["case_id"]], "frozen_failure_boundary", recording["review_event"])
    ordinary = next(e for e in index["episodes"] if e["partition"] == "train" and e["disturbance"]["family"] == "none" and e["summary"]["success"])
    choose(core_root, ordinary, "ordinary_success")
    recovered = next(e for e in index["episodes"] if e["partition"] == "validation" and e["summary"]["success"] and e["summary"]["experiment"]["failure_events"])
    choose(core_root, recovered, "success_after_operational_failure", recovered["summary"]["experiment"]["failure_events"][0])
    candidates = []
    for entry in index["episodes"]:
        if entry["partition"] == "train" and entry["summary"]["success"] and not entry["summary"]["experiment"]["failure_events"]:
            rows = trace(core_root, entry)
            candidates.append((entry, margins(rows)))
    for role in ("near_grasp_deadline", "near_placement_deadline", "transient_grasp_loss_success"):
        scored = []
        for entry, m in candidates:
            if entry["case_id"] in used:
                continue
            if role == "near_grasp_deadline" and m["close"] and m["stable"] and m["stable"] > m["close"]:
                scored.append((m["stable"]-m["close"], entry, (m["close"], m["stable"])))
            elif role == "near_placement_deadline" and m["opening"]:
                scored.append((entry["summary"]["steps"]-m["opening"], entry, (m["opening"], entry["summary"]["steps"])))
            elif role == "transient_grasp_loss_success" and m["transient"]:
                a, b = max(m["transient"], key=lambda p: p[1]-p[0])
                scored.append((b-a, entry, (a, b)))
        if scored:
            _, entry, anchor = max(scored, key=lambda p: (p[0], p[1]["case_id"]))
            choose(core_root, entry, role, anchor)
    supplement_root = Path("data/rollouts/stackcube-nominal-supplement-v1")
    supplement = json.loads((supplement_root / "manifest.json").read_text())
    for entry in [e for e in supplement["episodes"] if e["status"] == "complete" and e["partition"] == "train" and any(
        v["type"] == "placement_failure" for v in e["summary"]["experiment"]["failure_events"])][:2]:
        anchor = next(v for v in entry["summary"]["experiment"]["failure_events"] if v["type"] == "placement_failure")
        choose(supplement_root, entry, "new_nominal_placement", anchor)
    checkpoint_path = Path("data/checkpoints/stackcube-bc-v1/policy.pt")
    saved = torch.load(checkpoint_path, weights_only=False, map_location="cpu")
    policy = policy_from_checkpoint(saved)
    metadata = {"kind": "behavior_cloning", "checkpoint": str(checkpoint_path.resolve()), "checkpoint_sha256": file_hash(checkpoint_path),
                "training_seed": 0, "contract_id": saved["settings"]["contract"]["id"]}
    result = {"status": "recording", "scope": "Training and validation only; test labels/outcomes do not influence audit selection", "cases": []}
    for root, entry, role, anchor in chosen:
        source_rows = trace(root, entry)
        if entry.get("video"):
            directory = root / entry["video"]["run_directory"]
        else:
            config = EpisodeConfig(task="StackCube-v1", controller="pd_ee_delta_pos", seed=entry["environment_seed"],
                render=True, output_dir=str(output / "runs" / entry["case_id"]))
            experiment = DisturbanceExperiment(DisturbanceConfig(**entry["disturbance"]))
            directory, summary = run_episode(config, policy, metadata, experiment)
            signature = lambda events: [(e["type"], e["onset_frame"], e["confirmation_frame"]) for e in events]
            assert summary["steps"] == entry["summary"]["steps"] and summary["success"] == entry["summary"]["success"]
            assert signature(summary["experiment"]["failure_events"]) == signature(entry["summary"]["experiment"]["failure_events"])
        rows = [json.loads(line) for line in (directory / "steps.jsonl").read_text().splitlines()]
        drift = float(np.max(abs(np.asarray([r["next_observation"] for r in rows])-np.asarray([r["next_observation"] for r in source_rows]))))
        assert drift == 0
        events = entry["summary"]["experiment"]["failure_events"]
        semantics = [event_semantics(event, source_rows) for event in events]
        if isinstance(anchor, dict):
            first, last = anchor["onset_frame"], anchor["confirmation_frame"]
        elif anchor:
            first, last = anchor
        else:
            first, last = max(1, len(rows)-20), len(rows)
        start, end = max(1, first-5), min(len(rows), last+10)
        frames = list(range(start, end+1))
        columns, tile_width, tile_height = 8, 192, 224
        sheet = Image.new("RGB", (columns*tile_width, 64+((len(frames)+columns-1)//columns)*tile_height), "white")
        ImageDraw.Draw(sheet).text((3, 2), f"{entry['case_id']} seed={entry['environment_seed']} {role} success={entry['summary']['success']}\nAll controls {start}..{end}; frozen onset/attempt={first}; criterion/evidence={last}; no test episodes", fill="black")
        with imageio.get_reader(directory / "rollout.mp4") as reader:
            assert reader.count_frames() == len(rows) and reader.get_meta_data()["fps"] == 20
            for i, frame in enumerate(frames):
                row = rows[frame-1]
                tile = Image.new("RGB", (tile_width, tile_height), "white")
                tile.paste(Image.fromarray(reader.get_data(frame-1)).resize((192, 192)), (0, 32))
                g = geometry(row["next_observation"])
                ImageDraw.Draw(tile).text((2, 1), f"f={frame} grasp={flag(row['evaluator_info'],'is_cubeA_grasped')}\nz={g['source'][2]:.3f} width={g['width']:.3f}", fill="black")
                sheet.paste(tile, ((i%columns)*tile_width, 64+(i//columns)*tile_height))
        sheet_path = output / f"{entry['case_id']}.jpg"
        sheet.save(sheet_path, quality=90)
        record = {"case_id": entry["case_id"], "environment_seed": entry["environment_seed"], "partition": entry["partition"],
                  "role": role, "success": entry["summary"]["success"], "events": events, "semantics": semantics,
                  "source_trace_sha256": file_hash(root / entry["run_directory"] / "steps.jsonl"),
                  "video": str(directory / "rollout.mp4"), "video_sha256": file_hash(directory / "rollout.mp4"),
                  "source_root": str(root), "source_run": entry["run_directory"],
                  "frames": frames, "sheet": str(sheet_path), "rendered_rerun_drift": drift, "visual_review": "pending"}
        result["cases"].append(record)
        write_json(output / "manifest.json", result)
        print(json.dumps({"recorded": len(result["cases"]), "total": len(chosen), "role": role, "case_id": entry["case_id"], "frames": len(frames)}), flush=True)
    result["status"] = "awaiting_dense_visual_review"
    write_json(output / "manifest.json", result)
