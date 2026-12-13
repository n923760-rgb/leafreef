# LR3-04B — inventory adjustment workflow

Date: 2026-12-13
Base: `56defab47d33720f6bc7a62133c8785757e1671d`
Scope: first integrated inventory slice for LR3-04B. No catalog data, production data, payment, order snapshot, or permission changes.

## Decision support

The owner approved the seven-section direction and test-first catalog changes. The
live mapping still requires a read-only PostgreSQL inventory and a reviewed data
mapping; this package does not mutate any existing category or product.

## Change

- New admin endpoint `POST /api/admin/products/{id}/stock-adjustment`.
- Supports base-package or explicit-variant stock, with reasons `receipt`,
  `waste`, `correction`, and `return`.
- Rejects zero adjustments, negative resulting stock, sign/reason mismatches,
  untracked stock, missing variants and explicit-mode base adjustments.
- Writes an append-only `inventory_adjusted` audit record with a required
  idempotency operation ID and before/after quantities, variant label, reason
  and note. Replaying any recorded movement returns the original result without changing
  stock; the lookup covers the full audit history. The editor blocks adjustments
  while package edits are dirty and makes package fields inert during the request.
- Product editor exposes a stock-movement panel populated only with tracked
  packages; it refreshes the visible balance after a successful movement.
- Audit view labels inventory movements separately from ordinary product edits.
- Existing order item snapshots and totals are not touched.

## Evidence

```text
pytest -q
654 passed, 112 skipped, 81 subtests passed

node --test tests/*.test.cjs
274 passed, 0 failed

scripts/check_catalog_browser.py
all PASS, including the stock-adjustment panel and existing storefront/admin journeys
```

## Limits / next slices

- Upper stock bound is enforced at 1,000,000; replay and audit rollback are covered.
- Batch/lot expiry and box-level consumption are not yet modelled; they need a
  reviewed migration and PostgreSQL qualification.
- Live category mapping and fruit/onion data decisions remain owner-controlled.
- No production data, payment or deployment change.

## Rollback

Revert this report and the API/UI/test change. No schema or existing data was
modified; audit history remains append-only.
