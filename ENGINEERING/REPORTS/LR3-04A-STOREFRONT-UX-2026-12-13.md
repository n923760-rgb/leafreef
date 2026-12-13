# LR3-04A — storefront customer UX completion

Date: 2026-12-13
Base: `2501b0856cbbafbb32d816fcb479ec727c2db91b`
Scope: mobile catalog continuation affordance and primary add-action touch target only. No pricing, catalog, checkout, payment, production or permission changes.

## Change

- The mobile category rail now has a visible inline-end fade and inline scroll snap, so a clipped category reads as horizontal continuation rather than a rendering defect.
- The primary add-to-cart action is at least 46px high on narrow screens.
- Added a disposable Chromium acceptance check that requires the rail to overflow, exposes a continuation affordance, keeps the add action at least 44px, and prevents horizontal page overflow at 390px.

## Evidence

Executed on the exact local worktree with synthetic data only:

```text
pytest -q
649 passed, 112 skipped, 81 subtests passed

node --test tests/*.test.cjs
274 passed, 0 failed

scripts/check_catalog_browser.py
all checks PASS, including:
- mobile category rail continuation and add touch target
- shared typography, palette, gutters and touch targets at 320/390/768/1280
- product cards, basket reflow, banners, empty/closed-preview states
- admin home/products/orders/settings at 320/390/768/1440
```

Browser evidence is disposable and is not committed. The visual review found the rail continuation issue; the test now guards it.

## Limits

- Native PostgreSQL and production are not exercised by this package.
- Checkout remains gated; no payment or production data was used.
- Remote PR, signed review and merge require the broker inbox intake path, which is an administrator-owned write.

## Rollback

Revert this report and the CSS/browser-test change in a new reviewed change; no schema, data or permission changes.
