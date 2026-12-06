# LR-V2-02N — owner shipment workflow

Daily report remains read-only and does not contain customer contact data.
The optional shipment action appears only after delivery API readiness and
only for scoped rows not flagged for review. A separate accessible dialog
fetches one shipment's private details on demand, shows the saved destination,
and offers only the server-reported next allowed action. A stale or mismatched
response cannot trigger a write.

Each action requires explicit confirmation, sends expected/target/confirmed to
the scoped API, suppresses concurrent clicks, and reloads the report after
success or uncertain outcome. There is no automatic mutation retry. Closing,
changing date, reloading, or leaving the page removes private details and
invalidates pending reads; the kitchen copy remains free of customer data.
No storage, stock deduction, payment, cancellation, schema or deployment
changes.

Local acceptance: 6 new JS tests and 5 daily report regression tests PASS;
JS syntax PASS. Mobile Chromium fixture covers 320/390px, explicit confirm
and cancel, full shipment progression, text-only rendering, private data
cleanup, refreshed kitchen quantities. Browser execution and full CI pending
(local executable unavailable). Fixtures use synthetic responses; this is not
full live integration.
