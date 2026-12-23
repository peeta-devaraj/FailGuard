# FailGuard V1 overview

*This was the project README until December 2026. The [current README](../README.md) covers the later 288-case study. Since then, the recordings behind the 36-trial results have been prepared as a [data repository](https://github.com/peeta-devaraj/FailGuard-recovery-data), so the notes below about private archives no longer apply to them. The live site linked below still shows V1.*

FailGuard studies failure monitoring and physical recovery around a frozen behavior-cloned robot policy. It uses ManiSkill StackCube-v1, calibrated causal monitors, bounded robot commands, and an experimental sequential Double DQN selector. Rescue Lab connects authentic paired recordings to their traces.

**Fixed retry is the strongest demonstrated baseline.** In the frozen M9 disturbed-core test, fixed retry succeeds in **36/36**, selected DQN seed 1 in **19/36**, and no recovery in **16/36**. DQN's paired lift over no recovery is +8.3 percentage points, with a 95% seed-cluster interval of **[0.0, 19.4]**. Its difference from fixed retry is **-47.2 points [-55.6, -38.9]**. These bounded results do not establish generalizable learned recovery improvement.

M0 through M11 are engineering-complete. Release qualification separates the independent static site, disclosed research source, and private byte-original evidence. V2-01 through V2-05 are archived development investigations. No V2 behavior, model, or detector setting was promoted into V1. The [public source repository](https://github.com/peeta-devaraj/FailGuard) contains the approved publication snapshot. Original evidence archives remain private.

The [release qualification](release_qualification.md) records the advisory triage and remaining owner decisions. Use the newly qualified source derivative rather than the initial M11 source-review snapshot, which retains workstation hostnames in test metadata. Original archives stay private.

## Inspect Rescue Lab

[Open the live Rescue Lab](https://failguard-zeta.vercel.app/lab.html). The static deployment preserves the approved M10 site and needs no Python or physics service.

The inspector opens with a real fixed-retry success against an unprotected failure. Compare both with frozen DQN, seek synchronized recordings, and inspect monitor signals, thresholds, disturbances, alerts, recovery actions, and native outcomes. Physical action completion is separate from task success. Failed recovery and missed advance detection remain visible.

[![Authentic fixed-retry task success beside an unprotected failure, with the complete held-out counts visible](../experiments/results/milestone10-rescue-lab-desktop.jpg)](../rescue-lab/public/lab/demo/rescue-lab-60s.mp4)

The preview links to the authentic 60-second edit. You can also [watch the captioned demo on the live site](https://failguard-zeta.vercel.app/lab/demo/rescue-lab-60s.mp4). Its examples do not estimate outcome frequencies.

From `rescue-lab`, using Node.js 24 and npm 11:

```text
npm ci
npm test
npm run build
npm run preview -- --port 4173 --strictPort
```

Open `http://127.0.0.1:4173/`. Alternatively, extract the prepared `rescue-lab-static.zip` and serve its root over HTTP. The bundle uses relative URLs for static hosting. Its captioned, silent 60-second demo uses only existing M9 clips. Only two scenarios have all three recordings. They illustrate outcomes, not their frequency.

## What is implemented

- Behavioral cloning learns bounded action regression from official demonstrations. The StackCube policy executes eight-command chunks and snapshots its pending queue.
- Monitoring combines same-observation ensemble disagreement, rolling action volatility, and a supervised temporal GRU. Scores are risk signals, not calibrated probabilities.
- Calibration uses independent clean episode maxima and frozen max fusion. Its nominal false-alarm target is not guaranteed under distribution shift.
- Physical recovery provides guarded realignment and regrasp, ordinary continuation, and terminal abort. All methods share 200 controls and at most two physical attempts.
- Masked Double DQN selects sequential, variable-duration options. Gradient updates and reproducible checkpoints verify training. They do not prove policy improvement.

```mermaid
flowchart LR
    State[Causal simulator observation] --> Policy[Frozen BC policy]
    State --> Monitors[Three monitors and frozen calibration]
    Monitors --> Selector[Fixed retry or experimental DQN]
    Policy --> Recovery[Guarded physical executor]
    Selector --> Recovery
    Recovery --> State
```

Retrospective evaluator annotations are for analysis and display, not selector inputs. Full contracts and snapshot behavior are in the architecture guide.

Read the [architecture](architecture.md), [final results](final_results.md), [Robotics report](robotics_report.md), and [RL report](rl_report.md). The [V2 archive](v2_archive.md) retains preregistrations, failure evidence, and negative decisions separately from M9 held-out evidence.

## Reproduce the evidence

Choose the tier you need:

1. **Static inspection:** serve the prebuilt site with any static host. Python, checkpoints and the physics environment are unnecessary. Node is needed only to rebuild frontend source.
2. **Saved-record verification:** obtain authorized access to the private original archives and restore them in an isolated checkout. No simulation or retraining is needed. These archives are not publicly available, so a source-only checkout cannot recompute all 828 records.
3. **Fresh physics reproduction:** provision and validate the separate historical controller environment. This is not certified on a fresh machine. The [qualification plan](release_qualification.md#fresh-machine-physics-verification) specifies the missing checks and scope limits.

The [reproduction guide](reproduction.md) gives commands. Publication derivatives do not replace originals for frozen fingerprint checks. With the original evidence and original production site restored, run:

```text
python -B scripts/verify_release_evidence.py --output reproduction-check.json
```

The main task uses Panda, 48 state values, four `pd_ee_delta_pos` commands, 20 Hz control, and 100 Hz simulation. Verified physics uses Ubuntu 22.04, Python 3.10, CPU Torch, SAPIEN, and MPLib. Windows Python 3.11 supports analysis and CUDA workloads. `uv.lock` and `scripts/requirements-wsl.txt` describe these different environments. The measured laptop used an RTX 4050 with 6 GB VRAM. Windows joint-position smoke tests do not replace the Linux end-effector contract.

## Project layout

```text
src/failguard/       Policies, monitors, recovery, snapshots, evaluation
configs/             Frozen V1 protocols and separate V2 registrations
scripts/             Collection, training, verification, release preparation
tests/               Behavioral and accounting checks
docs/                Architecture, reproduction, reports, historical references
experiments/results/ Milestone receipts and figures
experiments/v2/      Archived development pilots and unsuccessful attempts
data/                Local datasets and checkpoints, outside source Git history
rescue-lab/           Frozen React/Vite inspector and authentic media
releases/m11/         Prepared source, static-site, and original evidence archives
```

Original evidence remains private and separate from source Git files. SHA-256 manifests distinguish original bytes from publication derivatives. See the [release and deployment guide](release.md).

## Attribution and limitations

FailGuard reuses ManiSkill, SAPIEN, official demonstrations, PyTorch, React, and Vite. Project contributions include evidence collection, causal monitoring, calibration, guarded recovery, sequential selection, paired evaluation, and Rescue Lab. [Third-party notices](../THIRD_PARTY_NOTICES.md) distinguish reused work. Original project code uses [Apache-2.0](../LICENSE), subject to upstream notices. AI assistance is disclosed in [NOTICE](../NOTICE).

This is simulation research. Sparse development data, six core test clusters, limited recovery choices, and separate nominal/geometry behavior constrain generalization. No sim-to-real safety, DQN superiority, or generalizable V2 improvement is demonstrated. Faculty approval for cross-course reuse remains a separate submission requirement.
