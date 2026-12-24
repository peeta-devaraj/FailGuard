# Rehearsal result

24 December 2026. 676 simulated runs on the known workshop cases, 22 minutes, highest memory in use 12.3 GB. No run failed and nothing in the code needed changing, so the frozen files are the ones recorded in `main/frozen.json`.

**This is not evidence.** It only shows that every version of the main run works as designed.

| Version | Stacked | Today, same cases, exact sensing | Both moves, same cases, exact sensing |
|---|---:|---:|---:|
| Both moves, repeated | 39 of 48 | 17 | 39 |
| Dummy moves | 23 of 48 | 17 | 39 |
| Both, 0.5 s late | 33 of 48 | 17 | 39 |
| Both, 1 s late | 31 of 48 | 17 | 39 |
| Today, fair sensing | 44 of 96 | 42 | 86 |
| Both, fair sensing | 85 of 96 | 42 | 86 |
| Today, gripper-only alarm | 42 of 96 | 42 | 86 |
| Both, gripper-only alarm | 84 of 96 | 42 | 86 |

All 100 clean runs stacked, across the five versions tried.

## Checks

- Both moves gave exactly the same 48 runs as in the workshop, step for step.
- Late versions started exactly 10 or 20 control steps later in all 35 cases where both had a first move.
- Every success matches the cube's final position. No run passed 200 steps or two recovery moves.
- A saved fault state reloads exactly, which resuming after a stop depends on. Stopping and resuming has not been tried with the simulator itself.

## Worth knowing before the main run

- **The script alone stacked all 20 clean runs, with no trained policy.** In this simple task the scripted moves can do the whole job. The study can still say what limited recovery, but it cannot claim that the policy is needed. The main run measures this on 100 clean layouts.
- **Pausing alone helped a little:** 23 of 48 against 17. That is why the main claim must also beat the dummy moves.
- **Being late cost something here:** 39, then 33, then 31 of 48.

These cases were chosen because today's recovery fails on them, so none of these gaps should be expected at this size in the main run.
