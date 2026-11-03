# Engineering Instructions for Leaf reef

1. Never deploy to production, enable live payment keys, enable checkout, alter DNS, or modify VPS without the owner's explicit authorization.
2. Treat this repository and current data schema as source of truth. Maintain backward-compatible SQLite migrations or document manual migrations with tested backups.
3. All money amounts are integer halalas. Server recomputes all checkout totals and payment states, never accept amounts from browsers.
4. Preserve the original eight categories; the owner authorized additional custom categories. one default weight per product, customer picks package count. Do not introduce whole unprepared produce categories without decision.
5. Do not log secrets, full customer PII, or credit card data. No payment-provider secrets in frontend/repository.
6. Every change needs automated tests and documented validation. Avoid adding dependencies without a clear purpose.
7. Produce stays unavailable until owner-approved price, availability, delivery coverage, and launch approval.
8. Isolate this project on the existing VPS from TYFINO, Telegram Services and other apps. Never change other stacks automatically.
9. UI Arabic-first, right-to-left, accessible mobile-first; no invented shelf-life or unapproved food safety claims.
10. Consult the owner's master engineering-governance repository when accessible; this summary is not a replacement for that governing policy.
11. Maintain monotonic order state transitions and immutable order_events. Never mark a manual or external payment paid without verifiable confirmation; test_paid is not genuine payment.
12. Keep `LEAFREEF_ALLOW_CHECKOUT=0` for staging and do not enable production checkout without explicit owner approval.
13. Owner instruction (2026-11-03): verify the current step before proceeding to the next. Define its acceptance criteria, inspect the relevant implementation, run suitable checks, fix failures, and record PASS / FAIL / NOT_RUN with evidence and limitations. Do not treat skipped checks as passed or claim complete certainty from partial coverage. If a required check cannot run, hold the dependent phase and document the blocker. Continue authorized verification and fixes without routine confirmation requests.
