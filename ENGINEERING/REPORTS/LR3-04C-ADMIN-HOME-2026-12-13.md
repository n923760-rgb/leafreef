# LR3-04C — task-first admin home

Date: 2026-12-13
Base: `9d3af858ff58fdae2376140aa375ba69640723d0`
Scope: admin home metric cards and mobile bottom-navigation clearance. No orders, money, stock, permissions, production or project-identity changes.

## Change

- Dashboard metrics are now real buttons, each linked to its relevant order view
  (new, preparation, pending collection, electronic review, or all orders).
- Every metric has an explicit Arabic accessible name.
- Mobile admin page reserves enough bottom padding for the fixed tab bar so the
  final quick-action card is not covered.
- The disposable Chromium suite asserts 7 metric buttons, accessible labels,
  and mobile bottom clearance.

## Evidence

```text
pytest -q
649 passed, 112 skipped, 81 subtests passed

node --test tests/*.test.cjs
274 passed, 0 failed

scripts/check_catalog_browser.py
all PASS, including admin_home_products_orders_settings_320_390_768_1440
```

## Limits

- No PostgreSQL, production or payment exercise.
- LR3-04B product/option/inventory decisions remain separate.

## Rollback

Revert this report and the admin JS/CSS/browser-test change; no schema or data change.
