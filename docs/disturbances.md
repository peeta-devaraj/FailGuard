# Controlled disturbances and failure events

Milestone 3 establishes `stackcube-disturbances-v1` around the frozen StackCube BC policy. Its definitions are in `configs/disturbances/protocol_v1.json`; runnable settings are the seven YAML files alongside it. The measured receipt is `experiments/results/milestone3.json`.

## Development evidence and task decision

The main pilot used 70 episodes: ten clean initializations and ten per family/severity cell, seeds 30000–30009. These seeds are separate from the M2 demonstration partitions, development seeds 10000–10009, and held-out evaluation seeds 20000–20029. They are now development data. No frozen model weights were updated. Each episode used a fresh simulator scene, the same physical initialization for each matched seed, and the common 200-control-step cap.

- Clean: 7/10 successes.
- Source impulse, low/medium/high: 7/10, 3/10, 1/10 successes. Eight of ten requested triggers were reached in each cell.
- Grasp disruption, low/medium/high: 7/10, 0/10, 1/10 successes. Seven of ten requested triggers were reached in each cell.
- On the seven seeds with successful clean counterparts, source-impulse success was 7/7, 3/7, 1/7; grasp-disruption success was 7/7, 0/7, 1/7.
- No audited source-workspace violations occurred. Unreached triggers and existing clean failures remain in the overall denominators. An event can occur even when the policy eventually succeeds.

The initial 21-episode exploration used the first three of these development seeds. The settings already produced a useful mix, so severity values were retained. The main pilot confirms a strong effect for the two longer grasp disruptions; success need not decrease monotonically with duration because timing changes subsequent policy behavior. These small development counts describe the pilot. They do not establish final generalization or guarded-policy performance.

StackCube remains the primary task: the M2 frozen baseline achieved 28/30 held-out successes, and both disturbance families have successful physical feasibility continuations. The PushCube fallback was unnecessary.

## Inputs, phases, and timing

`phases.py` uses the declared 48-value StackCube state: finger joints 7:9, TCP xyz 18:21, cubeA xyz 25:28, and cubeB xyz 32:35. It also reads the previous base command to recognize release intent. Geometry is simulator state available under the state-based observation contract. Phase tracking never reads native grasp or success flags.

The hold proxy requires finger width below 0.07 m and TCP-source distance below 0.045 m for two consecutive observations. Approach transitions to grasp within 0.065 m; lift additionally requires source height above 0.03 m. After lifting above 0.05 m, source-target xy distance below 0.045 m indicates alignment. Release follows an opening command near the target or observable full opening. Completion requires prior release, on-target geometry, fingers wider than 0.041 m, and less than 0.0005 m source movement since the previous observation. On-target geometry uses xy distance below 0.03 m and height offset 0.04 ± 0.008 m.

These are causal stage proxies. They can revisit phases and can lag native task completion; official success is logged separately. The clean seed-30000 trace visits all six phases. Requiring observed elevation prevents a closed gripper beside an unmoved cube from being classified as lifting.

`step_index=t` identifies the transition from observation frame t to frame t+1. A disturbance uses only observation t and prior history, then applies before action t. Failure labels confirmed after the action use frame t+1. Onset and confirmation are separate fields, so later confirmation does not masquerade as information available earlier.

## Source-object impulse

The first eligible pregrasp frame requires source z ≤ 0.03 m, TCP z > 0.035 m, finger width > 0.065 m, TCP-source distance < 0.07 m, and no prior observed hold. A one-physics-step horizontal force acts through the cube's center of mass using the pinned SAPIEN/ManiSkill `Actor.apply_force` implementation. No actor pose or velocity is assigned. Mass is read from the pinned native body for force scaling and recorded.

The direction is tangent to the source's horizontal radius from the robot root and signed away from the target cube. Only a projection tie uses the explicitly seeded disturbance RNG. A friction approximation with coefficient 0.5 converts nominal distances 0.01/0.02/0.03 m into initial velocity changes and forces; the actual simulator response is measured independently. In this pilot, the resulting force magnitudes were approximately 2.32/3.15/3.79 N over 0.01 seconds, with measured horizontal motion after five controls approximately 0.0205/0.0387/0.0565 m. The nominal distances are configuration parameters, not claims about achieved displacement.

Logs retain the trigger frame, phase, source pose, force vector, mass, impulse, and measured xyz displacement. The measurement notes whether native grasp contact exists at its endpoint, so contact-contaminated motion is visible. Source abs(x)>0.35 m, abs(y)>0.4 m, or z<0 are flagged. This workspace check audits observed outcomes; it is not a collision-free reachability certificate.

## Grasp/control disruption

The first lifting frame with two hold-proxy observations and source z > 0.05 m starts the disruption. Low/medium/high replace the executed action with `[0, 0, 0, 1]` for 1/2/3 controls: stationary Cartesian targets with an opening gripper for 50/100/150 ms. The frozen policy still advances its action queue each control. Base and executed commands are logged individually. The original policy resumes after the exact burst boundary; the scheduler cannot trigger twice.

## Evaluator-only failure labels

`events.py` reads native `is_cubeA_grasped` and `success` only for annotation, together with state geometry, base commands, and truncation. Those flags do not reach the policy or disturbance triggers.

- **Grasp failure:** a close command below −0.5 within 0.065 m of the source is followed by 15 controls without two consecutive native grasp observations. Onset is the first qualifying close attempt.
- **Object drop:** after two native grasp observations, unintentional grasp loss is followed by two observations at source z ≤ 0.028 m. Onset is the first loss; confirmation is the second floor observation. A commanded disturbance opening does not count as an intentional placement release when the base policy is still closing.
- **Placement failure:** an intended positive base opening command near the target is followed by 15 unsuccessful controls. Near placement means xy distance below 0.045 m and height error below 0.035 m. Onset is that opening command.
- **Stalled execution:** the entire 20-control window has TCP extent norm below 0.01 m and source extent norm below 0.005 m without success. Onset is the window end. Whole-window extents prevent oscillating endpoints from falsely appearing stationary.
- **Timeout:** unsuccessful truncation at control 200. It remains distinct from physical failure.

Protocol v1 records the first event of each type per episode. Unconfirmed events are reported as pending/censored, and successful completion clears unresolved candidates. Confirmed earlier failures remain when a policy later recovers. Synthetic boundary tests cover placement failure; this pilot produced no positive placement-failure case. M4 collection must seek and manually audit that event coverage before classifier training.

## Physical recoverability witnesses

For each medium/high cell, the first failed development scenario with a successful clean counterpart was selected. The simulator snapshot was taken after a physical failure had been confirmed, and at least five controls after disturbance onset. This ensures external force consumption and completion of the longest control burst. Branch frames were 61/53 for source medium/high and 55/55 for grasp medium/high. The saved label state is checked against the claimed confirmed failure. Both continuations start from the same restored state, including queued BC actions, phase history, labels, disturbance RNG, and episode counters.

The unchanged policy failed all four selected continuations. A geometry-assisted oracle continuation physically opened the gripper and retracted for 16 bounded end-effector controls, then cleared the stale action queue and resumed the unchanged BC weights. All four completed within the original budget: source medium/high at total steps 162/164, grasp medium/high at 159/159. All executed actions were checked within [-1,1]. Genuine baseline/continuation videos and action traces are under `experiments/disturbance-pilot/recoverability-confirmed-video/`. Earlier experiments branching immediately after disturbance are preserved separately.

Restoration is an experimental branching operation before robot execution. The continuation never restores, teleports, or resets objects or the robot. This selected, oracle-assisted evidence establishes physical feasibility. The detector, deployed primitives, selector, intervention limits, and general recovery-success evaluation remain later milestones.

## Verification and limitations

The final regression receipt is `experiments/results/milestone3-tests.json`. Focused tests cover invalid settings, bounded forces, causal triggers, one-shot execution, burst boundaries, snapshot/configuration round trips, phase transitions, event onset/confirmation, censored windows, intended release, and separate timeout labels.

For each family, two cold-restored 25-step continuations produced identical actions, phases and events, with zero observed observation drift. The grasp test snapshots with two override controls still remaining. Six full-episode videos match pilot success, step counts and onset times; eight branch videos have decoded frame counts equal to their logged physical controls.

Full 200-step action replay of the recorded source-high and grasp-medium failures included the logged physical force and executed overrides. Both preserved all success/termination/truncation flags. Both exceeded the unchanged strict all-observation tolerance (absolute 0.001, relative 0.0001): maximum differences were approximately 0.013526 in joint velocity; maximum nonvelocity observation differences were 0.00000376 and 0.000232 respectively. Maximum reward differences were below 0.000011. Strict replay continues to fail these cases; the diagnostic results retain mismatch steps. Broader contact-sensitive replay validation remains part of M9.

Phase refinements were applied causally to saved observations after inspection. Each annotation audit asserted identical executed actions, disturbance timing, force vectors, and override records. Original logs/reports are preserved beside revised versions. The finalized source/protocol hashes are stored in the milestone receipt.

## Reproduction

Run from the repository root; end-effector physics uses the verified WSL wrapper. Use fresh artifact paths for additional pilots.

```powershell
wsl -d Ubuntu-22.04 -- bash <LOCAL_PATH> -m failguard run --config configs/stack_cube.yaml --controller pd_ee_delta_pos --checkpoint data/checkpoints/stackcube-bc-v1/policy.pt --disturbance-config configs/disturbances/source_medium.yaml
wsl -d Ubuntu-22.04 -- bash <LOCAL_PATH> scripts/pilot_disturbances.py --directory experiments/disturbance-pilot/reproduction --output experiments/results/disturbance-pilot-reproduction.json
wsl -d Ubuntu-22.04 -- bash <LOCAL_PATH> scripts/check_disturbance_snapshot.py
wsl -d Ubuntu-22.04 -- bash <LOCAL_PATH> scripts/check_disturbance_recoverability.py --pilot experiments/results/disturbance-pilot-v1.json --directory experiments/disturbance-pilot/recovery-reproduction --output experiments/results/recovery-reproduction.json --render
.\.venv\Scripts\python.exe -m pytest -q
```

The next batch is M4: independent rollout partitions, failure-within-horizon labels with censoring, initial collection, and manual coverage audits. Pilot seeds remain excluded from final evaluation.
