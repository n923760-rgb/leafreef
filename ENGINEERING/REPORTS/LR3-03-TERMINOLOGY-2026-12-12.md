# LR3-03 subscriber terminology — 2026-12-13

## Scope

Subscriber-facing administration terminology only. Contract/cycle API
identifiers and stored records are unchanged.

Visible labels now use "الفترة" instead of "الدورة" in:

- `app/static/subscription-contracts-admin.js`
- `app/static/subscription-collection-admin.js`
- `app/static/subscription-activation-admin.js`
- `app/static/subscription-enrollment-admin.js`
- `app/subscription_renewal_api.py` (409 error copy)
- `app/subscription_collection_api.py` (409 error copy)
- `app/static/landing.js` (estimated total)
- the Admin subscription hint in `app/static/admin.html`
- cache-busted asset references in `app/static/admin.html` and `app/static/index.html`
- assertions in the affected Node tests

The follow-up commit also covers the collection summary and the estimates
landing page, which the first terminology pass left unchanged.

## Evidence

- `node --check` on all changed scripts: PASS; `py_compile` on both changed APIs: PASS.
- `node --test tests/*.test.cjs`: **266/266 PASS**.
- Static regression: subscriber administration and both 409 API messages use
  period terminology, the collection summary uses "للفترة", and the collection
  cache-buster is `collection-terms-2`.
- `gitleaks detect --no-git --source app`: no leaks.
- `git diff --check`: PASS.
- No API shape, database, payment, catalog, gate or deployment change.
- No remote write or deployment; branch is local only.

## State

Local branch `feat/lr3-03-subscriber-terminology`, code commits
`12d5d4df31f70a195802d49afd16aecc58105488`,
`03d08067457319a9c53f6b1dbc44f8ce5fde3b57` and
`88a408992ad138f37854d05fcbafc04d37425113`; evidence commits `93bcde7`,
`be401c7` and `e95afac`.

This is a local development result, not a release acceptance. Browser and
native-PostgreSQL qualification remain required before any release decision.
