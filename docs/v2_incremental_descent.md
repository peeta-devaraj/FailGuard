# V2-04 incremental descent recovery pilot

**NO-GO. Stage A completed 0/3 descents. Stage B was not registered or run.** Five-millimeter targets improve individual-control tracking but do not keep the TCP inside its fixed 3 mm column throughout the descent. The experimental primitive remains outside the deployed library.

The [registered profile](../configs/v2_incremental_descent.json) caps normalized downward Z at 0.05, equivalent to a nominal 5 mm controller target. Commands use the current causal observation and the original gain near the goal. They issue no XY movement and hold rather than command upward correction. Evaluator flags never enter command generation.

Only the experimental descent profile changes. The original V2-02 implementation and its 54-control option remain frozen. Before new tests, V2-04 registered a separate 64-control lowering window, giving a 106-control option with unchanged lift, alignment, and retreat stages. Eligibility reserves that duration inside the original 200-control episode. The three saved cases fit this reservation. The two-intervention limit, controller settings, physical guards, and command bounds remain unchanged. No deadline or guard was enlarged after outcomes.

Stage A uses the same three saved V2-03 first-lowering boundaries in a fixed order. Isolated copies change only experimental executor identity and reservation metadata. Physical and controller states, monitor history, RNGs, elapsed episode time, stage counters, and the existing intervention remain intact. No poses or clocks are reassigned. Each primary attempt has one predetermined repeat.

All primary attempts stop on `placement_column_lost` before release:

- `near_target_drop-211000`: 36 lowering controls, 76.03 mm vertical progress, 7.87 mm remaining to the target, and 3.081 mm maximum TCP column error.
- `release_impulse-211009`: 38 controls, 77.82 mm progress, 13.65 mm remaining, and 3.038 mm column error.
- `clean_near_target-211012`: 40 controls, 83.48 mm progress, 7.84 mm remaining, and 3.092 mm column error.

The registered gate requires completed lowering within 5 mm of the goal, no original-limit violation during the remaining option, and passing reproduction and preservation checks. No attempt meets that gate. Primitive completion and native task success are both **0/3**. These are physical feasibility attempts from selected development boundaries, not comparative recovery-success estimates. The three repeats reproduce the same failures and are not additional independent states.

Maximum individual-control XY displacement is only 0.349–0.375 mm. Initial error partly recovers, then subsequent small lateral displacements accumulate against the fixed column. The [tracking figure](../experiments/v2/incremental-descent-04/physical-tracking.png) distinguishes individual-control motion from cumulative error. The instantaneous accuracy seen in V2-03 therefore does not establish full-trajectory feasibility.

Other checked limits remain intact. Across primary attempts, source-column error stays below 3.66 mm against its 12 mm limit. Target motion stays below 0.91 mm against 3 mm. Tilt stays below 7 degrees against 12 degrees. TCP-to-source distance stays below 15.38 mm against 45 mm, carry-offset drift below 1.26 mm against 25 mm, and gripper width below 51.59 mm against 70 mm. No workspace or commanded-action violation occurs. The TCP column guard alone ends these attempts. Finite control steps cross that boundary slightly before the post-control guard stops further commands.

Budget exhaustion does not cause the failures. The latest stopping point is episode control 154/200, with 64/106 option controls elapsed and one intervention charged. There is no justification to continue through the guard or claim that more time would solve the observed drift. No alternative profile was tried after seeing these outcomes.

Verification passes: **38 focused tests**, independent reconstruction of all six traces, three exact physical repeats after unordered contact-list normalization, and two real mid-option cold restores with zero advanced controls. The checker reconstructs action scaling, per-step motion, cumulative columns, vertical progress, grasp proxies, state transitions, budgets, primitive completion, and native flags. All **11,482 protected files remain unchanged**. The shared V1 controller, checkpoints, detector, and prior V1/V2 results are preserved.

The run consumes **228/500 registered controls** across three primary attempts and three repeats. Measured runner wall time is **7.68 seconds**, excluding imports, preservation scans, tests, and analysis. Prior controls stored in each boundary remain charged to its episode and option timeline, although they are not re-executed in this batch.

Retain the simpler frozen recovery strategy. This is a NO-GO for the registered vertical-only incremental profile, not proof that every possible descent strategy is infeasible. There is no Stage B task-success, regression, safety, or cost comparison and no basis for promotion. No further recovery development, training, detector tuning, or held-out evaluation follows V2-04.

Evidence: [analysis.json](../experiments/v2/incremental-descent-04/analysis.json), [per-control tracking.csv](../experiments/v2/incremental-descent-04/tracking.csv), [records.jsonl](../experiments/v2/incremental-descent-04/records.jsonl), and [experimental implementation](../src/failguard/incremental_descent.py). The output also contains the preregistration, migrated state copies, raw physics/contact traces, controller settings, and restoration audit. Reconstruct measurements and preservation checks without physics using `.venv\Scripts\python.exe -B scripts/check_v2_incremental_descent.py`.
