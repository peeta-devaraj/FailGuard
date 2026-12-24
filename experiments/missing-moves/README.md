# Were missing moves the limit?

The [288-case study](../../paper/paper.pdf) suggested that recovery failed because the robot lacked the right moves. This study tested that by adding two scripted moves and running 8,024 simulated trials on 100 new layouts.

**Result, 24 December 2026.** The robot stacked 474 of 600 cases with the earlier study's rule and 561 with both new moves, a gain of 14.5 percentage points (95% range 9.8 to 19.3). All seven claims met the marks set in advance. This is good evidence that a lack of suitable moves limited recovery in this task. It does not show that this was the only limit. **[Read the paper](paper.pdf)**, including what it does not show.

**Check it.** The [recordings, code and recount script](https://github.com/peeta-devaraj/FailGuard-missing-moves-data) are in their own repository.

**The plan came first.** The plan and code fingerprints were [published](https://github.com/peeta-devaraj/FailGuard/pull/4) at 05:15 UTC, and the first main run started at 06:56 UTC.

| File | Contents |
| --- | --- |
| [paper.pdf](paper.pdf) | The result, the method and the limits. The charts are in `figures/` |
| [CHANGES-AFTER-RUN.md](CHANGES-AFTER-RUN.md) | One departure from the plan, and the corrections made after an outside audit. The `code/` files it names are in the data repository |
| [PLAN.md](PLAN.md) | The question, the twelve versions, the layouts and the pass marks. Later changes are dated |
| [WORKSHOP-RESULT.md](WORKSHOP-RESULT.md) | How the two moves were tried on known cases. Not evidence |
| [REHEARSAL-RESULT.md](REHEARSAL-RESULT.md) | A check that every version works, on known cases. Not evidence |
| `run-code-fingerprints.json` | SHA-256 of the frozen moves, runner and analysis. The plan calls this file `main/frozen.json` |
| `reporting-fingerprints.json` | SHA-256 of the plan, and of the tools that write the paper and recount the data |

The six run files still match their fingerprints. Four reporting files changed after the run, and CHANGES-AFTER-RUN.md lists why, with both fingerprints.

To check the plan, run `sha256sum PLAN.md` and compare it with `reporting-fingerprints.json`.
