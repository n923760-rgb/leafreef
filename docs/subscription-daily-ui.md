# Daily subscription preparation — mobile owner UI

The existing collapsed subscriber/contracts administration section now contains
a collapsed daily preparation and delivery report. No extra top-level tab or
new customer-facing control is introduced. The report only reads the existing
authenticated, default-off daily-operations endpoint when explicitly opened,
refreshed or changed to another date. Closing the section invalidates pending
responses. The server supplies the default Saudi date.

Metrics distinguish scheduled, preparing, delivering and overdue shipments.
The report displays saved package labels, modifiers, quantity and combined
weight/unit. Groups and deliveries are paginated locally in pages of 25 and
the complete preparation report can be copied without delivery IDs, customer
names, phone numbers or addresses. Unresolved snapshots hide all preparation
totals and prevent copying, and invalid or failed responses never leave previous
totals visible. All rendered labels use DOM text nodes.

This slice is read-only. Changing delivery status, private destination lookup,
inventory deduction, payment and cancellation policy remain separate. No schema
installation, checkout enablement or deployment.

Qualification: 5 new JS unit tests and 4 prior contract UI tests PASS; syntax
PASS. Chromium fixture for 320/390px with repository CSS is prepared. Local
Chromium executable unavailable (system wrapper has no binary and Playwright
cache has no browser), so browser execution and full CI are pending. The fixture
uses synthetic endpoint responses, not full live integration.
