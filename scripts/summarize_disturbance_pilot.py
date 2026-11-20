"""Validate pilot artifacts, decode videos, and write the M3 evidence receipt."""

import json
from pathlib import Path

import imageio.v2 as imageio
import numpy as np
from PIL import Image, ImageDraw

from failguard import snapshot
from failguard.demonstrations import file_hash
from failguard.runtime import write_json


def read(path):
    return json.loads(Path(path).read_text())


if __name__ == "__main__":
    pilot = read("experiments/results/disturbance-pilot-v1.json")
    recoveries = read("experiments/results/disturbance-recoverability-confirmed-video.json")
    recordings = read("experiments/results/disturbance-video-audit.json")
    decoded = []
    tiles = []
    for witness in recoveries["witnesses"]:
        directory = Path(witness["artifact_directory"])
        state = snapshot.load(directory / "branch-state.pt")
        assert witness["confirmed_failure_before_branch"] in state["experiment_state"]["labels"]["events"]
        assert witness["confirmed_failure_before_branch"]["confirmation_frame"] < witness["branch_frame"]
        for branch in witness["branches"]:
            path = directory / f"{branch['method']}.mp4"
            with imageio.get_reader(path) as reader:
                frames = reader.count_frames()
                assert frames == branch["continuation_steps"] and reader.get_meta_data()["fps"] == 20
                for frame in (0, frames // 2, frames - 1):
                    pixels = reader.get_data(frame)
                    tile = Image.new("RGB", (320, 350), "white")
                    tile.paste(Image.fromarray(pixels).resize((320, 320)), (0, 30))
                    ImageDraw.Draw(tile).text((3, 2), f"{witness['family']} {witness['severity']}\n{branch['method'][:19]} t={witness['branch_frame']+frame+1} success={branch['success']}", fill="black")
                    tiles.append(tile)
            actions = [json.loads(line)["executed_action"] for line in (directory / f"{branch['method']}.jsonl").read_text().splitlines()]
            actions = np.asarray(actions)
            assert actions.shape == (frames, 4) and np.isfinite(actions).all() and abs(actions).max() <= 1
            assert branch["total_episode_steps"] <= 200
            decoded.append({"path": str(path), "frames": frames, "success": branch["success"],
                            "sha256": file_hash(path), "actions_within_bounds": True})
    sheet = Image.new("RGB", (960, 350 * 8), "white")
    for index, tile in enumerate(tiles):
        sheet.paste(tile, ((index % 3) * 320, (index // 3) * 350))
    sheet_path = Path("experiments/disturbance-pilot/recoverability-contact-sheet.jpg")
    sheet.save(sheet_path)
    cells = []
    for cell in pilot["cells"]:
        measurements = cell["measured_horizontal_metres"]
        selected = [r for r in pilot["episodes"] if r["family"] == cell["family"] and r["severity"] == cell["severity"]]
        clean = {r["seed"]: r["success"] for r in pilot["episodes"] if r["family"] == "none"}
        cells.append({**{k: v for k, v in cell.items() if k != "measured_horizontal_metres"},
                      "unreached": len(selected) - cell["trigger_reached"] if cell["family"] != "none" else None,
                      "successes_on_clean_success_seeds": sum(r["success"] for r in selected if clean[r["seed"]]),
                      "clean_success_seed_denominator": sum(clean.values()),
                      "measured_horizontal_range_metres": [min(measurements), max(measurements)] if measurements else None})
    sources = ["src/failguard/phases.py", "src/failguard/events.py", "src/failguard/disturbances.py",
               "src/failguard/runtime.py", "src/failguard/snapshot.py", "src/failguard/verification.py",
               "scripts/check_disturbance_recoverability.py", "scripts/check_disturbance_snapshot.py",
               "configs/disturbances/protocol_v1.json"]
    result = {"milestone": 3, "status": "verified development protocol", "protocol": "stackcube-disturbances-v1",
              "development_seeds": pilot["seeds"], "pilot_episodes": len(pilot["episodes"]),
              "checkpoint_sha256": pilot["checkpoint_sha256"], "initial_physical_states_matched": pilot["initial_physical_states_matched"],
              "cells": cells, "recoverability_witnesses": recoveries["witnesses"],
              "recoverability_videos": decoded, "recorded_examples": recordings["examples"],
              "annotation_audit": pilot["annotation_audit"], "snapshot_checks": read("experiments/results/disturbance-snapshot.json"),
              "source_sha256": {path: file_hash(path) for path in sources},
              "regression_test_receipt": read("experiments/results/milestone3-tests.json"),
              "limits": ["Ten development seeds; results are not held-out guarded-policy estimates",
                         "Four selected successful feasibility continuations do not estimate general recovery success",
                         "Full-horizon strict observation replay exceeded velocity tolerances in two audited contact rollouts; outcome flags matched",
                         "Phase geometry is a causal proxy; it can lag simulator-defined completion",
                         "Placement-failure boundary has focused synthetic tests but no positive pilot case"],
              "contact_sheet": str(sheet_path)}
    write_json(Path("experiments/results/milestone3.json"), result)
    print(json.dumps({"cells": cells, "videos_decoded": len(decoded), "output": "experiments/results/milestone3.json"}, indent=2))
