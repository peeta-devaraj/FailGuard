# The next study: give the robot the missing moves, then blur its senses

Draft for owner approval, 23 December 2026. Nothing in this plan has been run. Every number under "What the saved recordings show" comes from re-reading the 288-case study, with no new simulation.

## The two questions

1. **Were the 54 failures caused by missing moves?** The paper says the robot failed because its recovery had no move for the situation, and that reacting earlier or choosing differently did not help. That explanation has never been tested by adding the moves.
2. **Does recovery still work when the robot cannot see perfectly?** Today's alarm reads exact cube positions from the simulator. A real robot has estimates that are slightly wrong and slightly late.

If the new moves work but rescue nothing, our explanation is wrong, and we publish that.

## What the saved recordings show

**The 54 failures are two separate problems.** They fall in 16 of the 48 layouts, and no layout has both.

| Problem | Cases | Layouts | What happened |
|---|---:|---:|---|
| Stuck while holding | 30 | 7 | The gripper has lifted the cube but makes no progress for a full second, 26 to 58 cm from the target. In 6 of these the fault never struck. |
| Dropped beside the target | 24 | 9 | The cube lies 4.0 to 6.5 cm from the target cube, centre to centre. Today's rule refuses to pick up anything closer than 6.5 cm, so it only opens and backs away. |

- **The old carry draft was too narrow.** It allowed a carry only straight after a successful re-grasp, which covered 10 of the 54. Starting whenever progress stops for one second covers 30, of which 26 are inside the allowed workspace at that moment and 2 more soon after.
- **That start rule rarely interferes.** It would have fired in 10 of the 234 cases that stacked and in 1 of the 91 clean runs that stacked. It would also have fired in 5 of the 9 clean runs that failed.
- **The 6.5 cm rule is sometimes too cautious.** By a rough measurement, the open gripper already fits beside the target with 3 mm to spare in 9 of the 24 drops. In the other 15 the cube has to be moved away first.
- **Late readings are harmless if handled properly. Wrong positions are not.** I replayed the alarm on the recordings with errors added:

| What the alarm sees | Shoves noticed within 1 s | Forced openings noticed within 1 s | Alarm before any fault | False alarms in 100 clean runs |
|---|---:|---:|---:|---:|
| Exact positions (today) | 100% | 67% | 0% | 1 |
| Fair: 5 mm jitter, 5 mm steady error, 0.25 s late | 100% | 67% | 2% | 4 |
| Rough: 10 mm jitter, 5 mm steady error, 0.25 s late | 100% | 67% | 44% | 89 |
| Gripper opening only, no cube position | 68% | 67% | 0% | 1 |

The 33% of forced openings that are not noticed are mostly harmless: 43 of those 44 cases stacked without help. The late rows assume hand and cube readings are matched by time, as a real robot can do. The rough level already fails here, so there is no reason to simulate it.

**Earlier evidence cuts both ways.** A carry move written for the website demo has one saved successful run, taking 37 control steps (1.9 s). An older lift-and-place move was tested on 16 cases and did badly: 4 stacked, against 11 for the ordinary retry. Neither result is good enough to assume the moves will work.

## The new moves

1. **Carry and place.** Starts when the cube is held, lifted, more than 12 cm from the target and has made less than 4 mm of progress in one second. It raises, carries, lowers and releases, in at most 60 control steps. It starts from the demo's code.
2. **Pick up beside the target.** Replaces the refusal under 6.5 cm. If the open gripper fits, it grasps normally. If not, it first pushes the cube sideways, away from the target, and then grasps.

Unchanged: the trained policy, robot, cubes, friction, faults, the 10-second limit, the workspace limits, and the maximum of two recovery moves per run. Nothing is trained.

## The comparisons

Every version faces the same 600 cases: 100 new layouts, 50 native and 50 shifted, each with the same six faults as before.

| # | Version | What it tells us |
|---|---|---|
| 1 | No recovery | The floor |
| 2 | Today's recovery | The version to beat |
| 3 | Today's + carry | The carry move alone |
| 4 | Today's + pick up beside target | The pickup move alone |
| 5 | Today's + both | **The main test** |
| 6 | Today's + two dummy moves | Same start rules and same length, but the arm only holds still or backs away. Shows whether a pause alone would help. |
| 7–8 | Both moves, started 0.5 s and 1 s late | Whether timing starts to matter once the right moves exist |
| 9–10 | Today's, and both moves, with fair sensing | Whether the gain survives imperfect sensing |
| 11–12 | Today's, and both moves, with the gripper-only alarm; the moves use fair positions | Whether it survives with an alarm any real gripper could provide |

One hundred clean runs, with no fault, repeat versions 1, 2, 5, 6, 9, 10 and 12. An eighth clean version uses **the scripted moves with no policy at all**. If that stacks as well as the policy does, we say so, because a reader will ask.

The sensing errors reach only the alarm and the recovery moves. The policy keeps exact positions, because it was never trained on imperfect ones and would fail for a different reason. The study therefore tests realistic sensing for *recovery*, not for the whole robot.

## Pass marks, fixed now

Uncertainty is measured by resampling whole layouts 20,000 times, native and shifted separately. "Clearly" means the 95% range stays above zero.

| Claim | Passes only if |
|---|---|
| **The missing moves were the limit** | Version 5 stacks at least 5 percentage points more of the 600 cases than version 2, clearly, **and** clearly beats the dummy moves (version 6) |
| Each move helps alone | Version 3 or 4 clearly beats version 2 |
| The moves do little harm | Version 5 loses no more than 12 of the 600 cases that version 2 stacked, and no more than a net 3 of the 100 clean runs |
| Timing now matters | Version 5 beats the 1-second-late version by at least 5 points, clearly |
| The gain survives fair sensing | Version 10 clearly beats version 9 and keeps at least half of the exact-sensing gain |
| The gain survives the gripper-only alarm | The same test for version 12 against version 11 |

All results are reported, passed or not. No layout is dropped or replaced, and cases where the fault never strikes still count.

**Why 100 layouts.** I simulated the study using the last study's pattern of failures, assuming the moves also break 1% of the other cases:

| If the moves rescue | Chance of passing the main claim (5 points, clearly) |
|---|---:|
| Three quarters of the failures | about 100% |
| Half | 95% |
| A quarter | 27% |

The single-move claims are weaker. At half rescued, the chance of a clear result is 67% for carry and 76% for pickup. Going to 150 layouts would raise those to 87% and 90% for about 50% more computer time. I recommend 100, because the main claim is already well covered.

## What each outcome would mean

- **Both moves pass:** good evidence that the missing moves were the limit, in this task.
- **The moves finish properly but the robot still fails:** counts against our explanation. We publish it and correct the paper.
- **The dummy moves do as well:** the pause helped, not the move.
- **The moves cannot be made to work in the workshop:** we stop. That says the moves are hard to build, and nothing about the explanation.

## How it would run

**Step A. Build and check, with no simulation.** Write the moves, the sensing layer and the runner in a new folder, with tests on made-up inputs. Confirm the new layout numbers have never been used.

**Step B. Workshop, up to 1,212 runs.** Only here may the moves be adjusted.
- It uses the 16 layouts where the last study failed (96 cases: 54 failed, 42 stacked) and 20 of its clean runs. We already know those results, so the workshop never counts as evidence.
- Up to three rounds of versions 2 to 5 (384 runs) plus 20 clean runs of version 5.
- Version 2 must first reproduce the old 96 results exactly. If it does not, everything stops.
- A move goes forward only if it finishes properly in at least 60% of its starts and rescues at least a third of its own problem: 10 of 30 for carry, 8 of 24 for pickup. Together the moves may break at most 2 of the 42 cases that stacked.
- If only one move qualifies, the main run uses that move alone and the plan comes back to you first, because the pass marks and chances above would change.

**Step C. Your second approval.** I show you the workshop result and the frozen code, with its fingerprint recorded.

**Step D. Main run, 8,000 runs plus 24 exact repeats.** That is 12 versions × 600 cases, plus 8 × 100 clean runs. No adjustment is allowed after it starts. All 24 repeats must match exactly.

**Step E. Analysis, a public data package, and changes to the paper and site.** Publishing needs its own approval.

## Layouts

| Use | Numbers |
|---|---|
| Workshop, faults | The 16 failed layouts within 3201000–3201047 |
| Workshop, clean | 3201200–3201219 |
| Main run, faults | 3301000–3301099 (first 50 native, last 50 shifted) |
| Main run, clean | 3301200–3301299 |

A search of the project's code, settings and experiment records found none of the main-run numbers in use. An unused draft reserved some of them, and this plan replaces that draft without editing it. The older reserved ranges, 3202000–3202239 and 3203000–3203239, stay sealed.

## Computer limits

| | Workshop | Main run |
|---|---:|---:|
| Runs | 1,212 | 8,024, plus at most 60 retries for system errors |
| Expected time | about 25 minutes | about 3.5 hours |
| Hard time limit | 1 hour | 6 hours |
| Hard limit on control steps | 242,400 | 1,616,800 |

- The time estimates use the last study's real speed: about 1 second for a run that resumes at the fault and 2 seconds for a full run.
- One processor worker and no graphics card. Nothing is installed or downloaded.
- Disk: about 1 GB, judging by the last study's 305 MB for 3,088 runs. 102 GB is free.
- Memory: it will not start if more than 11.0 GB is already used. It warns at 13 GB used, and stops at 14.5 GB used or under 1.5 GB free. I never relax these limits. *(Corrected 23 December, after the workshop was approved and before any run: this line first said "unless 11.0 GB is free". The project's launcher uses 11.0 GB as a limit on memory in use.)*
- It saves after every run, so a stop loses at most one. A retry is allowed only for a system error, never for a bad result.

## Protection

- New work goes only in `.setup/fg-next-study/`. The original study, recordings, trained policy and published versions are read, never changed.
- File fingerprints are compared before and after each step.
- No training, no new simulator, no reopening of closed branches, no publishing.

## What this will not show

- Nothing about a physical robot. It is one simulated task with one trained policy.
- Nothing about camera-based robots. Here the sensing errors are added to true positions.
- The faults are still ones we chose.

Checking the alarm idea against recordings from a real Panda arm is a separate later step. It needs a 59 GB download and your permission.

## What I need from you

**Approve steps A and B only:** build the moves, then run the workshop, at most 1,212 runs within a 1-hour limit. I would come back with the result before the main run.

## Added after approval

- **23 December 2026:** the owner approved steps A and B. The workshop ran once and passed ([WORKSHOP-RESULT.md](WORKSHOP-RESULT.md)).
- **24 December 2026:** a rehearsal was added, approved and run on known cases. No code changed ([REHEARSAL-RESULT.md](REHEARSAL-RESULT.md)).
- **24 December 2026, before the main run:** the charts, tables and wording for each outcome were written and locked. The pass marks above are unchanged. Some extra counts were also fixed then, such as how the fixed rule's failures are sorted. They carry no pass mark.
