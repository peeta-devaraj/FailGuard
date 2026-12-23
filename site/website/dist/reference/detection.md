# Milestone 6 passive detection

M6 adds episode-level calibration, a fixed fusion rule, passive alert state, and held-out evaluation. Frozen M5 models, normalization, datasets, and score interfaces remain unchanged. No recovery actions are executed.

## Frozen detector

`configs/detector_protocol_v1.json` declares all choices before held-out evaluation. Each score is divided by the median of its validation episode maxima, over 175 complete validation episodes. Fusion takes the maximum of the three normalized scores once all are ready at control 9. Individual detectors retain their M5 warmup. No learned fusion weights or test-based selection are used.

The fixed comparison threshold is 1 in these normalized units. Each calibrated threshold is the `ceil((n+1)*0.95)` order statistic of 93 clean calibration-reference episode maxima. Alerts require strict exceedance, including ties at the threshold as negatives. All 100 calibration-pool episodes are scored through their final control with `iter_causal_episodes`; only the existing reference eligibility flag selects threshold references. No supervised future mask truncates exposure. The 93 references have independent environment seeds. Each detector exceeds its calibrated threshold in 3/93 references, or 3.23%. This is an in-sample calibration diagnostic, not held-out evidence.

An alert starts a 20-control cooldown. A sustained exceedance can alert again exactly 20 controls later; no below-threshold rearming is required. Missing warmup scores cannot alert. Reset clears every alert clock. `DetectorMonitor` composes the existing monitor and preserves its outputs. Its snapshot includes both the M5 state and cooldown clocks, with a detector fingerprint. The runtime field `alert_active` means an emitted alert pulse. `detector_states` also records unsuppressed exceedance. `calibrated_risk` contains the normalized combined ranking score, not a probability.

`configs/detector_v1.json` pins the saved detector bundle checksum. The CLI accepts `--detector-config configs/detector_v1.json` together with the existing frozen `--checkpoint`. It replaces `--monitor-config` and remains logging-only.

## Evaluation definitions

All 246 held-out episodes retain complete score exposure. Core, nominal supplement, and geometry challenge remain separate. Ranking metrics use the same valid physical H=15 rows at control 9 onward as M5. AUPRC means average precision. Threshold decision sensitivity counts positive rows exceeding the threshold, before cooldown suppression; these rows are correlated.

Episode sensitivity counts physical-failure episodes with an emitted alert after disturbance onset and strictly before first physical onset. When no disturbance occurs, eligibility starts at episode start. Unreached disturbances and all physical failures remain in the denominator. H=15 timely sensitivity additionally requires an alert in the preceding 15 controls. A first alert farther in advance does not establish H=15 prediction; its timing is reported separately. Pre-disturbance and post-onset alerts never count as advance detection.

Lead time is first eligible alert to baseline physical onset, in controls and seconds at 0.05 seconds/control. Lead-time medians condition on detected episodes. Misses retain null leads and remain in sensitivity denominators. Physical onset retains the frozen operational annotation semantics, including deadline-sensitive grasp and placement attempts.

Primary clean false-alarm rates count successful no-disturbance episodes without physical events, across every control. The calibration reference rule additionally excludes stall annotations; this selection difference is disclosed. All clean outcomes also have a separate alert rate. Timeout-only episodes are reported separately and never counted as physical positives. Geometry contains one timeout-only episode; the combined calibrated detector alerts on it.

Uncertainty resamples whole environment seeds, retaining matched conditions and overlapping histories. Episode metrics use 1,000 draws; ranking uses 200. Reports retain undefined-draw counts. Zero-event and all-detected percentile intervals can degenerate; they do not establish zero risk or certain sensitivity.

## Measured results

The calibrated combined detector has core AUROC/AP 0.8366/0.4596, nominal 0.7968/0.3457, and geometry 0.5991/0.0795. Individual ranking metrics reproduce M5 exactly. Full individual and combined results for both thresholds are in `experiments/results/milestone6-metrics.json`.

Combined pre-onset detections are 20/62 core, 4/4 nominal, and 2/5 geometry. All these episodes also have an H=15 timely alert. Their first-alert median leads are 5, 37.5, and 11.5 controls, respectively; the nominal median exceeds H=15 because an earlier alert may precede another timely alert. Miss counts are 42, 0, and 3.

Combined clean false alarms are 5/18 core, 1/96 nominal, and 1/14 geometry. Fixed-threshold false alarms are 15/18, 74/96, and 14/14; fixed pre-onset detections are 26/62, 4/4, and 5/5. Calibration reduces false alarms while losing detection sensitivity. The core 27.78% false-alarm rate misses the 5% aspiration. Its seed-bootstrap 95% interval is approximately 10.97–50%. No test-informed correction is applied.

Nominal and geometry results have only four and five physical-failure episodes. The nominal 4/4 bootstrap interval degenerates to 100%; it is weak evidence for population sensitivity. Geometry's combined sensitivity interval spans 0–100%. Placement coverage remains six training, two validation, and one geometry-test example. Combined fusion does not consistently outperform the individual monitors. Neither calibrated volatility nor GRU detects any of the five geometry physical failures. These negative results remain part of the evidence.

## Reproduction

Windows commands use `.venv/Scripts/python.exe` and `PYTHONPATH=src`. Scripts refuse to overwrite existing score directories.
M6 inference commands use one PyTorch CPU thread, matching frozen M5 execution. Direct API callers must use the same setting for bitwise score reproduction.

1. Run `scripts/calibrate_monitor.py --output <new-calibration-directory>` to reproduce validation scales and calibration thresholds.
2. Run `scripts/evaluate_detection.py --detector <new-calibration-directory>/detector.json --output <new-test-directory>` to score the frozen detector. Do not change detector choices after reading held-out results.
3. Run `scripts/check_detection.py` to independently recompute pinned thresholds, alert times, leads, ranking metrics, misses, and false-alarm counts from saved records. It also checks actual adapter inference against saved scores.
4. Run `scripts/verify.ps1` for regression tests, M5 artifact/replay checks, M6 reproduction, and real WSL passive detector checks.
5. Run `scripts/summarize_milestone6.py --verification <receipt>` to assemble completion evidence and every calibrated combined clean false-alarm case.

Full traces and detector bundles live under ignored `experiments/detection/`. The small pointer, protocol, metrics, reproduction receipt, physics receipt, and consolidated milestone evidence are retained. Reproduction requires the existing frozen M5 artifacts and dataset manifests, as in M5. M7 has not begun.

The single requested full verification run passed all 101 tests, then stopped because the new reproduction checker omitted the one-thread setting. Six-thread GRU scores differed by at most 1.19e-7; one-thread scores matched exactly. The checker now sets one thread and retains exact assertions. The corrected reproduction check and remaining replay/physics gates were run separately. `milestone6-verification.json` distinguishes that component completion from the original failed full-command receipt. The full command was not rerun.

The corrected full command subsequently passed on 19 November 2026 before M7 began: all 101 tests and every artifact/replay/physics gate passed. `experiments/results/milestone6-gate-completed.json` records that completed gate; the earlier failure and targeted completion remain preserved.
