# V2-01 recovery decision-difficulty pilot

**NO-GO for adaptive recovery learning.** The predeclared success-ranking reversal gate did not pass. Regrasp succeeded in every state where it was initially eligible. The pilot found cost savings from continuing in some states, but no category where another eligible action repeatedly succeeded while regrasp failed. Retain fixed retry while improving benchmark coverage and near-target recovery capability. No selector training follows this pilot.

The [frozen manifest](../experiments/v2/decision-pilot-01/manifest.json) records the protocol, code hashes, seed isolation, and artifact inventory. All collection finished before any action continuation. The pilot attempted four fresh development scenarios per category. Geometry selection accepted four of 38 inspected initializations using covariates only, within a 64-candidate cap. No actor poses were assigned.

Fourteen of 20 states were reached. Four late-trigger scenarios completed at controls 79, 83, 85, and 88, before the control-100 trigger. One grasp-disruption scenario and one near-target scenario timed out without reaching their triggers. All six remain recorded, without replacement or invented action outcomes.

Each eligible action branch executes one option, then the frozen base policy. Both baseline branches choose repeatedly under the original two-intervention limit. Budget-aware chooses continue below 90 remaining controls, otherwise fixed retry. Every branch retains the absolute 200-control horizon. Abort consumes one control and ends in failure, regardless of native or option completion flags.

These are forced decision-state feasibility comparisons. They do not measure detector-triggered deployment success.

The saved task-completion comparisons are:

- Grasp disruption, three reached states: continue 0/3, realign 3/3, regrasp 3/3, abort 0/3. Both rule baselines succeed in 3/3.
- Source displacement, four states: continue 1/4, realign 3/4, regrasp 4/4, abort 0/4. Both rules succeed in 4/4.
- Late failure: no state reached, so no action comparison is available.
- Near target, three states: continue 1/3 and abort 0/3. Both physical actions are initially ineligible because the source is not grounded. Both rules succeed in 1/3.
- Geometry variation, four states: continue 3/4, realign 4/4, regrasp 4/4, abort 0/4. Both rules succeed in 4/4.

Overall, continue succeeds in 5/14, realign in 10/11 eligible states, regrasp in 11/11, abort in 0/14, and both rules in 12/14. Eligibility denominators differ. These are conditional development results, with at most four seeds per category and no late-state coverage.

The gate requires an eligible non-abort action pair to reverse success advantages across categories, with at least three winning seeds and at most one loss per direction. No pair qualifies. Cost savings cannot produce a GO.

On four jointly successful continue/regrasp pairs, continue saves 21, 30, 22, and 23 controls, plus one intervention. Mean savings are 24 controls, or 1.2 simulated seconds, and 0.074 cost units. Cost is 0.001 per continuation control plus 0.05 per physical attempt. Regrasp is faster than realign in all ten jointly successful pairs, by 4 to 19 controls. Budget-aware and fixed retry have identical task outcomes. The budget-aware rule saves one realign in each of two failed near-target episodes. Those failed-episode savings are not evidence of recovery improvement.

The failure evidence distinguishes three issues:

- Selection matters when continue fails but regrasp succeeds. The existing fixed rule already makes the successful choice in those states. One completed realign after source displacement still ends in task failure.
- Near-target recovery has a capability gap. In the two failed near-target cases, fixed retry later completes two realigns each. Regrasp remains excluded by target-collision risk at those attempts. Neither rule completes the task. The pilot does not prove that every possible sequence would fail.
- Detector timing remains a separate uncertainty. Three source-displacement cases and one geometry case have successful forced regrasp branches before their first passive alerts. Their continue branches fail. The pilot does not test recovery at those later alerts, so it cannot attribute the failures solely to timing.

Height and clearance distinguish grounded from raised near-target states. Gripper width and risk distinguish sampled grasp disruptions from early displacement. The observations contain useful state information, but do not establish when continuing safely avoids intervention. Category and seed labels are excluded from selector inputs. No predictor was fitted.

The next pilot needs reachable late decisions and a validated near-target action, with rules declared before new outcomes. Retain fixed retry. Consider a simple observation-based intervention rule if cost savings become the declared objective. This pilot does not justify further DQN training or a generalization claim.

The run used 78 primary continuations and four exact-trace reproductions. A fingerprint-serialization error occurred before the first branch advanced physics. It remains charged to the cap, for **83 attempts out of 128**. The tested correction added set serialization and resume from unchanged states. Original source, the interrupted run, and correction hashes remain saved. No protocol, outcome, selection rule, or V1 source changed.

Compute usage was 1,389 prefix controls and 6,702 continuation controls, including reproductions, for **8,091 controls**. Runner wall time across both invocations was **104.2 seconds**, excluding process startup, scans, tests, and time between invocations. Execution used pinned CPU PhysX and frozen V1 components. The pilot runner loaded no DQN and performed no training.

All 28 focused tests and two correction regression tests passed. Recomputation checked 82 continuations, eligible branches, horizon limits, restored-state components, and four exact repeated traces. The independent [raw-control check](../experiments/v2/decision-pilot-01/saved-record-check.json) reconstructed native task success, intervention starts, option results, costs, baseline choices, and the gate. Preservation checks cover 11,167 pre-existing files, with only the declared V2 runner correction and no V1 exceptions.

Evidence includes [analysis.json](../experiments/v2/decision-pilot-01/analysis.json), [action-outcomes.csv](../experiments/v2/decision-pilot-01/action-outcomes.csv), [states.jsonl](../experiments/v2/decision-pilot-01/states.jsonl), [records.jsonl](../experiments/v2/decision-pilot-01/records.jsonl), and [diagnostic-observations.json](../experiments/v2/decision-pilot-01/diagnostic-observations.json). Snapshots, full traces, failed attempts, environment identifiers, and test receipts are saved alongside them. Recompute without physics using `.venv\Scripts\python.exe -B scripts/pilot_v2_decisions.py recompute`, then `python -B scripts/check_v2_pilot_records.py`.
