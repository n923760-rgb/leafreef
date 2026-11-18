# Leaf reef — storefront and discount codes

Base: main `f467b0fbc796fb73fca5daa920b0f3f82fdfa68d`.
Owner requested a storefront landing experience, featured products, editable
content/policies, percentage codes and free-delivery codes. Development only;
merge, production deployment, live payments and WhatsApp activation are separate.

## Customer and administration behavior

- The existing home page is the landing page and catalog. It retains the current
  basket, product options, search, banners and order tracking. No extra entry page,
  third-party embed, external font or new runtime dependency is introduced.
- Delivery cities, fees and minimum come from the catalog. The exact legacy
  default district-fee sentence is displayed as a city-fee sentence; custom notes
  are retained and editable. No promised delivery time or shelf life is invented.
- Owner-editable introduction, up to six featured products and two policy texts
  live in existing config storage. Unavailable/hidden products do not become
  visible through the featured section. Empty policies remain hidden; the owner
  must supply approved policy wording before marketing launch.
- Coupons are in Settings, inside a compact disclosure. Each code is either a
  whole percentage (1–100) of product subtotal or free shipping, never both.
  Optional product-subtotal minimum, percentage cap, expiry and total usage limit
  are supported. Expiry entry is explicitly Saudi time, stored as UTC.
- Codes use 3–32 ASCII letters/digits/hyphens/underscores, normalized uppercase.
  New codes default disabled. A code's text cannot be changed or reused: disable
  the old code and create a different one. Up to 100 historical codes are retained.
- A customer enters one code in the basket. Preview is server-priced and does not
  reserve stock or coupon capacity. Changing items, options, prices or delivery
  city invalidates that preview. Out-of-order responses cannot overwrite a newer
  code. The order endpoint recalculates and checks an expected quoted total;
  changed totals are rejected for review rather than silently charged.

## Storage and monetary contract

- No new table, order column, schema migration, seed, or production-data rewrite.
  Definitions use `config.discount_codes_v1`. Each redemption is an immutable
  `order_events` record inside the same transaction as the new order, inventory
  reservation and idempotency key. Admin edits use document revisions.
- Existing SQLite BEGIN IMMEDIATE / PostgreSQL transaction advisory locks also
  serialize coupon-limit checks, so two orders cannot claim the final use.
- Successful order creation consumes one use. Cancellation, payment failure and
  refunds do not automatically restore a use. This rule is stated in the editor.
  Retrying the same request returns its existing order and does not consume again,
  even if the code has since changed or been disabled. Old no-coupon fingerprints
  remain compatible.
- All money remains integer halalas, with percentage rounding half up. The store
  minimum and the coupon minimum apply to subtotal before discount. Percentage
  discount excludes shipping and honors an optional monetary cap. A free-shipping
  code sets final shipping to zero. Discounts cannot create a negative total.
- `orders.subtotal` remains the original product subtotal; `orders.shipping` is
  the actual shipping amount. `orders.total` is the final payable amount. For a
  percentage order it is **subtotal − product discount + actual shipping**.
  Public token-protected tracking and authenticated administration expose a saved
  discount snapshot so future edits cannot rewrite historical order amounts.
  The notification and hosted invoice use the stored final order total.
- Coupon definitions and redemption notes survive the existing offline backup.
  No live provider calls or payment-state confirmation are added.

## Qualification and limits

- Local JavaScript regression: 126 passed, including stale quote races,
  city/cart invalidation, invalid code and percentage/free-shipping presentation.
- Local full Python regression: 289 passed / 11 optional skipped; two added
  tampering/backup tests also passed. Skipped native/container cases are not
  counted as passed locally.
- Local targeted coupon checks cover rounding/caps, expiry, authentication,
  stale admin revisions, minimum, retries, rollback, forged amounts, backup and
  synthetic SQLite/embedded-PostgreSQL capacity contention.
- Standalone PostgreSQL lifecycle/capacity cases are required in native CI;
  the explicit native suite count rises from 42 to 44 (no existing case removed).
- Browser CI adds a disposable synthetic mobile admin-to-order journey at
  320/390/768/1280 widths, including actual code creation, invalid code, free
  shipping, city invalidation, removal, discounted order and tracking. Screenshots
  contain synthetic data only and are retained with existing CI artifacts.
- Local Chromium launch is BLOCKED by the executor's denied Unix socket call.
  Browser CI is required; a compiled script is not a passed browser journey.
- Full native Docker acceptance and production deployment are NOT RUN locally.
  Full final CI results must be inspected on the exact proposed commit.

## Remaining release work

Review the exact diff and CI evidence before approval. Then test the new image
with a restored PostgreSQL snapshot and media on the VPS, take a fresh backup,
and deploy only with owner approval. WhatsApp still needs a configured sender,
approved template, private server credentials and a separately authorized live
delivery test. No current code or promotion is activated in production by this PR.

## CI evidence on implementation commit 07508b5

- Regression: 291 Python passed, 11 optional skipped; 124 JavaScript passed.
- Standalone PostgreSQL: all 44 cases passed without skips, including lifecycle
  and contention for the last coupon use.
- Container preview, notification PostgreSQL/mobile, existing catalog/banners and
  the new complete landing/coupon browser journey passed.
- Browser output and mobile screenshots were inspected. The title check follows
  its stable storeHeadline ID after the title moved into the landing introduction.
- Evidence: https://github.com/n923760-rgb/leafreef/actions/runs/44181680186
  and https://github.com/n923760-rgb/leafreef/actions/runs/44181680369 .
- Subsequent presentation adjustments format the coupon input and give coupon
  history/audit entries clear Arabic labels instead of showing storage JSON.
  The final branch checks must still be inspected before merge.
