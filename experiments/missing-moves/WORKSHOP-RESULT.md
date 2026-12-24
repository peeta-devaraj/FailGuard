# Workshop result

23 December 2026. One round, 404 simulated runs, 7.5 minutes, highest memory in use 11.6 GB. The approved limit was 1,212 runs and 1 hour.

**This is not evidence.** These are the cases the moves were designed around. Only the main run on new layouts can test the explanation.

## Result

Today's recovery first reproduced all 96 old results exactly, step for step. The two new moves then passed every gate in the first round, so I stopped and froze them. They were never adjusted after seeing a simulated result.

| Gate, fixed in the plan | Needed | Carry and place | Pick up beside target |
|---|---:|---:|---:|
| Move finishes properly | 60% of starts | 16 of 22 (73%) | 25 of 27 (93%) |
| Rescues its own problem | 10 of 30, 8 of 24 | 21 of 30 | 23 of 24 |

| Version | Stacked, of 96 |
|---|---:|
| Today's recovery | 42 |
| Today's + carry | 63 |
| Today's + pickup | 65 |
| Today's + both | 86 |

With both moves, none of the 42 cases that already stacked was broken (at most 2 allowed). All 20 clean runs stacked, and neither move started in any of them.

I rechecked this from the raw recordings. Every success matches the cube's final position, and no run went over 200 steps, two recovery moves or the speed limit.

## What to know before trusting it

- **The carry move does the placing itself.** In 16 of its 22 starts the script, not the policy, put the cube on the target. A rescue therefore means "the robot had a way to finish", not "the policy recovered".
- **In 6 rescued cases the fault had never struck before.** The robot was stuck first. The carry brought the cube near the target, the fault then struck, and the robot recovered.
- **The pickup can nudge the target cube.** In 2 successful runs the target ended about 22 mm from where it started. The simulator still counts these as stacked.
- **The 10 remaining failures:** nine carries never started, because too little time was left or the cube was outside the allowed workspace. One cube was so close to the target that no clear approach was found.

## Frozen for the main run

The code is in `main/`, with file fingerprints in `main/frozen.json`. The moves are byte for byte the workshop version.

- **Dummy moves:** holding still for 38 control steps in place of a carry, and backing away for 29 or 58 steps in place of a pickup. These are the typical lengths seen in the workshop.
- **Fair sensing:** positions 5 mm jittery, 5 mm steadily off and 0.25 s late, averaged for up to 2 seconds while a cube is still. Hand and fingers are known at once. Cube angles are late but otherwise exact.
- **Gripper-only alarm:** fires when the hand is told to close and its fingers are nearer together than a cube is wide.
- **Pass marks:** in `main/analysis.py`, as written in the plan.

Offline checks: the main-run code gave the same command as the workshop on all 58,114 recorded steps. The dummy, late-start, sensing and script versions have only been tried in a rough motion model. They have not met the real simulator.

## Proposed addition: a rehearsal

The plan did not include this. Its workshop covered only the versions with real moves, so the eight other versions would meet the simulator for the first time in the main run, where nothing may be changed.

I propose 676 runs on the same known cases, about 15 minutes, using part of the 808 unused workshop runs. It is a check for faults in the code. If something is broken I fix it, record the change and freeze again. The new moves and pass marks stay as they are.
