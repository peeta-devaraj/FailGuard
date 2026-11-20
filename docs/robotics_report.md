# FailGuard: causal failure monitoring and physical recovery

## Abstract

FailGuard studies a frozen imitation policy with causal failure monitors and bounded physical recovery in simulated cube stacking. In 36 disturbed held-out core scenarios, fixed retry completes 36 tasks, an experimental Double DQN selector completes 19, and no recovery completes 16. A calibrated detector misses advance detection in 14 of 20 physical-event episodes. Engineering and provenance checks pass, while limited seeds and recovery choices constrain scientific generalization. Subsequent development pilots preserve negative findings and promote no improvement into V1.

## System and supervision

ManiSkill StackCube-v1 supplies a Panda robot with end-effector delta-position control. Official motion-planning demonstrations provide supervised action targets. FailGuard converts demonstrations with aligned observations/actions and independent scene resets. A normalized MLP predicts bounded commands. The selected policy executes eight-command chunks. Its weights and controller contract remain frozen throughout monitoring and recovery evaluation.

Inputs are 48 simulator state values, not RGB-only observations. Three frozen BC replicas provide same-observation first-command disagreement. Eight-control volatility is normalized by causally reconstructed phase. A hidden-64 GRU uses ten histories of 48 state values and four base commands. Scaling and class weights use training data. Validation chooses the classifier checkpoint. Whole environment seed groups remain within train, validation, calibration or test partitions.

The collection and hardening union contains 1,161 episodes. Physical events, stalls and timeout remain distinct. Retrospective onset and later confirmation are separately recorded. Incomplete horizons, unresolved candidates and post-onset windows do not become fabricated negatives. Placement failures remain rare. Geometry enrichment did not reproduce its discovery association, and that negative result is retained.

## Calibration and physical response

Validation-derived normalization feeds frozen max fusion. Ninety-three clean successful references from a retained 100-episode pool set episode-maximum thresholds. A 20-control cooldown limits repeated alerts. The resulting 3/93 calibration alerts do not guarantee test false alarms. M6's core rate was 5/18, above the intended 5% target. M9 evaluates separate frozen populations.

Realignment and regrasp execute actual robot commands with reachability, geometry and budget guards. They cannot teleport objects or reset the horizon. Continue runs the base policy. Abort holds and terminates without task success. Native task completion is distinct from a retraction or lift proxy. Every method shares 200 controls, 20 Hz control, 100 Hz physics and at most two physical attempts. Failed attempts remain charged.

## Experimental design

M9 freezes models, thresholds, protocols, seeds and sample counts before execution. A documented runtime reduction fixes six core seed groups. Each covers clean control and both disturbance families at three severities. Thirty nominal clean and ten geometry clean scenarios form separate populations. There are 828 jobs across 82 scenarios, including three DQN seeds, baselines, strict branches, oracle diagnostics and ablations.

Full episodes restore common physical/controller states, policy queues, monitor history, disturbance state and RNGs. Intervention can alter subsequent phase reachability. Strict branches preserve a common prefix to the disturbance boundary. Oracle-assisted confirmed-failure intervention remains separate from detector-triggered deployment. Failed outcomes, unreached cases and one technical validation attempt stay accounted for. A documented numerical restoration correction changes neither controller behavior nor settings.

Metrics include native success, physical completion, interventions, aborts, completion time, latency, conditional recovery and clean false alarms. Percentile 95% intervals resample whole environment seeds while preserving method pairing and disturbance cells. Six core clusters give coarse uncertainty. Conditional recovery rates are descriptive rather than independent causal effect estimates. Representative footage is selected by outcome strata.

## Results

Primary successes are fixed retry 36/36, selected DQN 19/36 and no recovery 16/36. DQN's difference from no recovery is +8.3 percentage points [0.0, 19.4]. Its difference from fixed retry is -47.2 points [-55.6, -38.9]. The strict subset gives fixed retry 12/12 and the other methods 5/12 each. Oracle-assisted fixed retry separately achieves 12/12. The fixed strategy is strongest in this benchmark, without a claim of perfect population success.

Nominal clean success is 29/30 fixed retry and 28/30 for the other methods. Geometry clean success is 8/10 each, and core clean 6/6 each. Calibrated fusion detects advance onset in six of twenty unprotected core physical-event episodes. Median lead among those detections is 3.5 controls. Misses remain in sensitivity denominators. Score-ranking and false-alarm results use their declared populations.

Removing ensemble contribution gives 23/36 DQN successes against 19/36, but alters both trigger and selector input. It does not isolate one causal mechanism or justify selection on test results. Other negative ablations remain in the [results summary](final_results.md). Authentic footage includes a task failure despite two completed retractions.

## Archived development research and limitations

V2-01 finds insufficient state-dependent action advantages to justify adaptive learning. V2-02's experimental near-target method achieves 4/16 against fixed retry's 11/16 and no recovery's 9/16, with clean regressions. V2-03 attributes large-command drift to unequal transient joint tracking under a correct controller contract. V2-04's incremental descent still exceeds the fixed column guard and completes 0/3 primary descents. V2-05 finds timing sensitivity but fails the gate for prioritizing detector research. These development pilots are not held-out V2 efficacy evidence.

State observations, one main task, six core test clusters, sparse placement failures, limited recovery choices and narrow filmed coverage constrain inference. No real robot, sim-to-real transfer, formal safety certification or generalizable V2 improvement is demonstrated. Engineering completion is separate from scientific efficacy. Fixed retry remains the strongest demonstrated baseline and learned selection remains experimental.

## Provenance and submission status

The [pinned ManiSkill source](https://github.com/mani-skill/ManiSkill/tree/a4a4f9272ad64b1564035874b605ceb687b63ed8) supplies simulator tasks and examples. The [pinned dataset](https://huggingface.co/datasets/haosulab/ManiSkill_Demonstrations/tree/d674485bbffdd533914e52d272fdda34c0515608) supplies demonstrations. [M9 evidence](../experiments/results/milestone9.json) substantiates measured claims. AI assistance is disclosed in [NOTICE](../NOTICE). This report is prepared for review. Faculty approval for cross-course reuse, author names and institution-specific formatting are not assumed. No submission is performed.
