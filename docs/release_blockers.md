# Release qualification and remaining gates

Updated 2026-11-20. M0 through M11 are engineering-complete. This guidance supersedes the initial M11 blocker interpretation. It does not revise any historical receipt, experiment, dependency pin or artifact manifest.

## Qualified release scopes

- **Static Rescue Lab: GO for independent distribution.** The frozen static ZIP requires only a browser and an ordinary static HTTP host. Python advisories do not execute in it. Root/subdirectory loads, media byte ranges and file hashes pass a Node-only check. No private image/video metadata, workstation identifier, credential pattern or unsafe executable/model asset was found in the inspected site.
- **Initial M11 source-review ZIP: NO-GO as the publication copy.** Eleven test XML files retain the workstation hostname. The previous user-path scan did not cover this field. Keep this historical ZIP unchanged.
- **New qualified source derivative: GO for disclosed research-source distribution, subject to owner publication choices.** It redacts only those XML hostname attributes, includes updated release guidance, and records every difference from the initial snapshot. It is not a patched or security-certified physics runtime. No dependency is upgraded.
- **Original V1/V2 evidence archives: NO-GO for public distribution.** Keep them private. They retain original local paths and machine descriptions. A future redacted evidence release would be a separately identified derivative with separate review, not a replacement for the original registrations or failures.

## Python advisory resolution

The eleven package/version pairs remain affected by their reported ranges. The [full triage table](advisory_triage.csv) retains all 134 package/advisory rows, including aliases, exact versions, severity evidence, triggering conditions and release impact. These resolve to 89 package/version issue combinations and 87 distinct canonical issues. They are not eleven CVEs and are not 134 independent vulnerabilities.

The matched Torch record concerns `torch.jit.script`, not the separate pickle-loading trust boundary. The project uses eager PyTorch and has no JIT call. It affects both observed Torch wheel variants, rather than only WSL. Its GHSA label is Low, while OSV publishes CVSS 3.1 Medium and CVSS 4.0 Low. Both scales are retained.

Most other matches concern the historical WSL network, image or shared-locking toolchain. Windows-only file-lock cases do not apply to its Linux platform. The setuptools macOS sdist issue is outside the observed Windows/Ubuntu ZIP workflow. Other legacy-install and input-dependent paths remain conditional, not disproven by a direct-call search. No exploit is claimed, and no dependency is declared universally safe.

These are **not blockers on passive source or static distribution with accurate disclosure**. They remain blockers on recommending the frozen environment for arbitrary network downloads, untrusted packages/media, shared writable caches or general production use. Retrieve trusted artifacts using maintained host tooling. Any remediated environment needs a separate identity and validation, leaving historical pins unchanged.

## Remaining owner decisions

Choose repository visibility/name and hosting destination, confirm rightsholder/authorship and attribution, and choose a maintainer/security-reporting route. Decide whether to distribute the qualified source and static site independently while retaining evidence privately. Do not invent contacts, names or URLs. A DOI is optional and is not a release blocker. Faculty permission applies to cross-course academic submission, not automatically to source or static-site availability.

Fresh-machine physics verification limits reproduction claims; it does not block the independent site or a disclosed source release. Original archive access is still required for complete record recomputation. The [qualification report](release_qualification.md) distinguishes the remaining uncertainties and gives the bounded verification plan. No publication is performed by this qualification.
