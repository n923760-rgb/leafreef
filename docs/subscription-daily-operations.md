# Daily subscription preparation queue (read-only)

Owner-only GET /api/admin/subscription-contracts/daily-operations?day=YYYY-MM-DD
uses the existing default-off subscription administration read gate and schema
readiness check. The default date is today in Asia/Riyadh.

The queue includes all open deliveries due on or before the selected date.
Completed, canceled and future deliveries are excluded. Counts distinguish
scheduled, preparing and delivering. Preparation quantities combine scheduled
and preparing snapshots only, grouping by exact saved product/variant/modifier,
labels, package weight and unit; a changed historical snapshot stays separate.
Quantities are package counts, total_weight is measured in the saved unit.
These are planned quantities, not actual stock reservations or financial totals.

No customer name, phone, address, payment, live product lookup or mutation.
The response includes opaque scoped IDs for future owner workflow actions.
An inactive contract with open deliveries or an incomplete/malformed preparation
snapshot marks the delivery for review and withholds ALL preparation totals.
A workload exceeding 1,000 open deliveries fails without a partial report.
Legacy snapshots are not guessed or repaired automatically.

No schema changes, write endpoint, UI, auto-fulfilment, checkout or deployment.
Local verification: 7 queue unit tests, 1 owner API test, 16 related regression
tests and Python compilation PASS. Opt-in disposable PostgreSQL 17 integration
and full CI pending. Native test verifies queue totals before and after an
explicit delivery transition and rollback of the isolated fixture.
