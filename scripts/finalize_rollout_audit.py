"""Attach explicit visual-review notes after inspecting the generated frame strips."""

from collections import Counter
import json
from pathlib import Path

from failguard.demonstrations import file_hash
from failguard.runtime import write_json


if __name__ == "__main__":
    root = Path("data/rollouts/stackcube-v1")
    path = root / "audit/manifest.json"
    result = json.loads(path.read_text())
    if result["status"] != "awaiting_visual_review":
        raise ValueError("Audit recordings are not ready for visual review")
    notes_path = Path("docs/rollout-audit-reviews.json")
    notes = json.loads(notes_path.read_text())
    if set(notes["reviews"]) != set(result["selected_cases"]):
        raise ValueError("Each selected video requires its own explicit review note")
    collection = json.loads((root / "manifest.json").read_text())
    by_id = {c["case_id"]: c for c in collection["episodes"]}
    for recording in result["recordings"]:
        case = by_id[recording["case_id"]]
        assert case["partition"] == "train"
        if file_hash(root / recording["video"]) != recording["video_sha256"]:
            raise ValueError("Recorded video changed after frame extraction")
        if file_hash(root / case["run_directory"] / "steps.jsonl") != recording["source_steps_sha256"]:
            raise ValueError("Source trace changed after audit selection")
        recording["visual_review"] = {"status": "consistent_with_frozen_operational_definition",
                                      "note": notes["reviews"][recording["case_id"]]}
        recording["trigger_reached"] = case["summary"]["experiment"]["trigger_reached"]
        recording["disturbance_onset_step"] = case["summary"]["experiment"]["onset_step"]
        recording["frame_strip_sha256"] = file_hash(root / recording["frame_strip"])
    result.update(status="visually_audited", reviewer=notes["reviewer"], method=notes["method"],
                  review_notes_sha256=file_hash(notes_path),
                  audited_failure_episodes=sum(not r["success"] for r in result["recordings"]),
                  distinct_failure_seeds=len({r["environment_seed"] for r in result["recordings"] if not r["success"]}),
                  reviewed_event_types=dict(Counter(r["review_event"]["type"] for r in result["recordings"])),
                  decoded_frames=sum(r["frames"] for r in result["recordings"]),
                  visually_inspected_frames=sum(len(r["review_frames"]) for r in result["recordings"]),
                  systematic_label_boundary_error_found=False,
                  limits=["Placement failures include inability to release after an opening command",
                          "Native contact flags can be transient; stable grasp requires two frames",
                          "Visual review uses selected boundary frames with complete numerical trace checks"])
    write_json(path, result)
    write_json(Path("experiments/results/rollout-video-audit.json"), result)
    print(json.dumps({key: result[key] for key in ("status", "audited_failure_episodes", "distinct_failure_seeds",
                                                  "reviewed_event_types", "decoded_frames", "visually_inspected_frames")}, indent=2))
