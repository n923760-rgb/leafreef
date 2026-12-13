# DS3-01 — owner-authored storefront copy and visual hierarchy

Date: 2026-12-13
Base: `afa9666930f5fa53081d77a12d3eadb229cac6ca`
Program: Leaf Reef Dynamic Store 3.0 (recommended A+B hybrid, first slice)

## Delivered

- Added owner-managed copy fields to the existing appearance document:
  eyebrow, headline, subtitle and footnote. They use the same draft, preview,
  publish and restore lifecycle as images, palette, section order, button and
  proof.
- Added `PUT /api/admin/appearance/copy` with revision checks, auth, audit
  (`appearance_copy_updated`), length limits and no production bypass.
- Catalog exposes only validated non-empty copy keys; blank owner fields fall
  back to the existing defaults instead of publishing empty commercial content.
- Removed the hardcoded proof text from the page; the proof strip is rendered
  only from the owner-managed appearance document.
- Added a visible eyebrow slot, consistent SVG check marks on proof chips,
  larger hero imagery (104px mobile / 220px desktop), and preserved RTL,
  44px actions and 320/390/768/1280 overflow constraints.
- Admin browser test configures copy and proof through the real API, publishes
  them, verifies the owner fields and customer-visible result.

## Before / after evidence

- `research/leafreef-benchmark/before-after/before-390.png`
- `research/leafreef-benchmark/before-after/after-390.png`
- `research/leafreef-benchmark/before-after/before-1280.png`
- `research/leafreef-benchmark/before-after/after-1280.png`
- `research/leafreef-benchmark/before-after/leafreef-before-after.png`

The after mobile view keeps a full product card visible, the hero copy is
owner-authored and legible, the proof chips have a consistent icon treatment,
and the category rail retains its intentional horizontal continuation.

## Verification

```text
pytest -q
656 passed, 112 skipped, 3 warnings, 81 subtests passed

node --test tests/*.test.cjs
275 passed, 0 failed

scripts/check_catalog_browser.py
all PASS at 320/390/768/1280, including owner copy fields, published copy,
proof, product/cart/checkout/tracking journeys, appearance publication and
admin proof values.
```

## Lighthouse (local synthetic server)

Run against the local test server with the real static assets, not production:

- Performance: **84**
- Accessibility: **100**
- Best practices: **96**
- SEO: **66** — the test server is intentionally non-indexable while the
  storefront is inactive; this is not a production SEO certification.
- FCP 2.5s · LCP 3.9s · TBT 0ms · CLS 0.062.

Opportunities recorded for the next performance slice: responsive images
(~129 KiB), unused CSS (~89 KiB), text compression (~147 KiB), modern image
formats (~74 KiB). Do not optimize the synthetic demo by disabling features.

## Limits / next slices

- General homepage section composer, arbitrary section copy and section-level
  preview are still LR3-12.
- Option-level inventory, box builder, delivery cut-off/window controls and
  payment/notification admin remain LR3-10/13/14.
- No production data, payment, catalog price or order data changed.

## Rollback

Revert the copy endpoint, appearance fields, HTML eyebrow/proof slots and the
static rendering/CSS changes. Appearance documents without `copy` remain valid.
