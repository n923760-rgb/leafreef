# LR-V2-02M — Owner delivery operations API

The new owner-authenticated endpoints are default-off, requiring PostgreSQL,
subscription admin read and write gates, and
LEAFREEF_ALLOW_SUBSCRIPTION_DELIVERY_OPERATIONS=1. Existing schema and
column/event privileges are checked without performing writes. The main
application's existing admin CSRF middleware applies to the mutation.

* GET /api/admin/subscription-deliveries/availability
* GET /api/admin/subscription-deliveries/{contract_id}/{cycle_id}/{delivery_id}
* POST /api/admin/subscription-deliveries/{contract_id}/{cycle_id}/{delivery_id}

The scoped GET exposes only the selected delivery's date, status, next allowed
state, current saved customer name/phone and immutable delivery destination,
with no-store caching. This private view is deliberately separate from the
daily preparation report and must never be included in its copy/export.
The POST requires exact expected/target states and literal true confirmation.
The shared contract transaction lock protects validation and transition.
Missing/mismatched scope, malformed destination/contact, invalid kitchen
snapshot, stale state or inactive contract fail closed. An identical retry of
a recorded transition succeeds without duplicate events. No automatic actions,
payment or stock changes, cancellation, refunds or date-policy changes.

Qualification: 5 portable API tests and Python compilation PASS; isolated
PostgreSQL 17 acceptance and full CI pending. Existing 214 JS tests and
mobile daily preparation fixture passed on the preceding merged change
(owner-reported). No schema change, UI mutation control, or deployment.
