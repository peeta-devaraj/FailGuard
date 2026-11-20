# V2-03 vertical controller tracking diagnosis

**GO for a separately reviewed revision of `lift_place` command generation. NO-GO for changing V1's shared controller or promoting the current primitive.** Large Cartesian target jumps cause unequal joint tracking and lateral TCP motion. The controller targets the intended location, but its transient motion does not follow a vertical Cartesian line. Keep the 3 mm guard.

The [predefined diagnostic](../configs/v2_tracking_diagnosis.json) uses three existing V2-02 failures: `near_target_drop-211000`, `release_impulse-211009`, and `clean_near_target-211012`. Each saved decision state is replayed through 24 unchanged option controls to the first lowering boundary. The instrumented warm lowering control exactly reproduces its original trace. Identical cold-restored boundaries receive one vertical pulse followed by at most two hold controls. Magnitudes are 0, −0.02, −0.05, −0.10, −0.25, and −0.50. Existing guards stop each branch. No recovery episode is continued to task completion.

All seven original lowering failures were inspected passively. Three were reproduced actively. The original command `[0, 0, -0.5, -1]` requests an approximately 50 mm downward target displacement. Actual first-control displacement in millimeters is:

- Drop state: X +4.540, Y +0.650, Z −9.511.
- Release-impulse state: X +5.078, Y −0.067, Z −12.392.
- Clean state: X +4.606, Y +1.375, Z −10.341.

The resulting lateral drift is 4.586–5.078 mm. Z remains 37.608–40.488 mm short of its requested target after that control. These are target-tracking errors, not evidence that a position target promises instantaneous displacement.

Smaller pulses reduce first-control lateral motion in all three matched states:

- A 2 mm target produces 0.107–0.122 mm lateral motion.
- A 5 mm target produces 0.349–0.375 mm.
- A 10 mm target produces 0.764–0.823 mm.
- A 25 mm target produces 2.093–2.283 mm.
- A 50 mm target produces 4.586–5.078 mm and triggers the column guard in all three states.

The [response figure](../experiments/v2/tracking-diagnosis-03/tracking-response.png) shows these measurements. Including physics substeps and the two following holds, the largest lateral error for targets up to 25 mm is 2.358 mm. A hold-only branch reaches at most 0.211 mm over the same short window. This supports retaining the guard while revisiting the descent profile. It does not certify a safe magnitude for a complete placement trajectory or other configurations.

The pinned runtime controller is `PDEEPosController` with root-frame translation, normalized actions, position bounds ±0.1 m, `use_delta=True`, `use_target=False`, and no joint interpolation. Thus −0.5 maps to −0.05 m relative to the current TCP. The primitive's norm cap is 0.5; the controller's normalized bounds are ±1. No unexpected additional input clipping occurs. Each new command replaces the target using the current pose rather than accumulating a stale target.

The controller solves CPU IK, then drives arm joints with stiffness 1000, damping 100, and force limit 100. The GPU one-step delta solver is not used. The recorded Cartesian targets have effectively zero lateral displacement. IK succeeds throughout. Forward kinematics of the target joints is within 0.101 mm of the requested position, and all arm targets remain at least 0.728 radians from joint limits.

Actual joints do not move uniformly toward those targets. In the drop example, joint 2 advances about 25% of its requested change, joint 6 about 40%, and joint 4 initially moves opposite its requested direction. Large-pulse joint tracking error norms are 0.076–0.106 radians. Uniform interpolation between the same joint endpoints predicts only 0.496–0.725 mm of lateral curvature, much less than the observed drift. **The best-supported cause is transient joint-drive dynamics and kinematic coupling under the large target jump.**

Measurement and restoration evidence contradict a dominant alignment artifact. Observation TCP and live link positions differ by at most 0.000060 mm. Offline FK of recorded post-control joints agrees within 0.000306 mm. Warm-versus-cold displacement differences are at most 0.001655 mm. Every cold branch for a state starts with identical captured physical, controller, policy, monitor, experiment, RNG, and cached-prediction components.

Substep contact logs show no nonzero robot–target, robot–table, or source–target impacts during the probes. Gripper–source forces remain present. The experiment does not isolate their contribution from inertia, damping, or actuator force limits. Actual drive-force saturation was not directly measured. Those mechanisms remain uncertain within the broader joint-dynamics explanation.

A global controller correction is not justified by these results. Smaller target jumps already reduce lateral error without changing gains, IK, or frames. Changes to scaling, gains, interpolation, target accumulation, or IK would alter the frozen base policy's action response and snapshot assumptions. The existing [environment contract](../src/failguard/simulation.py) records controller name and package versions but does not directly include the full runtime gain configuration. An in-place controller change could therefore escape that identifier while invalidating V1 behavior. Any future shared controller change needs a new explicit contract and separate validation.

The recommended next design is a bounded, feedback-based descent profile that respects measured tracking accuracy and retains the current guard. Duration, eligibility, and full placement success still require a future preregistered study. No profile, gain, guard, or recovery behavior was changed here.

Verification covers seven focused tests, three exact original reproductions, and six repeated probes. Three large-pulse repeats differed only in contact-manifold list order. Sorting those annotation lists preserves every numeric value and multiplicity and gives exact equality. Original raw traces, the interrupted run, and the documented continuation plan remain saved. No completed branch was rerun to resolve that annotation issue.

The diagnosis used **135 of 160 allowed controls**: 72 reconstruction controls, three warm lowering controls, and 60 probe controls. Offline FK adds zero controls. All **11,419 protected files remain unchanged**. There was no DQN training, detector tuning, controller modification, new recovery pilot, or held-out evaluation.

Evidence includes [analysis.json](../experiments/v2/tracking-diagnosis-03/analysis.json), [measurements.csv](../experiments/v2/tracking-diagnosis-03/measurements.csv), [all seven original failures](../experiments/v2/tracking-diagnosis-03/passive-seven.json), and [runtime controller settings](../experiments/v2/tracking-diagnosis-03/controller.json). The output also contains source-library copies and hashes, restored boundaries, raw physical/contact traces, and continuation records. Recompute measurements and preservation checks without physics using `.venv\Scripts\python.exe -B scripts/check_v2_tracking.py`.
