"""Reannotate pilot observations and assert that the physical protocol is unchanged.

Original logs/reports are retained beside the revised annotations. This permits
phase/label refinement without re-simulating or changing recorded physics/actions.
"""

import argparse
from collections import Counter
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from failguard.demonstrations import file_hash
from failguard.disturbances import DisturbanceConfig, DisturbanceExperiment
from failguard.runtime import write_json


def audit(path, revision):
    report = json.loads(path.read_text())
    original = path.with_suffix(f".pre-{revision}.json")
    if original.exists():
        raise ValueError("Already annotated; choose the original experiment report")
    original.write_text(path.read_text(), encoding="utf-8")
    changes = 0
    rows = report.get("episodes", report.get("examples"))
    for row in rows:
        directory = Path(row["run_directory"])
        logpath = directory / "steps.jsonl"
        lines = [json.loads(line) for line in logpath.read_text().splitlines()]
        old_summary = row["experiment"]
        mass = next((event.get("mass_kg", .064) for event in old_summary["disturbances"]), .064)
        env = SimpleNamespace(unwrapped=SimpleNamespace(sim_freq=100,
                              cubeA=SimpleNamespace(_bodies=[SimpleNamespace(mass=mass)], apply_force=lambda force: None)))
        experiment = DisturbanceExperiment(DisturbanceConfig(**old_summary["config"]))
        experiment.reset(lines[0]["observation"])
        revised = []
        for record in lines:
            step = record["step_index"]
            phase = experiment.phases.phase
            executed, events = experiment.before_step(env, record["observation"], record["base_action"], step)
            np.testing.assert_array_equal(executed, record["executed_action"])
            # Same timing, force vector and every overridden command are required.
            if json.dumps(events, sort_keys=True) != json.dumps(record["disturbance_event"], sort_keys=True):
                raise AssertionError("Physical disturbance changed during annotation")
            failures = experiment.after_step(record["next_observation"], record["base_action"],
                                              record["evaluator_info"], step, record["truncated"])
            changes += record["task_phase"] != phase or record["failure_event"] != failures
            record.update(task_phase=phase, failure_event=failures)
            revised.append(json.dumps(record, allow_nan=False))
        logpath.replace(directory / f"steps.pre-{revision}.jsonl")
        logpath.write_text("\n".join(revised) + "\n", encoding="utf-8")
        row["experiment"] = experiment.summary()
        summary = json.loads((directory / "summary.json").read_text())
        write_json(directory / f"summary.pre-{revision}.json", summary)
        summary["experiment"] = experiment.summary()
        write_json(directory / "summary.json", summary)
        manifest = json.loads((directory / "manifest.json").read_text())
        manifest["annotation_revision"] = revision
        manifest["steps_sha256"] = file_hash(logpath)
        write_json(directory / "manifest.json", manifest)
    for cell in report.get("cells", []):
        selected = [r for r in report["episodes"] if r["family"] == cell["family"] and r["severity"] == cell["severity"]]
        cell["failure_event_counts"] = dict(Counter(e["type"] for r in selected for e in r["experiment"]["failure_events"]))
    report["annotation_audit"] = {"episodes": len(rows), "changed_annotation_steps": changes,
                                  "physical_commands_and_disturbances_unchanged": True,
                                  "original_report": str(original), "revision": revision}
    write_json(path, report)
    print(report["annotation_audit"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("report", type=Path)
    parser.add_argument("--revision", default="lift-height-and-release-v1")
    args = parser.parse_args()
    audit(args.report, args.revision)
