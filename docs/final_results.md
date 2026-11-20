# Final measured results

V1 is engineering-complete. Fixed retry is the strongest demonstrated baseline. Sequential Double DQN implementation and training are verified, while generalizable RL improvement remains unproven.

M9 retains 828 jobs across 82 scenarios. Its primary disturbed-core population contains 36 matched cases over six seed clusters, two disturbance families and three severities. Native successes are **fixed retry 36/36, selected DQN 19/36, no recovery 16/36**. DQN minus no recovery is **+8.3 percentage points [0.0, 19.4]**. DQN minus fixed retry is **-47.2 points [-55.6, -38.9]**. Intervals are paired whole-seed percentile 95% intervals.

Core clean success is 6/6 for all three. Nominal clean success is 29/30 fixed retry and 28/30 for the other methods. Geometry clean success is 8/10 for all three. These populations are separate. The strict subset gives fixed retry 12/12, DQN 5/12 and no recovery 5/12. Oracle-assisted fixed retry separately gives 12/12, not deployed detector efficacy.

The calibrated detector misses advance detection in 14/20 unprotected core physical-event episodes. Median predictive lead among the six detected episodes is 3.5 controls, or 0.175 seconds. That conditional median must accompany the misses. M6 and M9 populations are not pooled. Clean false alarms and score-ranking denominators remain in the [evaluation reference](evaluation.md).

M9 ablation successes out of 36 are 14 without continue, 19 without abort, 16 without realign, 19 without regrasp, 23 without ensemble contribution, 21 without volatility, 19 without classifier and 12 with the fixed threshold. Signal ablations change trigger and selector inputs together. Favorable test findings do not retroactively select a model. No frozen component changed.

M8's three twelve-episode pilots generated 84 transitions and 156 TD updates. Greedy development success reached 5/6 for seeds 0 and 1, and 1/6 for seed 2. Exploratory returns did not improve. No triggered exploratory training trajectory succeeded. Falling TD loss does not prove policy improvement. The extension was rejected and seed 1 selected on development evidence only.

V2-01 through V2-05 are archived development investigations, not held-out V2 efficacy estimates. No adaptive learner, near-target action, incremental descent or detector improvement passed a promotion gate. V2-03 diagnosed tracking dynamics without changing V1's valid controller contract. The [V2 archive](v2_archive.md) preserves original decisions and failures.

The [Robotics report](robotics_report.md) and [RL report](rl_report.md) discuss methods and limitations. Original receipts are [M8](../experiments/results/milestone8.json), [M9](../experiments/results/milestone9.json) and [M10](../experiments/results/milestone10.json). Rescue Lab's two filmed scenarios illustrate successes and failures without estimating their prevalence.
