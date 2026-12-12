# LR3-03 subscriber terminology — 2026-12-12

## Scope

Subscriber-facing administration terminology only. Contract/cycle API
identifiers and stored records are unchanged.

Visible labels now use "الفترة" instead of "الدورة" in:

- `app/static/subscription-contracts-admin.js`
- `app/static/subscription-collection-admin.js`
- `app/static/subscription-activation-admin.js`
- `app/static/subscription-enrollment-admin.js`
- `app/static/landing.js` (estimated total)
- the Admin subscription hint in `app/static/admin.html`
- cache-busted asset references in `app/static/admin.html` and `app/static/index.html`
- assertions in the affected Node tests

The follow-up commit also covers the collection summary and the estimates
landing page, which the first terminology pass left unchanged.

## Evidence

- `node --check` on all changed scripts: PASS.
- `node --test tests/*.test.cjs`: **266/266 PASS**.
- Static regression: subscriber administration copy uses period terminology,
  the collection summary uses "للفترة", and the collection cache-buster is
  `collection-terms-2`.
- `gitleaks detect --no-git --source app/static`: no leaks.
- `git diff --check`: PASS.
- No API, database, payment, catalog, gate or deployment change.
- No remote write or deployment; branch is local only.

## State

Local branch `feat/lr3-03-subscriber-terminology`, code commits
`12d5d4df31f70a195802d49afd16aecc58105488` and
`03d08067457319a9c53f6b1dbc44f8ce5fde3b57`; evidence commits `93bcde7` and
`be401c7`.

This is a local development result, not a release acceptance. Browser and
native-PostgreSQL qualification remain required before any release decision.
