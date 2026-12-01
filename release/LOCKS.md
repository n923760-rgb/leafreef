# Release dependency locks — R4 candidate

Scope: linux/amd64, Python 3.12.16, PostgreSQL production image only.

- Runtime: 21 hashed wheels; R3 VPS clean builds passed. Legacy Dockerfile is unchanged.
- Development: 8 hashed wheels in `dev-linux-amd64.txt` (migration tooling only).
- Tests: 35 hashed wheels in `test-linux-amd64.txt`; all Python CI jobs use a clean venv and `--require-hashes`. The owner evidence reports successful clean installation. CI verification remains required.
- Node: exact direct versions in `npm/package.json`; acquire `package-lock.json` from the official npm registry before freezing; `npm ci --ignore-scripts` verifies package integrity. No fabricated integrity hashes.
- PostgreSQL: pinned amd64 service digest for CI; Compose uses `LEAFREEF_PG_TEST_POSTGRES_IMAGE` only when explicitly supplied. Production default remains `postgres:17`; no production upgrade is authorized.

`python release/test_lock.py --root . --require-npm` validates lock/evidence consistency. Full lock `complete` stays false: legacy runtime, complete toolchain, browser binaries/OS, actual CI and reproducibility remain outside proven scope. A record or CI manifest is not a release approval. R3 image IDs and RootFS layers differ; promote the exact qualified image rather than rebuilding. Never change live tags or database for this qualification.

For updating dependencies, resolve in a clean linux/amd64 Python 3.12 environment, verify actual wheel hashes against registry metadata, test offline hash-enforced installation, and review version differences before replacing locks. Keep generated evidence outside frozen source except reviewed lock metadata and package lock files.
