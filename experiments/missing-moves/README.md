# Were missing moves the limit? The plan, published before the run

The [288-case study](../../paper/paper.pdf) suggested that recovery failed because the robot lacked the right moves. This study tests that by adding two moves and running 8,024 simulated trials on 100 new layouts.

**Status on 24 December 2026: the main run has not started.** This folder is public first so that anyone can check that the pass marks came before the results. The result will be reported whether it passes or fails.

| File | Contents |
| --- | --- |
| [PLAN.md](PLAN.md) | The question, the twelve versions, the layouts and the pass marks. Later changes are dated |
| [WORKSHOP-RESULT.md](WORKSHOP-RESULT.md) | How the two moves were tried on known cases. Not evidence |
| [REHEARSAL-RESULT.md](REHEARSAL-RESULT.md) | A check that every version works, on known cases. Not evidence |
| `run-code-fingerprints.json` | SHA-256 of the frozen moves, runner and analysis. The plan calls this file `main/frozen.json` |
| `reporting-fingerprints.json` | SHA-256 of the plan, and of the tools that write the paper and recount the data |

The code and every recording will be published with the result. The fingerprints will show whether anything changed after this date.

To check the plan, run `sha256sum PLAN.md` and compare it with `reporting-fingerprints.json`.
