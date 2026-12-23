"""Run the approved offline regressions and meter their compute debit."""

from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
from time import perf_counter, process_time

START_WALL, START_CPU = perf_counter(), process_time()
os.environ["CUDA_VISIBLE_DEVICES"] = ""
for variable in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ[variable] = "1"

import pytest

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parents[2]
BLOCKED = ROOT.with_name("v1-calibration")
P1 = ROOT.parents[1] / "p1" / "recovery-opportunity-v1a-workspace-guard"
TESTS = [ROOT / "test_unsafe_descent.py", BLOCKED / "test_harder_schedule.py", P1 / "test_workspace_guard.py"]


class Outcomes:
    def __init__(self):
        self.suites = {test.name: Counter() for test in TESTS}

    def pytest_runtest_logreport(self, report):
        suite = self.suites[Path(report.nodeid.split("::", 1)[0]).name]
        if report.when == "call" or report.failed or report.skipped:
            suite[report.outcome] += 1


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    collector = Outcomes()
    args = ["-q", "-p", "no:cacheprovider", *(path.relative_to(REPO).as_posix() for path in TESTS)]
    exit_code = int(pytest.main(args, plugins=[collector]))
    source_files = {*TESTS, *(ROOT / name for name in ("run_offline_checks.py", "unsafe_descent_guard.py",
                                                        "run_amended_calibration.py", "verify_amended_run.py"))}
    suite_ok = all(counts["passed"] and not (counts["failed"] or counts["skipped"])
                   for counts in collector.suites.values())
    passed = exit_code == 0 and suite_ok and collector.suites["test_harder_schedule.py"]["passed"] == 18
    receipt = {
        "status": "pass" if passed else "failed",
        "exit_code": exit_code,
        "args": args,
        "suites": collector.suites,
        "native_controls": 0,
        "usage": {"wall_seconds": perf_counter() - START_WALL, "cpu_seconds": process_time() - START_CPU},
        "source_sha256": {file.relative_to(REPO).as_posix(): sha(file) for file in sorted(source_files)},
        "utc": datetime.now(timezone.utc).isoformat(),
    }
    with (ROOT / "offline-test-attempts.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(receipt, sort_keys=True) + "\n")
    print(json.dumps(receipt, sort_keys=True), flush=True)
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
