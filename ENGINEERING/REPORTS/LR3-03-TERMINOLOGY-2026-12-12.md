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
- `node --test tests/*.test.cjs`: **269/269 PASS**.
- Static regression: subscriber administration and both 409 API messages use
  period terminology, the collection summary uses "للفترة", and the collection
  cache-buster is `collection-terms-2`.
- `gitleaks detect --no-git --source app`: no leaks.
- `git diff --check`: PASS.
- No API shape, database, payment, catalog, gate or deployment change.
- No remote write or deployment; branch is local only.

## State

Rebased onto current `main` `96d8f3e07aa3c3efb5201a85ca10976f2889f8f3`.
No LR3-03 terminology change was already merged on main; the branch contains
only the six LR3-03 commits plus the rebased evidence commits.

Local branch `feat/lr3-03-subscriber-terminology`, code head
`8b641588d9c22fe88d23e75357c9eec043b077ff`; evidence commit contains this
report. Base `96d8f3e07aa3c3efb5201a85ca10976f2889f8f3`. The earlier exact
review was for the pre-rebase head and is not reused as a signed review for
this head.

This is a local development result, not a release acceptance. Browser and
native-PostgreSQL qualification remain required before any release decision.
