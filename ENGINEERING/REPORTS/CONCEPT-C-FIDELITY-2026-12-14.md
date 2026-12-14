# Leaf Reef — Concept C Fidelity Rebuild & Verification

Date: 2026-12-14
Branch: `feat/modern41`
Commit: `4f3f5f90bb446cbc1f8d3c391388f11da7cef6e4`
Environment: local synthetic preview only. No production data, payment activation, or deployment.

## What changed

- Replaced the additive "recolor" approach with a storefront visual layer built from the Concept C structure:
  - two-tone headline (`العشاء يبدأ` + terracotta `من هنا.`);
  - red/terracotta kicker, idea chips, primary CTA and secondary ordering link;
  - circular product plate, overlapping second product plate, angled "طبق اليوم" callout;
  - the `cSteps` narrative moved immediately after the hero, before search/category browsing;
  - bottom navigation rebuilt with real SVG icons and the cart/search/products/home hierarchy;
  - category rail constrained to one line with a continuation mask, 48px controls and no horizontal page overflow.
- Kept the required traditional commerce path (search, categories, all products, filters, checkout) after the narrative; this is a deliberate functional requirement, not a leftover old layout.
- Leaf Ops retained the task-first header, attention strip, summary and quick actions; mobile review found no blocking defects.
- Replaced the 487 KB Noto Sans Arabic storefront font with the existing 118 KB Tajawal family, added GZip middleware and a hero-image preload. This reduced LCP from 5.5 s to ~3.2–3.4 s in the local Lighthouse run.
- Updated the approved storefront copy defaults in API, admin fallback and preview. Owner-editable copy remains server-driven.

## Visual review evidence

Vision-backed review of the actual implementation, not only Lighthouse:

- Mobile storefront: PASS. The reviewer confirmed two-tone headline, kicker, chips, overlapping product composition, recipe callout and bottom navigation; "Blocking defects: None."
- Desktop storefront: PASS for the hero. The reviewer confirmed the hard white sticker was removed and the hero is coherent; minor polish only (dense hero, small floating labels, possible `الساسيات` typography).
- Mobile Leaf Ops: PASS. Task-first dashboard with visible KPIs and quick actions; no blocking layout/navigation defects.
- Side-by-side comparison: approved model and actual app are both rendered; actual has the approved hierarchy and visual language while retaining traditional search/categories required by the product brief. The remaining differences are functional (search below the narrative, standard home/products/search/cart nav) rather than a return to the old Fresh Minimal layout.

Screenshots are stored at:
`engineering/research/leafreef-benchmark/kitchen-lifestyle/`
- `fidelity-mobile-final.png` (model | actual)
- `final12-390.png`
- `final12-1440.png`
- `final12-admin-390.png`

## Verification

| Check | Result |
|---|---|
| Python tests | PASS — 657 passed, 112 skipped |
| Node tests | PASS — 0 failed |
| `scripts/check_catalog_browser.py` | PASS — RC=0, including 320/390/768/1440 and checkout/admin flows |
| Horizontal overflow | PASS at 320/390/768/1440 |
| Cart/product/search/navigation smoke | PASS at 320/390/768/1440 |
| Lighthouse Accessibility | 100 |
| Lighthouse Best Practices | 96 |
| Lighthouse Performance | 92 |
| Lighthouse SEO | 66 (synthetic preview is intentionally noindex) |
| LCP | ~3.2–3.4 s (target ≤2.5 s) — not met |
| CLS | 0.001–0.049 (target <0.1) |
| TBT | 0 ms |

## Gaps / not claimed

- Performance 92 and LCP ~3.2–3.4 s do not meet the requested 95+/≤2.5 s. The remaining LCP cost is the photographic hero and simulated mobile throttling; no claim of meeting the target is made.
- The full commercial feature list (optional customer accounts, saved addresses, order history/reorder, customer reports, complete homepage composer, seven-section migration, box builder, batches/waste, weekly/monthly subscriptions, delivery/settings) was exercised only where covered by the existing test suites above. This pass did not add a new end-to-end qualification matrix for every module.
- Git delivery remains blocked by the broker `GIT_OPERATION_FAILED` path; this commit is local and has not been pushed.
- No production or payment changes were made.
