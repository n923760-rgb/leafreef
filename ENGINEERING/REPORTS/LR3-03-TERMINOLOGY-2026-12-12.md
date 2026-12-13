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
- `python -m pytest -q` (with the project test extras): **649 passed, 112 skipped, 81 subtests passed** on the current rebased head.
- Browser-QA harnesses (`scripts/check_catalog_browser.py` and
  `scripts/qa_subscription_customer_ui.cjs`) assert the same period label; both
  changed with the migration.
- Static regression: subscriber administration and both 409 API messages use
  period terminology, the collection summary uses "للفترة", and the collection
  cache-buster is `collection-terms-2`.
- `gitleaks detect --no-git --source app`: no leaks.
- `git diff --check`: PASS.
- No API shape, database, payment, catalog, gate or deployment change.
- No remote write or deployment; branch is local only.

## State

Rebased onto current `main` `60127718f079b4e0f3ff692361cd470116e3ed90`.
No LR3-03 terminology change was already merged on main; the branch contains
only the LR3-03 commits plus the rebased evidence commits.

Local branch `feat/lr3-03-subscriber-terminology`, code head
`fedbef73588a3d381db762efb0074e6f3c6b47a5`; evidence commit contains this
report. Base `60127718f079b4e0f3ff692361cd470116e3ed90`. Full Python suite:
649 passed, 112 skipped, 81 subtests passed; bundle generated from the exact head
and verified after packing.
The earlier exact review was for the pre-rebase head and is not reused as a
signed review for this head.

This is a local development result, not a release acceptance. Browser and
native-PostgreSQL qualification remain required before any release decision.
