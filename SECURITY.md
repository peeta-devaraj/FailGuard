# Security and release review

Release preparation scans current publication copies for common credential patterns, machine-specific user paths, unexpected large files and dependency license evidence. Checksums verify bytes, not trustworthiness.

PyTorch checkpoints and simulator snapshots can contain pickle objects. Load only provenance-checked artifacts in an isolated research environment. Do not load untrusted `.pt` files. Static Rescue Lab never loads checkpoints or executes simulator code.

The site needs no credentials, backend API, uploads or telemetry. The public static deployment uses HTTPS, host security headers, and JSON, MP4 and WebVTT MIME types. Packaging alone performs no deployment.

The existing Git history and original evidence retain historical machine paths. Publish the prepared source snapshot from a reviewed clean repository instead of pushing the working directory blindly. Original archives require privacy review and retain their bytes. Do not remove failed outcomes to clean metadata.

A lockfile and pattern scan do not establish absence of vulnerabilities. The M11 receipt records package-audit results and unavailable database access. Resolve material findings without silently modifying frozen M10 assets.

Report suspected vulnerabilities through [GitHub private vulnerability reporting](https://github.com/peeta-devaraj/FailGuard/security/advisories/new). Private reporting is enabled for `peeta-devaraj/FailGuard`. Sign in to GitHub and select **Report a vulnerability** on the repository's Security page. Never put vulnerabilities, credentials, or private research evidence in public issues.
