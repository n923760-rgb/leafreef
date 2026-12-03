# Security remediation candidate — 2026-12-03

Baseline: owner Trivy 0.74.0 scan of local image `sha256:af40a3df81fd0cf2cb6e8bb6e25661e130cdb53d3fb3c39b96959afe1da17f6b`, commit `4c4f4afccb935aa6dd4a619529618a11fd1e1582`. 54 Debian HIGH findings (one fixed-version available); 29 Python findings (5 CRITICAL, 24 HIGH, all Pillow 12.3.0). Counts are findings, not distinct CVEs.

Candidate: Pillow 13.0.0 exact CPython 3.12 manylinux x86_64 wheel pinned in runtime and test locks; official PyPI checksum `42d63be3af4f9b951b199b0a9d23365d37ab14687e6d77b74940432c8515c4ca`. Debian DSA-6657-1 exact libzstd1 security version installed in candidate build. No production changes, no database changes, no scanner ignore list.

Acceptance: hash-required installs and package inventory, full CI (including media upload tests), exact qualified image promotion, new Trivy JSON scan, no unresolved CRITICAL or fixable HIGH without remediation, explicit review of every remaining unfixed HIGH, verified fresh backup/restore, separate owner approval. Current result: NOT_RUN for new candidate CI and scan. Existing report does not establish exploitability or absence of other vulnerabilities. Production remains NO_GO.
