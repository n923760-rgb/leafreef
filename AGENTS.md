# Engineering Instructions for Leaf reef

1. Never deploy to production, enable live payment keys, enable checkout, alter DNS, or modify VPS without the owner's explicit authorization.
2. The most recently verified manual-order runtime is PostgreSQL 17; SQLite remains for local development/tests. Inspect the actual VPS runtime and live schema before any migration. Preserve historical orders and run independent PostgreSQL checks plus tested backup/restore before owner-approved schema changes. Never treat seed.json as a replacement for production data.
3. All money amounts are integer halalas. Server recomputes all checkout totals and payment states, never accept amounts from browsers.
4. The approved customer-facing catalog target has seven sections: savings boxes/offers, prepared cut vegetables, hollowed vegetables for stuffing, cooking mixes, leafy greens/herbs, ready-to-eat fruit, and dates/nuts. The seed has eight legacy categories and live data may include custom ones. Inventory the actual database before proposing a non-destructive mapping; never silently delete, merge, rename, or reassign live categories/products. Do not add unprepared whole-produce categories without owner approval.
5. Do not log secrets, full customer PII, or credit card data. No payment-provider secrets in frontend/repository.
6. Every change needs automated tests and documented validation. Avoid adding dependencies without a clear purpose.
7. Produce stays unavailable until owner-approved price, availability, delivery coverage, and launch approval.
8. Isolate this project on the existing VPS from TYFINO, Telegram Services and other apps. Never change other stacks automatically.
9. UI Arabic-first, right-to-left, accessible mobile-first; no invented shelf-life or unapproved food safety claims.
10. Consult the owner's master engineering-governance repository when accessible; this summary is not a replacement for that governing policy.
11. Maintain monotonic order state transitions and immutable order_events. Never mark a manual or external payment paid without verifiable confirmation; test_paid is not genuine payment.
12. Keep `LEAFREEF_ALLOW_CHECKOUT=0` for staging and do not enable production checkout without explicit owner approval.
13. Owner instruction (2026-11-03): verify the current step before proceeding to the next. Define its acceptance criteria, inspect the relevant implementation, run suitable checks, fix failures, and record PASS / FAIL / NOT_RUN with evidence and limitations. Do not treat skipped checks as passed or claim complete certainty from partial coverage. If a required check cannot run, hold the dependent phase and document the blocker. Continue authorized verification and fixes without routine confirmation requests.
14. Preparation modifiers are optional: only owner-authored, enabled preparation choices may be shown to customers; do not invent a mandatory default/base preparation modifier. The historical base package/weight is a separate technical model and its replacement needs a reviewed schema/compatibility plan. Existing order snapshots and reservations must remain intact.
