# Owner-assisted enrollment UI (LR-V2-02G)

The nested Arabic enrollment form is lazy-loaded and hidden unless the independent enrollment availability check succeeds and the parent subscription-read section is available. It uses the published enabled offer document, eligible choice identities and enabled cities. The server calculates and signs the exact agreement. The owner reviews the displayed start date, price, per-delivery fee, cycle total and every delivery menu and explicitly confirms the customer's agreement. The only write is creation of a pending contract through the existing CSRF-protected owner endpoint; this does not activate, schedule, charge or reserve anything.

Editing any input invalidates the quote. Explicit first-attempt 409/422 requires a new quote. An uncertain outcome freezes the exact request and quote token in memory; retry uses the same idempotency key, even after a later error. Do not close/reload the page during uncertainty. If the page was lost, reconcile the existing contract with the owner before starting a new enrollment. Nothing is persisted in browser storage, and raw server errors are not displayed. A successful response clears personal data and refreshes the pending-contract list.

## Qualification

- `node --test tests/subscription_enrollment_admin.test.cjs`: 5 focused tests passed locally, exercising hidden gate, safe server quote, preparation, invalidation, confirmation, exact replay, stale failure, duplicate click and markup.
- `node --check app/static/subscription-enrollment-admin.js`: passed.
- Static HTML ID and nested-form checks: passed.
- `node scripts/qa_subscription_enrollment_ui.cjs`: optional real Chromium fixture on a 360px viewport using the actual HTML and synthetic API responses (no live writes). Local browser binaries were unavailable; execute with installed Playwright/Chromium, or set LEAFREEF_CHROMIUM to a real Chromium executable. This does not qualify live API integration or production activation.
- Full CI and enabled browser acceptance pending. No production changes or database migration.
