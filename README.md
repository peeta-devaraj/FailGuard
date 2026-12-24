# FailGuard

**What actually limits robot recovery: noticing in time, choosing the right response, or having a response that works?**

FailGuard studies that question in one small simulated task. A Panda arm picks up a red cube and stacks it on a teal one. We plan 288 faults that knock the cube away or force the gripper open, 279 of which struck, then replay the same moment with different recovery choices.

![Every one of the 288 cases under the fixed rule](paper/figures/atlas.svg)

*Each square is one case. Filled: the fixed rule stacked it. Crossed: none of the ten recorded choices did.*

## What we found

- **A simple rule helped a lot.** Completed stacks rose from 67 to 234 of 288 when the robot regrasped if it could and otherwise realigned.
- **No other recovery rescued the rest.** Other start times, another first move and another rule stacked none of the 54 cases the rule failed.
- **That points at the moves.** In 28 of the 54, the robot ended still holding the cube, with no recovery move for carrying it to the target. We then tested that lead, below.
- **Learning did not win.** In an earlier 36-trial study, a fixed retry stacked 36, a learned recovery policy 19 and no recovery 16.

The [two-page paper](paper/paper.pdf) has the method, the intervals and the limits.

### Then we added the missing moves

We gave the robot two scripted moves, one to carry a held cube to the target and one to pick up a cube lying beside it. We tested them on 100 new layouts with six planned faults each. [The plan and its pass marks](experiments/missing-moves/README.md) were published before the run.

| Version | Stacked, of 600 |
| --- | ---: |
| No recovery | 136 |
| The simple rule from the first study | 474 |
| The same rule and two dummy moves that only pause | 480 |
| The same rule and both new moves | **561** |

- **The gain is 14.5 percentage points** (95% range 9.8 to 19.3), and all seven claims met their marks. It was about as large when recovery had noisy, late positions.
- **It is not proof that moves were the only limit.** 39 cases still failed, 17 of the 87 rescues repaired the policy's own failure before any fault, and a script was in control at the end of 48.
- **The policy may not be needed here.** A script without it stacked all 100 runs that had no fault. The policy alone stacked 91.

The [paper on the new moves](experiments/missing-moves/paper.pdf) explains all of this. The [8,024 recordings and their recount script](https://github.com/peeta-devaraj/FailGuard-missing-moves-data) are public.

## Check the numbers yourself

The first study's recordings are in their own repository, because they take about 290 MB:

```
git clone --depth 1 https://github.com/peeta-devaraj/FailGuard-recovery-data.git
cd FailGuard-recovery-data
python recount.py
```

This needs Git, Python 3.9 or newer and nothing else. It takes about a minute. It checks every file, rereads the outcome of all 3,721 recordings from their raw steps, and stops with an error if anything differs. That repository's README describes every field.

The new study works the same way: clone [FailGuard-missing-moves-data](https://github.com/peeta-devaraj/FailGuard-missing-moves-data), about 200 MB, and run `python recount.py` there.

## Look at the recordings

**[Open the live site](https://failguard-zeta.vercel.app/)**, or run it yourself. With Node.js 22 or newer, run this from the `site` folder and open http://127.0.0.1:8537:

```
node viewer/server.mjs --serve 8537
```

- **You decide:** a fault has just happened. Pick a response and watch the recorded result.
- **Study:** every case as one square, with all ten outcomes.
- **Experimental Lab:** step through matched recordings from a later controller.
- **Methods:** the data, the definitions and the known limits.

Nothing on the site runs a simulation. Each page replays saved recordings. There is nothing to install or build.

## How far you can reproduce this

| Level | What you need | Status |
| --- | --- | --- |
| Recount every published number | Python | Checked by GitHub on clean Linux, Windows and Mac machines: [first study](https://github.com/peeta-devaraj/FailGuard-recovery-data/actions), [new moves](https://github.com/peeta-devaraj/FailGuard-missing-moves-data/actions) |
| Replay the recordings | Node.js and a browser | Works in Chrome and Edge on Windows. No real phone has been tried |
| Run the experiment again | Linux, ManiSkill 3.0.1, the saved policy | Not possible from this repository alone |

The study's code, plans and receipts are in `experiments/harder-recovery` so you can read exactly what ran. The runner checks itself against the original archive, and that archive and the policy file are not included, so it will stop if you start it here.

## What is where

| Folder | Contents |
| --- | --- |
| `paper/` | The first study's two-page paper and its figures |
| `experiments/missing-moves/` | The study of the two new moves: plan, paper and what changed after the run |
| `site/` | The website and its recordings. It covers the first study only |
| `experiments/` | Study code, plans and results. The first run stopped on a safety check, and the amendment that followed is kept |
| `src/`, `configs/`, `tests/` | The policy, monitors and recovery moves |
| `docs/` | Method notes. [V1 overview](docs/v1_overview.md) covers the earlier 36-trial study |
| `rescue-lab/` | The V1 website, unchanged |

## Limits

One simulated task and one learned policy, with two recovery moves in the first study and four in the second. Recovery in the 288-case study already started almost at once, so its timed choices mostly measure the cost of waiting. It says little about faults noticed late. A different first move was possible in only 25 of the 48 failures that had a fault. The 48 failures that had a fault come from 16 starting layouts, so they are not 48 independent results. Nothing here was tested on a physical robot, and this is not a safety system.

## Credits

Built on [ManiSkill 3](https://arxiv.org/abs/2410.00425), SAPIEN, PyTorch, React and Three.js, with the task's official demonstrations. See [NOTICE](NOTICE) for licences. FailGuard's own code and data use Apache-2.0. The robot and table models in `site/recordings/scene/panda-assets` do not: ManiSkill licenses its assets under CC BY-NC 4.0, which does not allow commercial use. AI tools assisted with implementation, checks and writing.
