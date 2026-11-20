# Third-party notices

Original FailGuard code and documentation use Apache-2.0. Upstream terms remain attached to reused materials. The dependency inventory describes available license evidence, not ownership of upstream work.

- ManiSkill 3.0.1 uses Apache-2.0 at revision `a4a4f9272ad64b1564035874b605ceb687b63ed8`. Its [license](https://github.com/mani-skill/ManiSkill/blob/a4a4f9272ad64b1564035874b605ceb687b63ed8/LICENSE) and [third-party notice](https://github.com/mani-skill/ManiSkill/blob/a4a4f9272ad64b1564035874b605ceb687b63ed8/LICENSE-3RD-PARTY) also identify BSD-licensed PyTorch3D material. Tasks, motion-planning examples, conversion tools, and baseline examples remain attributed to the ManiSkill team.
- The official demonstrations' [pinned card](https://huggingface.co/datasets/haosulab/ManiSkill_Demonstrations/blob/d674485bbffdd533914e52d272fdda34c0515608/README.md) declares Apache-2.0. Raw upstream demonstrations and downloaded papers are omitted from the source bundle. Retrieval instructions preserve the revision and file hashes.
- SAPIEN, MPLib, PyTorch, TorchVision, NumPy, SciPy, Gymnasium, h5py, scikit-learn, Matplotlib, ImageIO, and other Python distributions retain their own licenses. The inventory records versions, classifiers, license expressions and texts, including any copyleft terms. Executable environments are not redistributed.
- React and React DOM use MIT. Vite and its dependencies retain their package licenses. The static bundle includes collected npm notices, including build-only packages. Optional packages absent on this host retain their lockfile license metadata.
- FFmpeg binaries and codecs are not bundled. The existing demo has no music or third-party audio. Segoe UI was used to rasterize captions through the installed Windows font. Font files are not distributed. Re-rendering requires an appropriately licensed local font installation.
- Panda URDF, meshes, textures and other simulator assets retain upstream asset-specific terms. External asset directories are excluded from the archives. Media depict simulated assets. Review upstream notices before redistributing additional assets or changing media use.

`releases/m11/dependency-inventory.json` and `releases/m11/licenses/` hold the collected evidence. Source and static packages carry relevant copies. Missing SPDX metadata alone does not imply a missing license when a distribution supplies license text, as ManiSkill does.

Algorithm attribution: Double DQN separates online action selection from target evaluation, following [van Hasselt, Guez, and Silver](https://arxiv.org/abs/1509.06461). FailGuard's measurements are its own bounded simulation evidence. No third-party paper's results are presented as project results.
