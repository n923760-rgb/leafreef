# Release dependency locks — R4 candidate

Scope: linux/amd64, Python 3.12.16, PostgreSQL production image only.

- Runtime: 21 hashed wheels; R3 VPS clean builds passed. Both Dockerfiles now install this same hash-locked runtime (no unpinned requirements.txt image path).
- Development: 8 hashed wheels in `dev-linux-amd64.txt` (migration tooling only).
- Tests: 35 hashed wheels in `test-linux-amd64.txt`; all Python CI jobs use a clean venv and `--require-hashes`. The owner evidence reports successful clean installation. CI verification remains required.
- Node: exact direct versions in `npm/package.json`; acquire `package-lock.json` from the official npm registry before freezing; `npm ci --ignore-scripts` verifies package integrity. No fabricated integrity hashes.
- PostgreSQL: pinned amd64 service digest for CI and as the Compose preview default (`LEAFREEF_PG_TEST_POSTGRES_IMAGE` may still override explicitly); no production upgrade is authorized.

`python release/test_lock.py --root . --require-npm` validates lock/evidence consistency. Full lock `complete` stays false: legacy runtime, complete toolchain, browser binaries/OS, actual CI and reproducibility remain outside proven scope. A record or CI manifest is not a release approval. R3 image IDs and RootFS layers differ; promote the exact qualified image rather than rebuilding. Never change live tags or database for this qualification.

For updating dependencies, resolve in a clean linux/amd64 Python 3.12 environment, verify actual wheel hashes against registry metadata, test offline hash-enforced installation, and review version differences before replacing locks. Keep generated evidence outside frozen source except reviewed lock metadata and package lock files.

## Dependency refresh candidate — 2026-12-29

Requirements updated (`fastapi>=0.168.4`, `uvicorn>=0.58.0`, `httpx>=0.29.0`, `python-multipart>=0.0.37`, `psycopg[binary]>=3.3.11`, `pglast>=8.9`) and runtime/dev/test hashed locks regenerated from PyPI metadata for linux/amd64 Python 3.12.16 wheel selection. Local clean hash-enforced install and `pip check` passed under Python 3.12.3 with the refreshed test lock, followed by 702 Python tests (106 optional PG/Docker skipped), 100 release-identity tests and 282 Node tests. `complete` remains false; full CI (native PostgreSQL, container build/image check, browser, backup) and independent qualification are still required before any release claim. No production image, tag, database or deployment was changed.

Node test lock refreshed 2026-12-29: `@electric-sql/pglite` 0.6.4 and `@electric-sql/pglite-socket` 0.3.5 with regenerated `package-lock.json`; `release/test_lock.py --require-npm` passes and local embedded PGlite tests (`test_database.py`, `test_postgres_export.py` except pgserver-only case) pass; `test-lock.json` embeddedPostgres direct dependencies updated.

## Security candidate — 2026-12-03

Owner Trivy report for `4c4f4af` identified 29 Pillow findings (5 critical) and one fixable Debian libzstd finding. Pin Pillow 13.0.0 for Python 3.12 linux/amd64 using the official PyPI wheel SHA-256 (`https://pypi.org/project/pillow/13.0.0/`). The existing base digest is retained; the candidate Dockerfile installs the exact signed Debian security package `libzstd1=1.5.7+dfsg-1+deb13u1` (https://security-tracker.debian.org/tracker/DSA-6657-1). APT repository availability is not a reproducible-build proof. Historical observed runtime remains historical. `REGISTRY_METADATA_CANDIDATE` records metadata verification only, not a successful install; CI must run the existing hash-required clean installs, package checks and full suites. New exact image Trivy scan and risk assessment of remaining findings are mandatory before production approval. No vulnerabilities are suppressed.
