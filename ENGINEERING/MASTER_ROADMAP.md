# Leaf reef 3.0 — Simply Fresh / Simply Manage
Owner-approved direction: 2026-12-06. Status: development, not release approval.
Baseline main: aac8bd525d54ce6c0d9ef46a313fd3aed566d3d8.
Authority: AGENTS.md; central engineering-governance README consulted as reference, no silent policy adoption.
## Baseline inventory
Complete recursive Git tree (not truncated): 390 blobs: root 64, app 94, tests 113, release 38, ENGINEERING 35, scripts 24, docs 11, deploy 9, .github 2. Open PR list empty at inspection. Existing offer feedback branch fb50562981cb1189177055cc79fd21a79ed90ffd is unqualified.
Reviewed AGENTS, README, DESIGN, fixed journey report, release blockers, subscription offers model/API/editor and tests; inventory is complete but line-by-line audit of all files is NOT_RUN. main.py 95233 bytes, admin.html 51597, refinements.css 45264, shop.js 32650, admin.js 32564. Size is a review signal, not proof of duplication. README preview/old test counts need reconciliation, not deletion of historical evidence.
Owner-reported production: exact image sha256:60ce3e6e7638ba987c65d5ffba545b3b779cd0dbcb4d59c443061539173a5129; PostgreSQL 17, migration 6 new tables/17 total PASS, backup restore PASS, admin read enabled, mutation gates off. Exact new image security scan NOT_RUN in this review; prior release acceptance does not transfer. No VPS access. Owner reports offer save failure; root cause unconfirmed. Offers PUT is independent of subscription contract gates.
## Product decisions
Arabic RTL mobile-first. Preserve existing data, identifiers, snapshots, audit, integer halalas, server authority, optimistic revisions, CSRF/auth and explicit gates. Hide contract/cycle jargon in UI, retain domain records. No new framework/dependency without justified evidence. Seven approved catalog sections unchanged. Evergreen preparation section already fixed in HTML; retain visibility and legacy compatibility. Editable campaigns, product content, prices, category ordering, delivery and offer settings; fixed reusable layouts and security rules. No fabricated freshness claims, prices or products. Tajawal and existing natural green tokens.
## Roadmap and gates
| ID | Scope | Acceptance | State |
|---|---|---|---|
| LR3-00 | Baseline, inventory, docs, risk register | pinned tree, open PR review, scoped findings and evidence | inventory PASS; detailed audit partial |
| LR3-01 | Offer save diagnosis and repair | actual authenticated API/browser add/edit/save/reload; invalid field feedback; stale revision and unavailable products; no checkout impact | CODE_QA_PASS; production report unresolved |
| LR3-02 | Simple offer editor | list + one-plan editor, per-plan save with revision-safe preservation of other plans; separate general settings; advanced city/rotation/choices/profit disclosures; hidden draft; keyboard/mobile | CORE PASS; release pending |
| LR3-03 | Subscriber workflow | subscribers, preparation/delivery, collection; one guided enrollment with preview and explicit confirmation; renewal from subscriber; preserve idempotency, snapshots, financial audit and status invariants | PLANNED |
| LR3-04 | Admin 3.0 | dashboard, orders, products/categories, subscriptions, preparation/delivery, appearance, reports, settings; task-first navigation, local feedback, no lost edits, mobile product editor | LR3-04A, LR3-04B, LR3-04C merged; batch/catalog mapping pending |
| LR3-05 | Storefront 3.0 | natural identity, concise hero, catalog first on mobile, category cards, static preparation, optional subscription banner, accessible bottom nav; draft/publish/rollback compatibility | local PASS; delivery pending |
| LR3-06 | Shopping flow | search, package/modifier choice, cart, delivery estimate, checkout, tracking; repeat-order only with explicit revalidation; no automatic charges | local PASS; delivery pending |
| LR3-07 | Engineering | inspect duplication and CSS cascade, route extraction by domain with unchanged API/auth, shared UI, media optimization, documentation index; incremental PRs, no blanket rewrite | PLANNED |
| LR3-08 | Commercial readiness | owner-approved offers, actual cost/margin review, pilot subscribers, verified manual collection and delivery operations, no auto renewal/payment | PLANNED |
| LR3-09 | Release | full Python/Node/native PG/browser qualification, exact image vulnerability scan, verified backup/restore, isolated staging, owner-approved rollout and feature gates, post-deploy smoke and rollback | BLOCKED until prior gates |
| LR3-10 | Full admin commerce control | products, categories, packages, preparation, stock, offers/boxes, subscriptions, banners, section order, theme, delivery/payment/notification settings; draft/preview/publish/restore | research PASS; hero proof admin-managed PASS; partial gaps named in admin audit |
| LR3-11 | Benchmark and original UX | 10–15 live references, captured notes/screenshots, three original prototypes, recommended hybrid | research and prototypes PASS locally |
| LR3-12 | Storefront composer | composable homepage sections, draft/preview/publish/restore, audit history, no hardcoded commercial content | PLANNED |
| LR3-13 | Delivery and commercial controls | cut-off, lead time, delivery windows, payment/notification readiness, owner-facing settings | PLANNED |
| LR3-14 | Option and box inventory | optional preparation capacity, box composition, reservations, audit/replay | PLANNED |
## Test matrix
320/390/768/1280 CSS px, RTL, keyboard/focus, touch 44px, no horizontal overflow; real API browser tests alongside synthetic fixtures. Test successful save, invalid/missing fields, weekly limit, no enabled plan, stale revision, failed request and retry, disabled/unavailable products, preservation of existing offers, auth/CSRF. Test enrollment/activation/renewal/collection/status/delivery in disposable PG17; no production test records. Performance targets LCP <=2.5s, CLS <=0.1, INP <=200ms measured where supported; distinguish lab and field. No skipped check counted PASS.
## Risks and operating rules
P0 save failure unconfirmed; diagnose via sanitized HTTP status/validation and reproduce. P0 exact production image security scan outstanding; no new gate opening until reviewed. P1 admin complexity, monolithic entrypoint and CSS overlap; measure before refactor. P1 restore ACL/role coverage and off-host backup unverified; plan separate verification. P1 offer display and subscriber operations are separate; do not conflate inquiry with enrollment. P2 historical docs and compose override accumulation; reconcile without deleting active files. No production mutation, deployment, payment, DNS or gate change without explicit approval. No unapproved catalog changes. Each PR records PASS/FAIL/NOT_RUN, exact SHA, tests, limitations and rollback. Hold dependent phases when required checks fail. Maintain this single roadmap and dated evidence reports.
## Verification checkpoint — 2026-12-07
- LR3-01: PR #139 (merge 3c66db8931bfc30188ff4e04b3ccfc133a2f006b) and PR #140 (merge 8e41c9803d63101048b47e50145fb79a9e4d330b) merged; main qualification runs 47687167909 / 47687167890 and 47714757718 / 47714757734 succeeded. Invalid drafts and weekly limit leave saved data unchanged. Actual reported production save failure has not been reproduced or diagnosed on production.
- LR3-02 independent plan save: PR #141 merged at 86c8c4f2b724e6d661702b10060e4640321ad159; main runs 47761129386 / 47761129379 succeeded. Isolated browser checks preservation of incomplete drafts and general display settings.
- LR3-02 compact editor: PR #142 head 1b84424ed42aa0a21736efc7546fe3ef4ec4b1a5; runs 47761845198 / 47761844997 succeeded (all five jobs); merged at 886d72eda089504e23fcc25c3eb5b566fa7b49de. One editor at a time; collapsed advanced choices; keyboard and invalid-field recovery covered. Local syntax PASS; local Chromium NOT_RUN (executable unavailable); actual CI browser PASS.
- LR3-02 independent display settings: PR #143 head 74915731c91d9ca6212e54978e37b984c51cc960; runs 47762344307 / 47762344343 succeeded (all five jobs); merged at b87ff579d83c569090fd243605aec3ee703373e4. Syntax PASS; actual browser verifies settings save preserves saved plans and incomplete local draft. Bulk save remains for reorder/deletion. Post-merge main CI in progress at checkpoint, not counted as passed.
- No production deployment, migration, feature gate change or payment activation. Rollback by reverting the relevant PR in a new reviewed change; no schema changes.
## Next action
LR3-03: review subscriber-facing administration terminology and task flow; retain technical contract/cycle identifiers and records. Continue isolated browser and native PostgreSQL qualification. Production diagnosis and owner-approved release remain separate.

## Batch delivery policy — 2026-12-08
Owner requests faster, accurate, coherent batches rather than micro-PRs. Group changes by shared acceptance goal; develop independent work in parallel only where file/API ownership is clear. Each batch includes implementation, regression coverage, design consistency, evidence and rollback. Do not merge on partial CI; verify exact head and post-merge main. No fixed change count, no unrelated rewrites, no production deployment or gate changes without explicit approval.
- A: Admin experience (LR3-04): dashboard, products, orders, settings and responsive navigation.
- B: Subscription experience (LR3-03): plans, subscribers, enrollment, renewal, preparation and collection; preserve all financial and privacy invariants.
- C: Storefront (LR3-05): catalog-first layout, coherent identity, editable campaigns, fixed preparation journey.
- D: Shopping (LR3-06): search, options, cart, checkout and tracking.
- E: Engineering (LR3-07): measured duplication, CSS, performance and security.
- F: Commercial release (LR3-08/09): exact-image scan, backup/restore, staging, explicit rollout approval.
Checkpoint: #146 merged 196da42d3f33a3b4c4bcd983b292cfd6cc2907f7; main runs 47910897410 / 47910897316 success. #147 merged f455e9fce6dee300cad720bb3bcd6361a1ab8b90; main runs 47938198707 / 47938198881 success. Dedicated subscriptions panel and feature-aware shortcuts qualified. Production save diagnosis and exact-image security scan remain outstanding.

## Storefront design checkpoint — 2026-12-08
Batch C / LR3-05 groups the catalog shortcut and ordering help in the introduction. A published campaign button takes the primary slot. Wide screens show a three-column photo catalog and phones use compact product rows. The mobile logo keeps its 82px minimum. Review the 390px and 1280px PNGs in browser evidence; their catalog and prices are fixtures. Acceptance includes keyboard destination focus, visible search, no horizontal overflow, and the existing basket and coupon journeys. Revert the frontend PR to restore the prior layout.
Next in batch D / LR3-06: check finding a product with Arabic search, choosing an available package and preparation, and editing it from the basket on a small screen.

## LR3-03 terminology checkpoint — 2026-12-13
Subscriber-facing admin and API error copy now uses "الفترة" instead of "الدورة" in contracts, activation, enrollment, collection, renewal, the landing estimate and both 409 messages; internal `cycle_id`/`cycle_index`, API paths, stored data, money rules and permissions are unchanged. Rebased onto current main `60127718f079b4e0f3ff692361cd470116e3ed90`; no LR3-03 terminology change was already merged. Local branch `feat/lr3-03-subscriber-terminology`, code head `fedbef73588a3d381db762efb0074e6f3c6b47a5`; full Python suite 649 passed/112 skipped/81 subtests passed, `git diff --check` PASS. bundle generated from the exact head and verified after packing. No remote write, no deployment, no release approval. Browser and native-PostgreSQL acceptance remain NOT_RUN.

## LR3-04A storefront UX checkpoint — 2026-12-13
The mobile category rail now exposes horizontal continuation with an inline fade and scroll snapping, and the primary add action remains a comfortable touch target. A disposable Chromium assertion covers the rail and touch target at 390px. Exact local evidence: 649 Python passed, 112 skipped, 81 subtests; 274 Node passed; browser suite all PASS including 320/390/768/1280 layouts and the new rail check. No pricing, catalog, checkout, payment, production or permission change. Remote PR, signed review and merge remain pending broker inbox intake.

## LR3-04C admin task-first checkpoint — 2026-12-13
Dashboard metrics are accessible buttons linked to their order views, and the mobile admin page clears the fixed bottom navigation. Exact local evidence: 649 Python passed/112 skipped/81 subtests, 274 Node passed, full browser suite PASS at 320/390/768/1440 including the new metric and clearance assertions. No orders, money, stock, permissions or production change. Bundle intake is the shared Secure Bundle Intake path.

## LR3-04B inventory checkpoint — 2026-12-13
The admin now records reasoned, auditable stock movements for tracked base packages and explicit variants without changing historical order snapshots. 654 Python passed/112 skipped/81 subtests; 274 Node passed; full browser suite PASS including the adjustment panel. No live catalog or production data was changed. Batch/lot expiry, box lifecycle, and the approved seven-section data mapping remain separate reviewed slices.

## LR3-05 storefront checkpoint — 2026-12-13
Visual review found a tall hero, inconsistent category marks, a redundant sort label, and low product-card density. The update adds two factual proof chips, a consistent all-products category mark, a single sort label, a 96px mobile image area, a 168px desktop hero image, and stronger price/add hierarchy while preserving 44px actions and the existing catalog, cart, checkout, banner, subscription and preparation journeys. 654 Python passed/112 skipped/81 subtests; 274 Node passed; full browser suite PASS at 320/390/768/1280. No catalog, price, payment, order, subscription or production data changed.

## LR3-06 repeat-order checkpoint — 2026-12-13
Order tracking now offers explicit repeat-order reconstruction. Current catalog prices and stock are revalidated; missing or reduced lines are shown, confirmation is required before basket replacement, and no order, payment or charge is created. 654 Python passed/112 skipped/81 subtests; 274 Node passed; full browser suite PASS including the repeat dialog at 320/390/768/1280. Production, payment and stored order data unchanged.


## Owner mandate — 2026-12-13

The owner adopted a permanent requirement for full admin control of products,
categories, weights, preparation, stock per package/choice, offers/boxes,
subscriptions, banners, homepage content and ordering, appearance, delivery and
commercial settings. Draft, preview, publish and restore are required for editable
design/content. Commercial data must not be hardcoded when it can be administered.

The permanent benchmark method (10–15 real stores, desktop/mobile screenshots,
concrete strengths/weaknesses, three original RTL prototypes, browser/Lighthouse
validation) is recorded in `product-engineering-standard` and applied in
`LEAFREEF-BENCHMARK-2026-12-13.md`, `LEAFREEF-DESIGN-DIRECTIONS-2026-12-13.md`,
and `LEAFREEF-ADMIN-CONTROL-AUDIT-2026-12-13.md`. The recommended first
implementation is the A+B hybrid: market-first discovery with a preparation
composer, and the weekly box as an optional retention path after commercial terms
are approved.


## Leaf Reef Dynamic Store 3.0 sequence — 2026-12-13

The owner approved the hybrid direction: market-first discovery (A), a preparation
composer inside product detail (B), and an optional weekly box path (C) after
commercial terms. Work proceeds in reviewed, independently merged slices:

- **DS3-01 — owner-authored storefront copy:** eyebrow/headline/subtitle/footnote
  through appearance draft/preview/publish/restore; admin-managed proof; larger
  factual hero image and consistent check marks. Local PASS; delivery in review.
- **DS3-02 — section composer:** extend the existing appearance sections to
  owner-managed section copy/order/visibility with draft and rollback; no new CMS.
- **DS3-03 — category and product presentation:** larger real imagery, professional
  icon system, admin-managed category imagery/fallbacks.
- **DS3-04 — option/box inventory:** per-choice capacity, box composition and
  reservation semantics.
- **DS3-05 — delivery/commercial controls:** cut-off, lead time, windows and
  payment/notification readiness.
- **DS3-06 — performance/accessibility:** responsive images, CSS reduction,
  compression and Lighthouse regression gates.

Each slice must keep the existing catalog, cart, checkout, subscriptions, inventory,
snapshots, permissions and order history intact, and must be tested with synthetic
products/categories at 320/390/768/1280 before merge.


## Leaf Reef Modern 4.0 — concept review — 2026-12-13

Three radically different interactive concepts are ready for owner selection:
Editorial Commerce (editorial/magazine), Fresh Minimal (product-first, uncluttered)
and Market Studio (bento, control-room admin). Each includes storefront and admin
surfaces, category/search, product configuration, cart, checkout preview and admin
tabs. Measured at 390/1440 with no horizontal overflow or page errors; Lighthouse
performance 88–90 and accessibility 94–95 on the concepts (99/100 on the gallery).

Recommended entry: **Fresh Minimal** as the primary surface, with Editorial's large
photography and Market Studio's task-oriented admin language. No visual direction is
implemented in the application until the owner selects it. Functional DS3 work can
continue independently; production data, payments and Hermes V5 remain untouched.


## Leaf Reef Modern 4.0 — Fresh Minimal+ implementation — 2026-12-14

Owner selected **02 Fresh Minimal** and approved **Fresh Minimal+**. The first
implementation slice is now in the application, not only in prototypes:

- **M4-01 — storefront shell:** compact RTL hero, early products, two-column mobile
  cards with uncropped imagery, unified bottom navigation, single search path,
  owner-editable tagline “الطزاجة في كل تفصيلة”, compact Weekly Harvest styling,
  and product/cart/checkout visual alignment.
- **M4-02 — light task-first admin:** light surfaces, compact sticky tabs, task-first
  home cards, responsive category controls, and the same controls/APIs preserved.
- **M4-03 — owner presentation control:** category chips can be image-led or plain
  text from settings; existing category order/visibility and appearance draft/
  preview/publish/restore remain the source of truth.
- **Performance:** logo reduced from 134 KB to 7 KB; skeleton grid and early body
  class removed the large CLS event. Local Lighthouse (staging, 390px):
  performance 62, accessibility 98, best-practices 93, SEO 66; LCP 3.9s, CLS 0.55
  in the last run (CLS varies with lazy product loading). Performance 95+ remains
  a measured gap, not an accepted claim.

Verification: pytest 657 passed / 112 skipped; Node 275 passed; Chromium journey
suite PASS at 320/390/768/1280. Production data, payments and Hermes V5 unchanged.


## Leaf Reef Kitchen Lifestyle+ — 2026-12-14

Owner selected Concept C (Kitchen Lifestyle) and Leaf Ops as the final visual
directions. The application now loads a warm Kitchen Lifestyle+ layer over the
existing commerce DOM and a Leaf Ops admin layer over the existing controls.

- Storefront: compact hero, rounded uncropped packshots, optional “what are you
  cooking?” shortcut, search/categories retained, 4:3 cards, 44px actions,
  single mobile cart and a warm bottom navigation.
- Admin: task-first attention queue, warm task tabs, compact forms; all existing
  product/category/package/modifier, orders, coupons, banners, subscriptions,
  delivery, appearance and audit controls retained.
- Verification: 657 Python passed / 112 skipped; 275 Node passed; Chromium full
  suite PASS at 320/390/768/1280/1440; Lighthouse accessibility 100, performance
  68–74, LCP 4.9–5.9s.
- Gaps recorded in `ENGINEERING/REPORTS/KITCHEN-LIFESTYLE-AUDIT-2026-12-14.md`:
  performance target, full composer, box component inventory, batches/expiry,
  customer account/reports. No production, payment, live price or customer data
  change. Remote delivery remains blocked by Broker GIT_OPERATION_FAILED.
