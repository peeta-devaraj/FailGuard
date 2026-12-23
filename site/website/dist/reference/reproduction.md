# Reproduce and inspect FailGuard

Use three separate paths: static viewing, saved evidence verification, or optional physical reruns. No training is required to verify final results. Commands run from the repository root unless stated otherwise. Never target frozen output directories with a writing command.

## View authentic results without Python

Extract `rescue-lab-static.zip` into a new directory. Serve its root with any static HTTP server. With Python installed:

```text
python -m http.server 4173 --bind 127.0.0.1 --directory path-to-extracted-site
```

Open `http://127.0.0.1:4173/`. Opening `index.html` directly from disk prevents the JSON fetch. Keep `assets/`, `lab/`, captions and media beside the HTML. The relative paths support a static-host subdirectory. See [deployment instructions](release.md).

## Restore original evidence

Extract the source-review archive into a disposable directory. Verify ZIP hashes against `artifacts.json`. Verify archive member hashes against the corresponding `.manifest.json` before extraction. Original evidence archives restore repository-relative paths into that directory. They can replace publication-redacted summary copies with authentic originals. Keep the transformation manifest to explain this difference.

The V1 evidence archive contains generated datasets, all saved experimental records, checkpoints, model statistics, receipts and media. The separate V2 archive contains all original development investigations. Upstream raw demonstration downloads, papers, external simulator assets, environments and caches are excluded. Source-only Git checkout is not a complete artifact download. No public artifact URL has been fabricated or uploaded.

After verifying the archives, restore them from the source checkout root:

```text
python -m zipfile -e failguard-v1-evidence-private.zip .
python -m zipfile -e failguard-v2-original-archive.zip .
python -m zipfile -e rescue-lab-static.zip rescue-lab/dist
```

The third command supplies the original production files needed by the provenance check. Keep archive files outside source Git history.

Run the standalone saved-record check with Python 3.10 or 3.11:

```text
python -B scripts/verify_release_evidence.py --output reproduction-check.json
```

It uses the standard library for episode accounting, native flags, hashes, frozen checkpoint identities and source/media provenance. Add `--media` after installing ImageIO and its FFmpeg backend to decode video metadata. The output must be new. This check never starts physics or writes into frozen experiments.

For the existing prepared release, also run:

```text
python -B scripts/release_m11.py check
```

That command requires the local preparation inventory and verifies preserved files and packaged copies. It is not a fresh-checkout bootstrap command.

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
