# Repository Review Report

Date: 2026-07-09  
Scope: the complete repository (`gsc.py`, `scripts/auth.py`, packaging, and documentation)

## Summary

The project is a focused Google Search Console CLI with a clear small-codebase design. The audit identified four security issues, three reliability/code-quality issues, and two documentation/distribution issues. Every actionable item below has been implemented and verified.

| ID | Area | Severity | Finding | Status |
| --- | --- | --- | --- | --- |
| SEC-01 | Sitemap fetching | High | `index bulk` followed arbitrary sitemap URLs, including nested sitemap-index entries, without a scheme, destination, redirect, depth, response-size, or URL-count boundary. | Resolved |
| SEC-02 | XML parsing | Medium | Sitemap XML used the standard parser without an explicit defensive parser or resource limits. | Resolved |
| SEC-03 | OAuth response | Medium | The helper extracted only `code` from a pasted redirect URL and did not validate the OAuth `state` returned by Google. | Resolved |
| SEC-04 | Credential handling | Medium | Refresh tokens and temporary PKCE state used default file permissions; the helper accepted raw client secrets on the command line. | Resolved |
| REL-01 | Safe defaults | Medium | When no site was configured, the CLI silently selected the first Search Console property. | Resolved |
| REL-02 | Error handling | Medium | Sitemap collection swallowed per-sitemap errors, could submit duplicate URL inspections, and suppressed every Python warning globally. | Resolved |
| REL-03 | Input validation | Low | Site URLs, fetch URLs, date ranges, and bulk limits were largely unchecked before API or network work began. | Resolved |
| DX-01 | Packaging | Medium | The README documented a `gsc` executable, but the repository had no package metadata or console-script entry point. | Resolved |
| DX-02 | Tests and README | Medium | There was no automated test suite or lint configuration, and setup guidance promoted raw secrets in shell arguments. | Resolved |

## Implemented Remediation

- Replaced `urllib` sitemap retrieval with public-address validation, redirect revalidation, and IP-pinned HTTP(S) connections. The final version also closes the DNS-rebinding race found during validation.
- Added `defusedxml`, a 5 MiB response cap, bounded sitemap depth/document count, URL validation/deduplication, and a configurable hard-capped inspection limit.
- Added atomic owner-only JSON persistence for tokens and PKCE state, OAuth redirect-state comparison, and a file-only client-configuration flow; raw client-secret arguments are no longer accepted.
- Removed automatic property selection, validated sites/URLs/dates/limits, surfaced skipped-sitemap warnings, and stopped globally suppressing warnings.
- Added a `uv`-managed `pyproject.toml`, lockfile, installable `gsc` and `gsc-auth` commands, Ruff, and unit tests.
- Rewrote the README for the supported installation, secure authorization flow, safe bulk behavior, and development checks.

## Verification

- `uv run ruff check .` — passed.
- `uv run python -m unittest discover -s tests -v` — 14 tests passed.
- `uv run gsc --help`, `uv run gsc-auth --help`, and `uv run gsc index bulk --help` — passed.
- `uv build --out-dir /private/tmp/gsc-cli-dist` — source distribution and wheel built successfully.
- `uv run --with pip-audit pip-audit` — no known third-party dependency vulnerabilities.
- The generated security-scan report recorded zero surviving reportable findings after remediation and validation.

## Final Status

Complete. All report items are resolved; no residual actionable issue from this review remains.
