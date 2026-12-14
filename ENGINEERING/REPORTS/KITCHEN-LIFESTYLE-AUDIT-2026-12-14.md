# Kitchen Lifestyle+ — comprehensive audit and acceptance

Date: 2026-12-14
Scope: Leaf Reef storefront and administration, synthetic/local only.
No production data, live prices, customer data or payment credentials were touched.

## Baseline

- `main` remains `12583425a95fcacdb6c5386a0721c7f6dad14ba6` until remote delivery.
- Local implementation branch: `feat/modern41`; implementation commit
  `c355f5628b8486b293079cf4c7ba788389a97d4e` contains the approved
  Kitchen Lifestyle+ and Leaf Ops layers.
- Existing suite before this package: 657 Python passed / 112 skipped; 275 Node passed.
- The current preview uses the synthetic development database and closed checkout.

## Capability matrix

Status: PASS = exercised in the running app; PARTIAL = capability exists but the
stated workflow is incomplete or only partially qualified; GAP = absent;
NOT_RUN = not executed in this environment.

| Area | Status | Evidence / limitation |
|---|---|---|
| Arabic RTL storefront shell | PASS | Chromium at 320/390/768/1440; no horizontal overflow |
| Homepage hero and owner copy | PASS | Existing appearance copy fields; image and text render |
| Categories, search, sort and availability filter | PASS | Existing catalog browser suite |
| All-products grid and product cards | PASS | 2 columns at mobile, 3 at desktop; 44px add controls |
| Product detail and package/preparation choice | PASS | Dialog and choice journey exercised by browser suite |
| Cart, delivery city, minimum and coupon | PASS | Existing checkout browser tests |
| Checkout submission | PASS (closed) | `LEAFREEF_ALLOW_CHECKOUT=0`; no live order |
| Order tracking | PASS | Existing status/tracking surface |
| Repeat order | PASS | Explicit revalidation dialog; existing browser test |
| Customer account / saved addresses | GAP | No customer authentication/account model exists |
| Seven-section catalog target | PARTIAL | Live data has legacy categories; non-destructive mapping still required |
| Weekly/monthly subscription plans | PASS | Existing subscription offer/admin tests |
| Subscription enrollment/renewal/collection | PASS | Existing native-PG and local suites |
| Box builder and component inventory | GAP | No box-components model or reservation workflow |
| Stock adjustment with reason | PASS | Receipt/waste/correction/return audit path |
| Batch/lot expiry and waste planning | GAP | No batch/lot/expiry model in current schema |
| Product/category/package/modifier administration | PASS | Product editor and options tests |
| Coupons and free shipping | PASS | Coupon admin and checkout tests |
| Banners and campaign scheduling | PASS | Banners browser/admin tests |
| Delivery cities and fees | PASS | Existing city/checkout tests |
| Cut-off/windows/lead-time controls | PARTIAL | City fees and delivery text exist; full scheduling controls are not a single qualified flow |
| Admin orders and manual collection | PASS | Existing order lifecycle tests |
| Admin customers/reports | GAP | No dedicated customer or reports panel |
| Appearance draft/preview/publish/restore | PASS | Existing appearance tests and browser |
| Homepage composer | PARTIAL | Order/hide for three optional sections; no arbitrary block composer |
| Admin task-first home | PASS | Attention queue, summary cards, recent orders, shortcuts |
| Leaf Ops visual layer | PASS | Warm task-first theme applied over existing controls |
| Performance target 95+ / LCP ≤2.5s | FAIL | Lighthouse 68–74 performance; LCP 4.9–5.9s in repeated local runs |
| Accessibility target 100 | PASS | Lighthouse accessibility 100 after weight-label contrast fix |
| Security isolation and closed payments | PASS | Existing suite; no production changes |
| Real WebKit / real devices / TV / Flutter | NOT_RUN | Runtime unavailable or incomplete; not claimed |

## Design and UX findings

1. **Resolved — hero and imagery:** a rectangular, white-background packshot was
   placed inside an arch and read as an unstyled cutout. Replaced with a rounded
   warm frame that contains the real packshot without cropping.
2. **Resolved — duplicate navigation:** header cart and bottom cart competed on
   mobile. The header cart is hidden on mobile; the bottom cart remains.
3. **Resolved — discovery:** “ماذا تطبخ اليوم؟” is now a compact optional path
   above the catalog; traditional categories and search remain primary.
4. **Resolved — density:** mobile hero ≈316px, meal strip ≈82px, first product
   card begins ≈710px; two product cards are visible above the bottom nav.
5. **Resolved — admin coherence:** Leaf Ops uses the same warm cream/olive/terracotta
   language, compact task tabs and a real attention queue.
6. **Open — product photography:** real packshots are studio bowls; a richer
   lifestyle image set is a content/photography decision, not a CSS defect.
7. **Open — admin empty state:** the synthetic preview has no orders, so the
   attention queue correctly says there are no urgent tasks. It does not prove
   wrong-order or high-volume behaviour; those are covered by fixtures/tests.

## Integration and architecture findings

- `index.html` is a single storefront shell; `kitchen.js` only augments discovery
  and delegates to existing `shop.js` search/render functions. No second cart or
  price authority.
- Admin remains one large document with five top-level panels; the visual layer
  does not remove any control. Its size is a maintainability risk, not a reason
  to rebuild it.
- Old CSS cascade remains heavy (~82 KiB unused CSS reported by Lighthouse).
  This is the primary performance blocker.
- Appearance composer is still bounded to the existing section model. It must not
  be described as a full CMS.

## Business logic and data integrity

No pricing, stock, order, subscription, coupon, delivery or snapshot logic was
rewritten in this visual package. Existing tests passed:

- integer halalas and server-calculated totals;
- order snapshot and idempotency suites;
- stock adjustments and cumulative package/option availability;
- subscription snapshots, renewal, collection and delivery;
- coupon aggregation and checkout revalidation;
- delivery city/minimum rules;
- CSRF and admin authorization.

Open risks are the GAP items above (box composition, batch expiry, customer
accounts/reports), not changes hidden inside this visual layer.

## Priorities

**P0 — before calling the store launch-ready**
1. Performance package: remove/replace unused legacy CSS, defer non-critical
   styles, measure LCP on a stable synthetic dataset.
2. Resolve Broker `GIT_OPERATION_FAILED` or obtain the owner-authorized branch
   update path so the exact head can be reviewed and merged.
3. Decide whether customer accounts are in launch scope. They are not implemented
   today; do not present the status page as an account.

**P1 — commercial completeness**
4. Box components + reservation/consumption model.
5. Batch/lot/expiry and waste planning.
6. Full homepage section composer (not just order/hide).
7. Delivery cut-off/window controls in one owner workflow.

**P2 — scale and operations**
8. Reports and customer operations panel.
9. Further admin panel decomposition and CSS reduction after measurement.
10. Real-device/WebKit/TV qualification when runtimes are available.

## Acceptance evidence

- Python: 657 passed / 112 skipped.
- Node: 275 passed.
- Chromium full catalog/checkout/admin suite: PASS at 320/390/768/1280/1440.
- Lighthouse (local synthetic preview): performance 68–74, accessibility 100,
  best practices 96, SEO 66, LCP 4.9–5.9s, CLS up to 0.142 in one run.
- Screenshots: `research/leafreef-benchmark/kitchen-lifestyle/`.
- No production deployment, payment activation, live price change or customer
  data access.
