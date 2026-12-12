# LR3-03 subscriber terminology — 2026-12-12

## Scope

Subscriber-facing administration terminology only. Contract/cycle API
identifiers and stored records are unchanged.

Visible labels now use "الفترة" instead of "الدورة" in:

- `app/static/subscription-contracts-admin.js`
- `app/static/subscription-activation-admin.js`
- `app/static/subscription-enrollment-admin.js`
- cache-busted asset references in `app/static/admin.html`
- assertions in the two affected Node tests

## Evidence

- `node --check` on all three changed scripts: PASS.
- `node --test tests/subscription_contracts_admin.test.cjs
  tests/subscription_schedule_review.test.cjs
  tests/subscription_enrollment_admin.test.cjs
  tests/subscription_activation_admin.test.cjs`: **27/27 PASS**.
- `git diff --check`: PASS.
- No API, database, payment, catalog, gate or deployment change.
- No remote write or deployment; branch is local only.

## State

Local branch `feat/lr3-03-subscriber-terminology`, commit
`12d5d4df31f70a195802d49afd16aecc58105488`.

This is a local development result, not a release acceptance. Browser and
native-PostgreSQL qualification remain required before any release decision.
