# Leaf Reef — admin control audit and roadmap additions

Date: 2026-12-13
Scope: owner-controlled commerce operations. This audit is based on the current admin
HTML/JS/API and the live feature inventory; it does not alter production data.

## Audit result

| Owner requirement | Current capability | State | Next action |
|---|---|---|---|
| Products: names, descriptions, images, prices | Product editor, image upload, quick edits, archive/restore | PASS | Keep |
| Categories: add, order, hide, archive | Category editor, sort, visibility, archive/restore | PASS | Keep |
| Package weights and preparation options | Explicit variants, weight/unit, modifiers, per-modifier target packages | PASS | Keep |
| Stock per product/package | Base and explicit-variant stock, audited adjustments | PASS | Keep |
| Stock per preparation option | No modifier stock field or reservation | **GAP** | Add optional modifier capacity with migration/reservation design |
| Offers, discounts, coupons, boxes | Coupons, free shipping, box-like products; no dedicated box builder | **PARTIAL** | Add admin box composition/cadence editor |
| Weekly/monthly subscriptions | Subscription offers, contracts, enrollment, delivery, collection | PASS | Keep; owner terms still needed |
| Banners, homepage content, section order | Banners, promo, featured IDs, announcement, category sort | **PARTIAL** | Add composable section order + draft/publish/rollback |
| Store colors and appearance within identity | Published palettes, reading size, appearance preview | **PARTIAL** | Constrained token editor for approved palettes, not arbitrary CSS |
| Delivery zones, fees, receiving times | City zones and fees; pending-review minutes | **PARTIAL** | Add order cut-off, lead time and delivery-window settings |
| Payment methods, notifications, commercial settings | Payment flags/readiness, transfer accounts, WhatsApp, coupons | **PARTIAL** | Add explicit owner-facing payment/notification status, no key display |
| Draft/preview/publish/restore for editable designs | Immediate saves; no general version history/rollback | **GAP** | Add versioned storefront configuration with preview and restore |

## Roadmap additions

- **LR3-10 — Full admin commerce control:** close the PARTIAL/GAP rows above,
  beginning with composable homepage sections and option/box inventory.
- **LR3-11 — Benchmark and original UX:** completed research and three prototypes;
  implementation of the recommended hybrid is a separate reviewed package.
- **LR3-12 — Storefront composer and rollback:** draft, preview, publish and restore
  homepage sections, appearance and content with audit history.
- **LR3-13 — Delivery and commercial controls:** cut-off times, lead times, delivery
  windows, payment/notification status and owner-facing readiness checks.
- **LR3-14 — Option and box inventory:** optional preparation capacity, box
  composition, reservation semantics and audit/replay coverage.

## Implementation rules

- No catalog, price, stock or homepage fixture is hardcoded as live commerce data.
  Defaults may exist only as fallbacks when the owner has not configured content.
- Every new admin capability needs a real browser journey, permission/tenant checks,
  audit records, empty/error/disabled states, draft/publish or explicit save behavior,
  and a rollback path.
- Do not weaken existing CSRF/auth, exact-head checks, snapshots, integer halalas,
  or order/inventory immutability rules.
- No production data, payment activation or release without separate owner approval.
