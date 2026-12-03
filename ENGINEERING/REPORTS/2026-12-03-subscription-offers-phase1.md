# Subscription offers — phase 1

Baseline: deployed 03cef9e per owner rollout evidence. New branch only; no production changes.

This phase introduces owner-managed weekly and monthly offers in the existing config document store, a revision-checked authenticated admin editor and an optional storefront inquiry section. Price is the total period price in integer halalas; delivery inclusion and delivery count are explicit. Disabled by default, no seeded plans, public only if shop open and valid WhatsApp contact enabled. No subscription records, payment, inventory reservation, schedule or order is created. Existing order and checkout behavior unchanged. No DDL or new dependencies. Admin edits audited. PostgreSQL and SQLite lifecycle tests included; native mandatory count increases by one, no skipped tests accepted.

Next phases: determine product/variant selection and price snapshots, city/delivery validation, subscription lifecycle and pause/cancel, idempotent manual enrollment, per-delivery orders/reservations, owner dashboard, operational acceptance, separate release approval. No automatic renewal or electronic payment until explicitly designed and authorized.

Validation status: CI pending, no production deployment.

First CI (`47151182577`): native PostgreSQL 74 cases PASS; browser PASS; regression failed because the synthetic landing DOM lacked `replaceChildren`; release identity failed because two invariant tests still expected 73 cases. Updated the DOM fixture and added explicit subscription rendering/unsafe contact tests; synchronized strict count tests to 74, including rejecting 73 and 75. No gate weakened. New head requires full CI.
