# V2-02 near-target recovery and late-failure coverage

**NO-GO for recovery-library expansion.** The experimental `lift_place` behavior adds no native task successes and causes seven regressions, including two clean cases. Keep the implementation experimental. Do not integrate it into the frozen recovery library or start selector training.

V1 realign and regrasp require a source at or below 0.045 m. Regrasp also requires 0.065 m of target clearance. Realign only opens and retracts. It cannot place a raised cube or extract a grounded cube beside the target. These guards remain unchanged.

The [new executor](../src/failguard/near_target_recovery.py) requires a raised, nearby source, a closed-grip geometry proxy, upright cubes, and reachable waypoints. It reserves 54 controls and one intervention for vertical lift, high-clearance alignment, lowering, and open retreat. Transport requires 0.10 m clearance. Lowering uses a 12 mm source-placement column and a 3 mm TCP column limit. Target movement above 3 mm, tilt, or lost carrying geometry stops the attempt. Translation norm stays within 0.5. Every branch retains the 200-control and two-intervention limits.

Physical completion requires observed placement geometry, source stability, open fingers, and TCP clearance. It reads no evaluator flags. Native task success is separate and can interrupt the option.

The [protocol](../configs/v2_near_target_pilot.json) and [manifest](../experiments/v2/near-target-02/manifest.json) were frozen before collection. Twenty fresh development scenarios use seeds in 211000–211999. Geometry selection uses initial covariates only. All states precede continuations. There are no actor pose assignments, dwell periods, clock resets, or success overrides.

Progress triggers use causal holding history, source height, distance to the target, and the current base-policy release command. Transport and release triggers each fire in 4/4 planned cases. Transport recovery states are reached in 4/4. Two release cases complete natively before the two-control capture boundary, leaving 2/4 usable release states. One geometry case and one clean case never reach their triggers and time out. All four missing states remain recorded without replacement.

Sixteen states receive matched cold-restored branches for no recovery, fixed retry, and `near_then_fixed`. The experimental rule tries `lift_place` once if initially eligible, then uses frozen fixed retry. All eight ineligible fallback traces exactly match fixed retry.

The primary native task outcomes are:

- Near-target drop, four states: no recovery 4 successes and 0 failures, fixed retry 4 and 0, experimental rule 1 and 3.
- Late transport drop, four states: no recovery 0 and 4, fixed retry 1 and 3, experimental rule 1 and 3.
- Release impulse, two states: no recovery 2 and 0, fixed retry 2 and 0, experimental rule 0 and 2.
- Geometry near target, three states: no recovery 0 and 3, fixed retry 1 and 2, experimental rule 1 and 2.
- Clean near target, three states: no recovery 3 and 0, fixed retry 3 and 0, experimental rule 1 and 2.

Overall success is **9/16 without recovery, 11/16 with fixed retry, and 4/16 with the experimental rule**. The new option is initially eligible in eight states, including six disturbed states across two categories. On those six disturbed pairs, the experimental rule has zero wins and five losses against fixed retry. Its success difference is −83.3 percentage points. The paired seed-bootstrap 95% interval is [−100, −50] points. This interval describes a small, conditional development sample, not held-out efficacy.

All eight new-option attempts fail their physical completion proxy. One corresponding episode later succeeds under the base policy, so native success must not be credited as completion of the new option. Seven attempts stop on `placement_column_lost`, all at duration 25, the first lowering control. The eighth stops on tilt after two controls.

The [failure diagnosis](../experiments/v2/near-target-02/failure-diagnosis.json) locates the lowering problem. Source-target alignment remains within 4.3–5.8 mm, inside the 12 mm limit. TCP column error becomes 4.6–5.1 mm, exceeding its 3 mm limit. Each affected control commands `[0, 0, -0.5, -1]`. The preceding alignment control moves laterally by only 0.004–0.087 mm. Simple residual alignment motion is therefore a weak explanation. Tracking or kinematic coupling during the large vertical command is plausible, but this pilot does not isolate its cause. No guard, command magnitude, or stage duration was retuned after these outcomes.

Eligibility also exposes a capability mismatch. Seven disturbed states are already grounded, so `lift_place` cannot act. Six of those initially block regrasp on target-collision risk. The new raised-source behavior does not solve that extraction problem. Conversely, every disturbed state where the new option is eligible already succeeds with both frozen baselines. This pilot establishes neither a useful deployment trigger for the option nor a recovery benefit.

The expansion gate requires three additional native successes across two categories, adequate eligibility and late-state coverage, no clean regressions, and passing safety checks. It fails on success gains, losses, clean regressions, and captured release-state coverage. Cost and primitive completion cannot substitute for success.

Verification passes: 21 behavior tests and 30 existing focused checks. Independent reconstruction covers all 52 continuations, including four exact repeats, native flags, action starts, option results, and causal trigger histories. It verifies V1 guards, baseline priorities, and paired state components. A mid-option snapshot passes two cold restores without advancing controls. There are no commanded bound violations, forbidden lateral commands, or target movements above 3 mm. Seven observed TCP column exits terminate their attempts. This does not establish general collision-free operation.

Preservation checks find **zero changes among 11,312 protected files**, including 134 V2-01 artifacts. No DQN is loaded or trained by the runner. Compute usage is 1,736 prefix controls plus 4,173 continuation controls, including repeats, for **5,909 controls and 52/64 attempts**. Measured runner wall time is **78.5 seconds**, excluding process imports, preservation scans, tests, and analysis.

Keep fixed retry. Before another preregistered development pilot, characterize vertical controller tracking at the alignment-to-lowering transition and establish safe recovery for grounded cubes beside the target. Preserve the current guards. No further behavior revision, training, or held-out evaluation follows V2-02.

Evidence includes [analysis.json](../experiments/v2/near-target-02/analysis.json), [action-outcomes.csv](../experiments/v2/near-target-02/action-outcomes.csv), [states.jsonl](../experiments/v2/near-target-02/states.jsonl), and [records.jsonl](../experiments/v2/near-target-02/records.jsonl). Snapshots, full prefix and continuation traces, environment identifiers, and restoration evidence are saved alongside them. Reconstruct outcomes and preservation checks without simulation using `.venv\Scripts\python.exe -B scripts/check_v2_near_target.py`.
