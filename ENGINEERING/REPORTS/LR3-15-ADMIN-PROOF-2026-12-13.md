# LR3-15 — admin-managed storefront proof

Date: 2026-12-13
Base: `d1d89509473d05a2c26185f947fe5f1e7e3a4c2f`
Scope: remove the hardcoded hero proof strings introduced by the earlier visual
pass and make the proof strip owner-managed through the existing appearance
draft/publish/restore model.

## Change

- The storefront proof strip is now hidden and empty in HTML; no commercial text
  is hardcoded there.
- Admin appearance settings add two 60-character proof fields and a save action.
- The proof is stored in the appearance document, previewed/saved as a draft,
  published through the existing publish action, and restored with the same
  rollback path as palette/section/theme changes.
- Catalog exposes only two non-empty, length-valid proof labels; malformed stored
  values are ignored rather than rendered.
- The browser test configures proof through the real admin API, publishes it, and
  asserts both the owner field values and the customer-visible chips at
  320/390/768/1280.

## Evidence

```text
pytest -q
655 passed, 112 skipped, 3 warnings, 81 subtests passed

node --test tests/*.test.cjs
275 passed, 0 failed

scripts/check_catalog_browser.py
all PASS, including admin proof values, published proof chips, 390px overflow,
existing catalog/cart/checkout/tracking journeys and appearance publication.
```

## Limits / next slices

- The proof strip is not a general CMS; the next composer work covers arbitrary
  homepage sections and richer draft/publish history.
- No production data, payment, catalog price or order data changed.

## Rollback

Revert the appearance proof endpoint, static fields and catalog rendering. Existing
appearance documents without `proof` remain valid and render no strip.
