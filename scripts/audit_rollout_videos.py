"""Record development-only event-boundary strips for visual label inspection."""

import argparse
from collections import defaultdict
import json
from pathlib import Path

import imageio.v2 as imageio
import numpy as np
from PIL import Image, ImageDraw
import torch

from failguard import snapshot
from failguard.bc import policy_from_checkpoint
from failguard.config import EpisodeConfig
from failguard.demonstrations import file_hash
from failguard.disturbances import DisturbanceConfig, DisturbanceExperiment
from failguard.rollout_dataset import physical_digest
from failguard.rollouts import digest
from failguard.runtime import run_episode, write_json


def select_cases(cases, count=24):
    failures = [c for c in cases if not c["summary"]["success"]]
    buckets = defaultdict(list)
    for case in failures:
        types = [e["type"] for e in case["summary"]["experiment"]["failure_events"]]
        category = next((name for name in ("placement_failure", "grasp_failure", "object_drop") if name in types), "timeout_only")
        key = (category, case["disturbance"]["family"], case["disturbance"]["severity"])
        buckets[key].append(case)
    selected, seeds = [], set()
    priority = {"placement_failure": 0, "grasp_failure": 1, "object_drop": 2, "timeout_only": 3}
    ordered = sorted(buckets, key=lambda k: (priority[k[0]], k[1:]))
    while len(selected) < count:
        progress = False
        for key in ordered:
            available = [c for c in buckets[key] if c["environment_seed"] not in seeds]
            if not available:
                continue
            case = min(available, key=lambda c: (c["environment_seed"], c["case_id"]))
            selected.append(case)
            seeds.add(case["environment_seed"])
            progress = True
            if len(selected) == count:
                break
        if not progress:
            raise ValueError("Not enough distinct failing development seeds for audit")
    # Also inspect successful episodes that contain an earlier physical event;
    # episode success must not silently relabel their predictive targets negative.
    extra = [c for c in cases if c["summary"]["success"] and any(e["type"] in (
        "grasp_failure", "object_drop", "placement_failure") for e in c["summary"]["experiment"]["failure_events"])]
    selected += sorted(extra, key=lambda c: (c["environment_seed"], c["case_id"]))[:2]
    return selected


def signature(events):
    return [(e["type"], e["onset_frame"], e["confirmation_frame"]) for e in events]


def audit(args):
    manifest = json.loads((args.collection / "manifest.json").read_text())
    settings = manifest["settings"]
    start = settings["partitions"]["train"]["start_seed"]
    prefix = [c for c in manifest["episodes"] if c["partition"] == "train" and c["environment_seed"] < start + args.selection_seeds]
    if any(c["status"] != "complete" for c in prefix):
        raise ValueError("Declared training prefix is not fully collected")
    cases = select_cases(prefix, settings["audit_failure_videos"])
    output = args.collection / "audit"
    path = output / "manifest.json"
    if args.resume:
        result = json.loads(path.read_text())
        if result["collection_id"] != manifest["collection_id"] or result["selected_cases"] != [c["case_id"] for c in cases]:
            raise ValueError("Audit selection changed")
    else:
        output.mkdir(exist_ok=False)
        result = {"status": "recording", "collection_id": manifest["collection_id"],
                  "selection": {"training_prefix_seeds": args.selection_seeds, "failed_episodes": 24,
                                "rule": "Round-robin event/family/severity strata, distinct failing seeds, plus up to two successful episodes with earlier physical events"},
                  "selected_cases": [c["case_id"] for c in cases], "recordings": []}
        write_json(path, result)
    torch.set_num_threads(1)
    checkpoint_path = Path(settings["checkpoint"])
    if file_hash(checkpoint_path) != settings["checkpoint_sha256"]:
        raise ValueError("Frozen checkpoint changed")
    saved = torch.load(checkpoint_path, map_location="cpu", weights_only=False)
    policy = policy_from_checkpoint(saved)
    metadata = {"kind": "behavior_cloning", "checkpoint": str(checkpoint_path.resolve()),
                "checkpoint_sha256": settings["checkpoint_sha256"], "training_seed": 0,
                "contract_id": saved["settings"]["contract"]["id"]}
    for case in cases:
        if any(r["case_id"] == case["case_id"] for r in result["recordings"]):
            continue
        source = args.collection / case["run_directory"]
        if file_hash(source / "steps.jsonl") != case["artifact_sha256"]["steps.jsonl"]:
            raise ValueError("Source trace changed")
        config = EpisodeConfig(task="StackCube-v1", controller="pd_ee_delta_pos", seed=case["environment_seed"],
                               policy_seed=case["policy_seed"], render=True,
                               output_dir=str(output / "runs" / case["case_id"]))
        experiment = DisturbanceExperiment(DisturbanceConfig(**case["disturbance"]))
        directory, summary = run_episode(config, policy, metadata, experiment)
        expected = case["summary"]
        if (summary["success"] != expected["success"] or summary["steps"] != expected["steps"]
                or signature(summary["experiment"]["failure_events"]) != signature(expected["experiment"]["failure_events"])):
            raise AssertionError(f"Rendered rerun has different event timing: {case['case_id']}")
        first = physical_digest(snapshot.load(source / "initial-state.pt")["physical_state"])
        second = physical_digest(snapshot.load(directory / "initial-state.pt")["physical_state"])
        if first != second:
            raise AssertionError("Rendered rerun has different initial physical state")
        source_rows = [json.loads(line) for line in (source / "steps.jsonl").read_text().splitlines()]
        rows = [json.loads(line) for line in (directory / "steps.jsonl").read_text().splitlines()]
        drift = float(np.max(abs(np.asarray([r["next_observation"] for r in source_rows]) - np.asarray([r["next_observation"] for r in rows]))))
        events = summary["experiment"]["failure_events"]
        event = next((e for e in events if e["type"] == "placement_failure"), None)
        event = event or next((e for e in events if e["type"] in ("grasp_failure", "object_drop")), events[0])
        onset, confirmation = event["onset_frame"], event["confirmation_frame"]
        selected_frames = [max(1, event["evidence"].get("window_start_frame", onset - 5)), max(1, onset - 1), onset, confirmation,
                           min(summary["steps"], confirmation + 5), summary["steps"]]
        tiles = []
        with imageio.get_reader(directory / "rollout.mp4") as reader:
            frames = reader.count_frames()
            assert frames == summary["steps"] and reader.get_meta_data()["fps"] == 20
            for frame in selected_frames:
                pixels = reader.get_data(frame - 1)
                row = rows[frame - 1]
                width = sum(row["next_observation"][0][7:9])
                z = row["next_observation"][0][27]
                grasped = row["evaluator_info"]["is_cubeA_grasped"][0]
                tile = Image.new("RGB", (256, 290), "white")
                tile.paste(Image.fromarray(pixels).resize((256, 256)), (0, 34))
                ImageDraw.Draw(tile).text((3, 2), f"frame {frame}; z={z:.3f}; width={width:.3f}\ngrasped={grasped}", fill="black")
                tiles.append(tile)
        strip = Image.new("RGB", (1536, 322), "white")
        ImageDraw.Draw(strip).text((3, 2), f"{case['case_id']} seed {case['environment_seed']} {case['disturbance']['family']} {case['disturbance']['severity']} | {event['type']} onset {onset} confirmed {confirmation} | success={summary['success']}", fill="black")
        for column, tile in enumerate(tiles):
            strip.paste(tile, (column * 256, 32))
        strip_path = output / f"{case['case_id']}.jpg"
        strip.save(strip_path)
        recording = {"case_id": case["case_id"], "environment_seed": case["environment_seed"],
                     "source_steps_sha256": case["artifact_sha256"]["steps.jsonl"],
                     "run_directory": directory.relative_to(args.collection).as_posix(),
                     "video": (directory / "rollout.mp4").relative_to(args.collection).as_posix(),
                     "video_sha256": file_hash(directory / "rollout.mp4"), "frames": frames,
                     "success": summary["success"], "family": case["disturbance"]["family"],
                     "severity": case["disturbance"]["severity"], "events": events,
                     "review_event": event, "review_frames": selected_frames,
                     "frame_strip": strip_path.relative_to(args.collection).as_posix(),
                     "max_rendered_rerun_observation_drift": drift,
                     "onset_and_confirmation_match_source": True, "visual_review": "pending"}
        result["recordings"].append(recording)
        write_json(path, result)
        print(json.dumps({"recorded": len(result["recordings"]), "total": len(cases), "case_id": case["case_id"],
                          "type": event["type"], "success": summary["success"], "rerun_drift": drift}), flush=True)
    # Four episode strips per page; every selected video has boundary evidence.
    pages = []
    for start_index in range(0, len(result["recordings"]), 4):
        selected = result["recordings"][start_index:start_index + 4]
        page = Image.new("RGB", (1536, 322 * len(selected)), "white")
        for line, recording in enumerate(selected):
            page.paste(Image.open(args.collection / recording["frame_strip"]), (0, 322 * line))
        page_path = output / f"review-page-{start_index // 4 + 1:02}.jpg"
        page.save(page_path)
        pages.append(page_path.relative_to(args.collection).as_posix())
    result.update(status="awaiting_visual_review", review_pages=pages)
    write_json(path, result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--collection", type=Path, default=Path("data/rollouts/stackcube-v1"))
    parser.add_argument("--selection-seeds", type=int, default=40)
    parser.add_argument("--resume", action="store_true")
    audit(parser.parse_args())
