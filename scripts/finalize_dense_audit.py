import json
from pathlib import Path

from failguard.demonstrations import file_hash
from failguard.runtime import write_json


if __name__ == "__main__":
    root = Path("data/audits/pre-m5-v1")
    path = root / "manifest.json"
    result = json.loads(path.read_text())
    notes_path = Path("docs/dense-audit-reviews.json")
    notes = json.loads(notes_path.read_text())
    assert set(notes["reviews"]) == {case["case_id"] for case in result["cases"]}
    for case in result["cases"]:
        assert file_hash(Path(case["source_root"])/case["source_run"]/"steps.jsonl") == case["source_trace_sha256"]
        assert file_hash(case["video"]) == case["video_sha256"]
        assert case["partition"] in ("train", "validation")
        assert case["frames"] == list(range(case["frames"][0], case["frames"][-1]+1))
        case["visual_review"] = {"status": "reviewed", "note": notes["reviews"][case["case_id"]]}
        case["sheet_sha256"] = file_hash(case["sheet"])
    sensitive = [case["case_id"] for case in result["cases"] if any(
        values["15"]["status"] != values["20"]["status"] for values in case["placement_deadline_sensitivity"])]
    result.update(status="dense_visual_review_complete", reviewer=notes["reviewer"], method=notes["method"],
                  review_notes_sha256=file_hash(notes_path), contiguous_frames_reviewed=sum(len(c["frames"]) for c in result["cases"]),
                  deadline_sensitive_cases=sensitive, original_v1_labels_unchanged=True,
                  annotation_corrections=["Require two consecutive ungrasped flags for stable-release evidence",
                                          "Keep attempt/onset, stable-release evidence and criterion-met timestamps separate",
                                          "Successful control segments are named by observed behavior rather than unverified near-deadline claims"],
                  limits=["Placement failure is an operational deadline label and can precede eventual success",
                          "Report lead time relative to both retrospective onset and criterion-met time",
                          "This sampled agent audit does not establish a population annotation-error rate"])
    write_json(path, result)
    write_json(Path("experiments/results/dense-label-audit.json"), result)
    print(json.dumps({"status": result["status"], "segments": len(result["cases"]),
                      "frames": result["contiguous_frames_reviewed"], "deadline_sensitive_cases": sensitive}))
