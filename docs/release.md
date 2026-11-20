# Prepare and deploy the reviewed release

**Publication update, 2026-11-20:** The owner authorized the public [source repository](https://github.com/peeta-devaraj/FailGuard) and [Rescue Lab deployment](https://failguard-zeta.vercel.app/). Publication uses only the corrected source and static packages from `releases/v1-publication-docfix1/`, with owner-authorized README and security-reporting updates. GitHub private vulnerability reporting is enabled. Original archives remain private. The preparation history below records the earlier qualification stages; it does not replace the corrected publication inputs or their manifests.

M11 prepares local review artifacts. It does not push Git, create a GitHub repository/release, publish a report or deploy a site. FG-059's publication clause remains subject to explicit later authorization.

**Qualification update, 2026-11-20:** M11 engineering is complete. The static bundle is independently distributable. Use `releases/m11-qualification/failguard-source-qualified.zip` for a source publication review. The original source-review ZIP retains workstation hostnames in eleven XML receipts and is not the current publication candidate. Original V1/V2 archives remain private. See the [scope decisions and advisory triage](release_qualification.md).

## Artifact layout

`releases/m11/artifacts.json` records ZIP size, SHA-256 and intended use. Each ZIP has a per-member manifest.

- `failguard-source-review.zip` is the initial, preserved M11 review snapshot. It contains the historical path-redacted copies but still has XML hostnames. Do not publish this ZIP. Its historical manifest remains unchanged.
- `releases/m11-qualification/failguard-source-qualified.zip` is the new publication derivative. `qualification-derivatives.json` records hostname redactions and current documentation differences from the original review snapshot. Existing experimental records are unchanged except for the explicitly declared hostname attributes in publication copies. Neither a derivative nor its manifest replaces byte-original evidence.
- `rescue-lab-static.zip` contains the final M10 production site unchanged, with license notices added alongside it. This is the deployment artifact.
- `failguard-v2-original-archive.zip` preserves every V2 investigation and registration verbatim. Keep it private.
- `failguard-v1-evidence-private.zip` preserves generated data, checkpoints and original experimental evidence. Raw upstream demonstrations, external papers/assets and environment caches are excluded. Keep this intentional large asset private and outside source Git history.

The original Git history and evidence retain historical local paths. A source-review snapshot is a publication derivative, not a claim that those original files had different hashes. Restore original evidence for strict artifact reproduction. Never publish a derivative as the byte-original registration.

## Review before a GitHub release

Inspect `verification.json`, `evidence-check.json`, `dependency-advisories.json` and `build-check.json`. The release preparation scans current source/site copies for common secrets, user paths and unexpected files above 50 MiB. It collects installed Python and locked npm license evidence. It does not certify security or replace a legal review of asset use.

If publication is later authorized, use the qualified source derivative from a clean repository. Do not commit `.setup`, environments, original evidence ZIPs or generated data into source Git. Original evidence is not an approved public release asset. No remote, public artifact URL, maintainer identity or DOI is invented. Set a security-reporting route and confirm rightsholder/citation details. A DOI is optional. Faculty permission for cross-course submission remains independent of source/static availability.

## Deploy the frozen static site

Extract `rescue-lab-static.zip`. Configure the static host's document root to the extracted directory containing `index.html`, `assets/` and `lab/`. No runtime build, environment variable or API service is needed. Preserve names and case. Serve `.json` as JSON, `.mp4` as video and `.vtt` as WebVTT. Support byte-range requests for video seeking. Relative URLs work under a site subdirectory.

For local review:

```text
python -m http.server 4173 --bind 127.0.0.1 --directory releases/m11/site
```

Then inspect `http://127.0.0.1:4173/`. Check both videos, shared seek/speed, filters and honest empty states, method swapping, causal chart reveal, captions and transcript. The silent demo is exactly sixty seconds. Successful physical actions remain distinct from task success. The two filmed scenarios do not cover every severity or represent result frequency.

Before eventual public hosting, use HTTPS and host security headers. No hosting action is performed here. The original `rescue-lab/dist` and all M10 asset hashes remain unchanged.

## Re-run packaging checks

Preparation is an ordered local workflow: `release_m11.py freeze`, isolated dependency/test/build checks, `release_m11.py package`, then `release_m11.py check`. Freeze and package refuse to overwrite prepared directories and archives. Check can be repeated without physics. Use a separate workspace for another complete preparation. The original experiment runners are not invoked by packaging.
