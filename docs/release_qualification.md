# M11 targeted release qualification

Qualified 2026-11-20. No publication, deployment, dependency change, training or new experiment occurred. Existing M11 evidence and original V1/V2 archives remain unchanged.

**Static site: GO. Qualified research source derivative: GO for disclosed source distribution, subject to owner publication choices. Initial source-review snapshot: NO-GO because of XML hostnames. Original evidence archives: NO-GO for public distribution; keep private.**

## Advisory triage table

All eleven exact package/version pairs are confirmed by primary affected ranges. The original 134 package/advisory rows resolve to 89 package/version issue combinations and 87 distinct canonical issues. Severity labels below come from the canonical GHSA; raw CVSS vectors and all aliases remain in the [complete per-advisory table](advisory_triage.csv). That CSV gives every ID, exact wheel/environment, affected range, trigger, applicability and release action. No record was dropped.

| Exact package/version | Observed environment and declared use | Canonical issues / severity | Advisory IDs | Applicability and release impact |
|---|---|---|---|---|
| certifi 2022.12.7 | WSL archival physics 2022.12.7 | 3; 1 Low, 1 Critical, 1 High | `GHSA-248v-346w-9cwc`, `GHSA-6q48-6c7w-9gw2`, `GHSA-xqr8-7jwr-rhp7` | Outbound TLS trust, including distrusted roots. Historical downloader exposure; offline inference does not perform TLS. Use maintained external retrieval, not this trust store. |
| filelock 4.1.0 | WSL archival physics 4.1.0 | 17; 12 Moderate, 4 Low, 1 High | 17 IDs in the [full table](advisory_triage.csv), including `GHSA-2g95-wg33-c5x2` | 14 conditional shared-lock/cache cases; 3 Windows-only cases do not apply to the observed WSL package. Transitive lock classes/permissions remain unverified. No direct project filelock call. |
| httpcore2 2.3.0 | WSL archival physics 2.3.0 | 1; 1 High | `GHSA-7mj9-2mp8-4m2p` | Secure WebSocket via SOCKS5 proxy; no such call in the project. Historical network tooling remains conditional. No browser/site dependency. |
| httpx2 2.3.0 | WSL archival physics 2.3.0 | 3; 1 High, 2 Moderate | `GHSA-8xx6-hgc6-gc2m`, `GHSA-h4x7-gw46-3wm6`, `GHSA-pf96-p4fj-6566` | Response decompression, multipart headers and conflicting framing. Conditional historical downloader/request exposure. Not used by local selector/controller. |
| idna 3.4 | WSL archival physics 3.4 | 2; 2 Moderate | `GHSA-65pc-fj4g-8rjx`, `GHSA-jjg7-2v4v-x38h` | Crafted domains to idna.encode. Historical network input exposure, not local physics or the site. |
| pillow 12.3.0 | WSL archival physics 12.3.0 | 43; 24 High, 14 Moderate, 5 Critical | 43 IDs in the [full table](advisory_triage.csv), including `GHSA-22hg-r758-rrw9` | 33 named format/API cases absent from declared release workflow; 1 Windows-only case outside WSL; 9 input-dependent cases potentially reachable in offline rendering. No browser Pillow runtime. Reject untrusted media in this environment. |
| requests 2.28.1 | WSL archival physics 2.28.1 | 4; 4 Moderate | `GHSA-9hjg-9r4m-mvj7`, `GHSA-9wx4-h78v-vm56`, `GHSA-gc5v-m9x4-r6x2`, `GHSA-j8r2-6x86-q33q` | Malicious URL/netrc, reused verify=False session, temporary ZIP path and proxy redirects. Conditional historical network tooling. Do not assume credentials or proxies are absent. |
| setuptools 78.1.0 | WSL archival physics 78.1.0 | 3; 1 High, 1 Moderate, 1 Low | `GHSA-5rjg-fvgr-3xxf`, `GHSA-h35f-9h28-mq5c`, `GHSA-xmj3-9gf7-h52w` | One legacy PackageIndex.download case; macOS sdist and Windows installer cases do not apply on WSL. No legacy downloader is part of the declared uv/PEP517 workflow. |
| setuptools 81.0.0 | Windows analysis/build 81.0.0 | 2; 1 Moderate, 1 Low | `GHSA-h35f-9h28-mq5c`, `GHSA-xmj3-9gf7-h52w` | Active Windows PEP517 build pin. macOS-only sdist case is outside the platform. Windows legacy installer requires a different installation path; no such call is in the project. Not a ZIP-source or site runtime blocker. |
| torch 2.11.0 | Windows analysis/build 2.11.0+cu128; WSL archival physics 2.11.0+cpu | 1; 1 Low | `GHSA-rrmf-rvhw-rf47` | Both +cu128 Windows and +cpu WSL wheels. Current eager model dependency; matched torch.jit.script API is unused. Pickle loading is a separate trusted-artifact concern. |
| urllib3 1.26.13 | WSL archival physics 1.26.13 | 10; 7 High, 3 Moderate | 10 IDs in the [full table](advisory_triage.csv), including `GHSA-2xpw-w6gg-jr37` | Proxy/redirect authorization, cookies, streaming/chunking and decompression. Conditional historical outbound networking, not an HTTP server or static dependency. |

For Torch, the canonical label is Low, while OSV also publishes CVSS 3.1 **5.3 Medium** and CVSS 4.0 **1.9 Low**. This is not a blanket low-risk rating for arbitrary model loading. The [primary JIT record](https://osv.dev/vulnerability/GHSA-rrmf-rvhw-rf47) differs from the separate pickle trust boundary. The [setuptools macOS record](https://osv.dev/vulnerability/GHSA-h35f-9h28-mq5c) and [Windows legacy-installer record](https://osv.dev/vulnerability/GHSA-xmj3-9gf7-h52w) have different platform/precondition requirements.

No package is patched or exonerated universally. These findings do not block distributing non-executing source or the independent static site with disclosure. They do block an unrestricted production-runtime or safe-general-download claim for the frozen Python environment. No adversarial exploit test was run. A direct-call search does not prove that a transitive library path cannot execute. File-lock class selection, shared-cache permissions, optional codecs and attacker-controlled network responses remain conditional uncertainties.

## Confirmed privacy findings and source resolution

Eleven XML test receipts in the initial M11 source snapshot contain the workstation hostname. This is a machine identifier, not a detected credential. The earlier user-path scan missed XML metadata. The initial snapshot remains unchanged and is not the recommended publication copy.

The new `releases/m11-qualification/failguard-source-qualified.zip` changes only those hostname attributes in result copies, current release documentation, and explicitly listed qualification files. Every original-to-derived hash is recorded in `qualification-derivatives.json`. XML test outcomes, counts, durations and other attributes are independently compared after ignoring hostname only. Historical `publication-copies.json` and all original manifests remain intact.

The inspected source and site have no detected common credential pattern or private user path. Images have no private EXIF fields; seven video probes have no artist, author, title, comment, location or creation-time field. Software encoder and Matplotlib version tags remain as intended provenance. The existing desktop and demo previews show the application rather than an owner desktop. License author credits are retained and are not misclassified as owner identity.

The static site has no model/pickle, Python, native executable, WebAssembly or external SVG asset. Its only HTTP URL literals in compiled JavaScript are React documentation and XML namespace identifiers. The application fetches relative manifest/scenario JSON; no telemetry, upload, untrusted HTML insertion or remote model service is configured. This is a bounded asset/source inspection, not a browser-engine security certification.

Original V1/V2 research ZIPs remain private and excluded from source Git. Their previously recorded machine paths and descriptions are not removed. The qualified source is a publication derivative and cannot replace originals for frozen fingerprint verification. A source-only public checkout cannot recompute all 828 records without authorized private artifact access.

## Independent static distribution

The unchanged `releases/m11/rescue-lab-static.zip` is technically GO for static distribution. A new Node-only check performs 30 root/subdirectory resource and byte-range checks. It serves HTML, JavaScript, styles, manifest, scenarios, six original clips, demo, captions and transcript with matching bytes. No Python process, checkpoint, model, physics environment or application API is required. The temporary listener closes at the end. Existing M10 browser behavior and M11 six-test frontend evidence are reused; no rebuild or UI audit is repeated.

A host still needs normal static MIME types and video range support. Owner authorization, visibility, domain and security-reporting route remain owner choices. None is invented or deployed.

## Fresh-machine physics verification

This qualification does not run physics. The missing verification is a clean supported Ubuntu 22.04/Python 3.10 installation with compatible CPU Torch, SAPIEN, MPLib, NumPy, Vulkan/Mesa and external Panda assets. Wheel/OS-package availability, asset retrieval and the full controller configuration must be recorded, not inferred from a successful frontend build. Historical manifests must remain unchanged.

A separately authorized bounded verification should:

1. Retrieve trusted frozen artifacts and licensed assets with maintained host tooling, verify their hashes, and provision an isolated environment with a private cache. Record the actual environment and advisory exceptions. A remediated toolchain needs a new environment identity.
2. Construct StackCube-v1/Panda with pd_ee_delta_pos at 20 Hz control and 100 Hz simulation. Compare observation ordering, action scale/bounds, gains, IK configuration and task horizon with the saved full controller descriptor.
3. Cold-restore two existing development snapshots twice and replay twenty unchanged controls per restore, at most eighty controls. Check captured causal observations, controller state, policy queue, monitor history, RNGs and the existing 1e-6 restoration threshold. Do not use new held-out outcomes for tuning.
4. If explicitly authorized, run one predeclared development BC smoke episode of at most 200 controls, preserving failure and video evidence. Native outcomes and physical proxies remain separate. This is a compatibility check, not another efficacy estimate.

Until then, no fresh-machine physics or bit-identical retraining claim is justified. That limitation does not block the independent static site or a disclosed source release. Private artifact access separately limits complete public record reproducibility.

## Documentation and owner decisions

README changes are limited to accurate M11 engineering status, a genuine fixed-retry preview linked to the existing demo, a small architecture overview, and three reproduction tiers. The blocker/release guides distinguish the old snapshot, qualified derivative and private originals. Scientific counts remain fixed retry 36/36, selected DQN 19/36 and no recovery 16/36; no V2 generalization or selector superiority is added.

The owner must choose repository visibility/name and any host, confirm rightsholder/authorship and attribution, choose a maintainer or private vulnerability-reporting route, and approve the intended source/static distribution scope. No contact or URL is invented. A DOI is optional. Faculty approval is relevant to cross-course submission, not automatically to a source/static release. Original evidence stays private under the present instruction.

Technical GO is a qualification decision, not publication authorization. Stop after this qualification.
