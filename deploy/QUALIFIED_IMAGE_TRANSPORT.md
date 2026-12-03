# TECH-003B — exact-image transport and final hardening

This change preserves the CI-tested PostgreSQL application image instead of rebuilding it on the VPS. The container qualification job exports the exact image after its checks, verifies Docker save metadata and the configuration digest, and uploads a separate archive on main push. PR builds exercise export but are not promotable.

Owner-side verification (clean exact main checkout, test-lock Python environment, authenticated gh):
```bash
python release/promotion.py verify --root . --out /path/to/new-private-dir \
  --qualification-run MAIN_QUALIFICATION_RUN --notification-run MAIN_NOTIFICATION_RUN
```
The verifier independently collects five small evidence artifacts, checks the two exact successful main push runs and their attempts, downloads the image artifact by ID, verifies the GitHub ZIP digest and inner archive digest, and checks the expected image configuration and sole candidate tag. `--load` explicitly imports the image, then checks app bytes, package inventory, labels, platform and non-root user against the CI report. It never starts a service or changes production tags.

This is transport qualification, not production release approval. No production registry publication, historical provenance, byte-identical reproducibility, off-host backup, or production runtime change is claimed. The existing release-mode gate remains fail-closed. Before deployment, validate the actual live Compose configuration, use scripts/prepare_release_backup.py with the verified current image, retain the previous image and data volumes, and exercise isolated deployment/rollback. Never restore an old production dump as routine image rollback.

Payment callback tests use fake provider responses only. Shared checkout amount calculation keeps the existing transactional reservation and payment-state behavior. No schema change, new package, payment activation or UI rewrite is included.


## Unified image-only rollout

deploy/rollout.py is the owner-side entrypoint. It accepts the exact current Compose
file chain, private env-file, project directory, old image ID, both successful main
run IDs and a new private output directory. It checks live Compose config hashes,
container/DB identity, persistent data mounts and runtime gates, then verifies and
imports the exact qualified image. The default stops after generating a verified
image-only override. It does not recreate any container. The owner must explicitly
supply both --apply and --approve-exact-image-promotion to authorize a deployment
under the exact-image policy (not a claim of byte-identical builds). This performs a
fresh verified backup/restore rehearsal before any app recreation. The old image
remains in the local store; rollback recreates only the app from the original
configuration, never restores an old database. A failed/uncertain rollback stops
and requires owner review. Production Compose credentials and backup contents remain
private. Off-host backup is a separate operational requirement; configure an approved
destination before treating disaster recovery as complete.

The existing Docker integration test rehearses forward and reverse application
image switches using a disposable derivative of the tested image and a synthetic
manual order. This does not exercise production configuration or data.

### Daemon-local image identity

A loaded image may expose an OCI manifest digest instead of the CI config digest (containerd image store). The verifier preserves the CI `imageId` and independently records `localImageId` for runtime comparisons. For alternate IDs it requires a single OCI manifest descriptor matching the daemon ID, a new local Docker save whose config SHA-256 matches the original archive, identical ordered RootFS diff IDs, the full application/dependency probe, and stable tag identity. Existing tag collisions are verified before loading. Rollout uses only the verified local ID. This does not relax archive or CI identity checks and does not assert reproducible builds.
