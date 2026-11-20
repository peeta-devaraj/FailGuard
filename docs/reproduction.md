# Reproduce and inspect FailGuard

Use three separate paths: static viewing, saved evidence verification, or optional physical reruns. No training is required to verify final results. Commands run from the repository root unless stated otherwise. Never target frozen output directories with a writing command.

## View authentic results without Python

The standalone publication deployment ZIP contains `site/`, `config/` and a README. Extract it into a new directory and serve only `site/`. The earlier byte-original `rescue-lab-static.zip` instead contains the site files directly at its root. Do not confuse these layouts.

Any static HTTP host can serve the site without Python or physics. With Python installed, an optional basic preview from the standalone deployment ZIP's extracted directory is:

```text
python -m http.server 4173 --bind 127.0.0.1 --directory site
```

Open `http://127.0.0.1:4173/`. Opening HTML directly from disk prevents JSON fetches. Keep `assets/`, `lab/`, captions and media together. Production headers and byte-range support require the host configuration. See [deployment instructions](release.md).
## Qualified publication source versus private originals

Use the current staged publication source, `failguard-v1-source-staged-docfix1.zip`, for the publication checkout. It derives exclusively from the qualified `failguard-source-qualified.zip`, with the declared staging exclusions and this documentation-only correction. Do not use the superseded `failguard-source-review.zip` or original Git history as publication source.

Verify each ZIP against the checksum and per-member manifest supplied for that exact version. The original M11 `artifacts.json` does not describe newer publication derivatives. Keep the qualification, staging-exclusion and documentation-correction manifests to explain their provenance.

The publication source supports code/configuration inspection, the public summary reports and frontend building. It contains sanitized publication metadata, not the complete byte-original experiments, datasets, model checkpoints or saved simulator states. A source-only checkout cannot recompute all 828 M9 episode outcomes or verify every frozen artifact fingerprint. The independent static package supports inspection of the authentic exported clips and traces without Python, checkpoints or private archives.

Complete saved-record recomputation requires authorized access to the private byte-original V1 evidence archive. The separate private V2 archive contains original development registrations, states, traces and negative findings; it is not held-out V1 evidence. Both archives remain private and must never be added to the publication repository or static host. No public download URL or access entitlement is implied.

With authorized access, restore originals only into a separate disposable research checkout, never the publication staging tree. The private V1 archive restores generated datasets, checkpoints, statistics, raw episode records, original receipts and media. The private V2 archive restores the original investigations. They can replace sanitized publication receipts with their authentic originals in that disposable research checkout. Upstream raw demonstrations, downloaded papers, external simulator assets, environments and caches are excluded and require their separately documented prerequisites.

After checking the exact archive hashes, run from that disposable research checkout root:

```text
python -m zipfile -e failguard-v1-evidence-private.zip .
python -m zipfile -e failguard-v2-original-archive.zip .
python -m zipfile -e rescue-lab-static.zip rescue-lab/dist
```

The third command specifically uses the byte-original static ZIP with site files at its root. Do not extract the standalone deployment wrapper ZIP directly into `rescue-lab/dist`: that wrapper puts the application under `site/`. Byte-original production files are needed for the original media/provenance fingerprint check.

Run the standalone saved-record checker with Python 3.10 or 3.11 only after the required originals are restored:

```text
python -B scripts/verify_release_evidence.py --output reproduction-check.json
```

It uses the standard library for episode accounting, native flags, hashes, checkpoint identities and source/media provenance. Add `--media` after installing ImageIO and its FFmpeg backend to decode video metadata. The receipt path must be new. This checker starts no physics. Publication derivatives cannot substitute for originals in frozen fingerprint checks, and no regeneration or retraining is needed for saved-record verification.

For the existing private preparation workspace only:

```text
python -B scripts/release_m11.py check
```

That command requires the original local preparation inventory. It is not a public source-only bootstrap or reproduction command.
## Restore the analysis and frontend environments

Windows analysis uses Python 3.11.15 and the existing `uv.lock`. From PowerShell:

```powershell
uv python install 3.11.15 --no-bin
uv sync --locked --managed-python
.venv/Scripts/python.exe -B -m pytest -q tests/test_release.py tests/test_demo_export.py
```

The focused release tests require the restored production site from the previous section. A new frontend build also supplies a production directory, but cannot substitute for original M10 bytes in the evidence provenance check.

The Windows Torch lock uses CUDA wheels and is not the physics requirements file. Do not assume Linux Python 3.10 can install this project's Python-3.11 package metadata. Physics instead sets `PYTHONPATH` to `src` through the wrapper.

For the frontend, use Node.js 24 and npm 11 in `rescue-lab`:

```text
npm ci
npm test
npm run build
npm run preview -- --port 4173 --strictPort
```

M11 verifies a clean offline npm installation and one production compilation in an isolated copy. The release serves the byte-preserved M10 production bundle because final M10 presentation assets were synchronized after its compilation. Rebuilding proves source compatibility, not identity of that finalized HTML shell.

## Optional physical reruns

The measured controller environment is Ubuntu 22.04, Python 3.10.12, CPU Torch 2.11.0, ManiSkill 3.0.1, SAPIEN 3.0.3, MPLib 0.1.1, NumPy 1.26.4 and OpenCV 4.11.0.86. Use `scripts/requirements-wsl.txt` for this historical environment. It is an exact observed version list, not a universal cross-platform lock with wheel hashes. See the release security receipt before restoring historical network libraries.

The existing bootstrap uses local wheel caches when available. A new machine needs equivalent wheels, a compatible Vulkan loader and Mesa driver. The Vulkan setup script downloads Ubuntu packages and is not a fully pinned OS image. A complete clean-machine physics bootstrap was not repeated in M11. This limitation is explicit, rather than a claim of universal reproducibility.

From an Ubuntu shell in the repository, after provision of those prerequisites:

```bash
bash scripts/setup-wsl.sh
bash scripts/setup-wsl-vulkan.sh
bash scripts/run-wsl-python.sh -B scripts/check_wsl_motion.py
bash scripts/run-wsl-python.sh -B scripts/check_evaluation.py --root experiments/evaluation/m9-v1 --receipt reproduction-m9.json
```

The last check reconstructs saved records without advancing physics. A deliberate fresh M9 design and run uses a new output location:

```bash
bash scripts/run-wsl-python.sh -B scripts/evaluate.py freeze --output experiments/evaluation/reproduction-new
bash scripts/run-wsl-python.sh -B scripts/evaluate.py run --output experiments/evaluation/reproduction-new
bash scripts/run-wsl-python.sh -B scripts/evaluate.py summarize --output experiments/evaluation/reproduction-new
```

These are optional instructions, not work performed during M11. Do not reinterpret a rerun as permission to tune against held-out outcomes. Preserve native failures, failed attempts and unreached triggers. Never run the full `scripts/verify.ps1` in the frozen workspace: it writes historical receipt paths. Use a disposable restored copy for that legacy command.

## Optional regeneration of training artifacts

Prefer supplied frozen weights for exact measurements. If upstream demonstrations are needed, download `demos/StackCube-v1/motionplanning/trajectory.h5` and `trajectory.json` from dataset revision `d674485bbffdd533914e52d272fdda34c0515608`, using the [pinned dataset tree](https://huggingface.co/datasets/haosulab/ManiSkill_Demonstrations/tree/d674485bbffdd533914e52d272fdda34c0515608/demos). Compare their hashes to the original manifests. The source framework revision is `a4a4f9272ad64b1564035874b605ceb687b63ed8`.

Training command interfaces, inspected without starting training, are:

```text
python scripts/train_bc.py --dataset NEW_CONVERTED_DATA --output NEW_BC_DIRECTORY --demonstrations 200 --updates 30000 --features gated --chunk-size 8
python scripts/train_failure_model.py --output NEW_GRU_DIRECTORY --seed 0 --updates 500
python scripts/train_recovery_rl.py --seed 1 --episodes 12 --output NEW_RL_DIRECTORY
```

Run end-effector training through the Linux wrapper. `prepare_demos.py` and `prepare_ee_demos.py` document the aligned conversion pipeline in the historical [BC reference](behavior_cloning.md). Dataset roots and manifests are required before training. New seeds or package versions need new artifact identities. Regenerated models need not be bit-identical, and cannot replace the frozen model selected for reported M9 results.
