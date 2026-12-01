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
