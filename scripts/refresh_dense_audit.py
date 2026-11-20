"""Add stable-release/deadline semantics and extend the complete stall window."""

import json
from pathlib import Path

import imageio.v2 as imageio
from PIL import Image, ImageDraw

from failguard.annotation_semantics import event_semantics, placement_deadline_sensitivity
from failguard.events import flag
from failguard.phases import geometry
from failguard.runtime import write_json


if __name__ == "__main__":
    root = Path("data/audits/pre-m5-v1")
    path = root / "manifest.json"
    result = json.loads(path.read_text())
    original = root / "manifest.pre-semantics-v1.json"
    if original.exists():
        raise ValueError("Audit refresh already applied")
    original.write_bytes(path.read_bytes())
    for case in result["cases"]:
        source = Path(case["source_root"]) / case["source_run"] / "steps.jsonl"
        rows = [json.loads(line) for line in source.read_text().splitlines()]
        case["semantics"] = [event_semantics(event, rows) for event in case["events"]]
        case["placement_deadline_sensitivity"] = [placement_deadline_sensitivity(event, rows)
                                                  for event in case["events"] if event["type"] == "placement_failure"]
        if case["role"] == "near_grasp_deadline":
            case["role"] = "successful_grasp_boundary"
        if case["role"] == "near_placement_deadline":
            case["role"] = "successful_placement_boundary"
        stall = next((event for event in case["events"] if event["type"] == "stalled_execution"), None)
        if case["case_id"] == "aac62351814aeabe7a1a2630" and stall:
            case["frames"] = list(range(max(1, stall["evidence"]["window_start_frame"]-5), min(len(rows), stall["confirmation_frame"]+10)+1))
        frames = case["frames"]
        sheet_path = Path(case["sheet"])
        sheet_path.with_suffix(".pre-semantics.jpg").write_bytes(sheet_path.read_bytes())
        sheet = Image.new("RGB", (1536, 64+((len(frames)+7)//8)*224), "white")
        event_text = "; ".join(f"{e['type']} onset={e['onset_frame']} criterion={e['confirmation_frame']}" for e in case["events"]) or "no failure event"
        ImageDraw.Draw(sheet).text((3, 2), f"{case['case_id']} {case['role']} success={case['success']}\nEvery control {frames[0]}..{frames[-1]}; {event_text}", fill="black")
        with imageio.get_reader(case["video"]) as reader:
            for i, frame in enumerate(frames):
                row = rows[frame-1]
                g = geometry(row["next_observation"])
                tile = Image.new("RGB", (192, 224), "white")
                tile.paste(Image.fromarray(reader.get_data(frame-1)).resize((192, 192)), (0, 32))
                ImageDraw.Draw(tile).text((2, 1), f"f={frame} grasp={flag(row['evaluator_info'],'is_cubeA_grasped')}\nz={g['source'][2]:.3f} width={g['width']:.3f}", fill="black")
                sheet.paste(tile, ((i%8)*192, 64+(i//8)*224))
        sheet.save(sheet_path, quality=90)
    result["annotation_review_revision"] = "stable-release-and-deadline-sensitivity-v1"
    write_json(path, result)
    print(json.dumps({"cases": len(result["cases"]), "contiguous_frames": sum(len(case["frames"]) for case in result["cases"])}))
