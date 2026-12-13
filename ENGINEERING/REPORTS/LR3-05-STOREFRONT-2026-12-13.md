# LR3-05 — storefront 3.0 refinement

Date: 2026-12-13
Base: `6a1dec6d13781e54ad2f97fc2f0244444e3465eb`
Scope: storefront discovery and product-card refinement. No catalog data, pricing, payment, order, subscription, production, or permission change.

## Visual review findings

The existing storefront was calm and brand-consistent, but it behaved more like
a landing page than a grocery catalog:

- the hero consumed most of the first mobile and desktop viewport;
- category discovery mixed an image-less active pill with image cards;
- the sort label was redundant and the first product card sat low on mobile;
- product price and the add action were visually quieter than the product title.

## Change

- Added two factual proof chips to the hero: delivery to Abha and Khamis Mushait,
  and preparation based on the customer's choice. No freshness, timing, rating,
  discount, or stock claim was invented.
- Made the "all products" category use the same 24px visual mark and selected-state
  treatment as category cards.
- Renamed the sort control to the single clear label "ترتيب حسب".
- Tightened the mobile hero and catalog spacing, reduced the product image area to
  96px, and raised price and add-action emphasis without shrinking the 44px touch
  target.
- Tightened the desktop hero image to 168px and kept three product cards in the
  grid so product names and prices enter the viewport sooner.
- Preserved the existing catalog search, filters, sort, featured products, campaign
  banners, subscription inquiry, preparation journey, WhatsApp, cart, checkout and
  all existing data contracts.

## Evidence

```text
pytest -q
654 passed, 112 skipped, 3 warnings, 81 subtests passed

node --test tests/*.test.cjs
274 passed, 0 failed

scripts/check_catalog_browser.py
all PASS at 320/390/768/1280, including proof chips, consistent category mark,
sort label, product-card readability, touch targets, overflow, and existing journeys.
```

## Limits / next slices

- Product photography and commercial proof (delivery windows, minimum order,
  guarantees) remain owner-supplied content, not fabricated UI claims.
- The hero uses the existing published media and falls back to its existing
  appearance when no image is published.
- No production deployment, payment activation, catalog mutation or gate change.

## Rollback

Revert this report and the static storefront changes. No schema or stored data was
modified.
