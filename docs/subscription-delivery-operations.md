# LR-V2-02J — delivery operations, persistence slice

The service advances one explicitly confirmed delivery: scheduled → preparing
→ delivering → delivered. No automatic transitions, early/late date policy,
stock reservations, payment collection, refund, cancellation, or customer
notification is introduced. Existing dates, contents, addresses, terms, cycle
prices, and payment records remain untouched.

The owner-facing API and daily queue are not exposed by this slice. A caller
must enforce owner authorization, feature gates and transaction ownership.
The service coordinates with activation, renewal and status management using
their contract advisory transaction lock. It checks the contract/cycle/delivery
scope, active contract state, allowed transition and expected status. Each
successful change appends an immutable event containing the delivery identifier
and transition, without customer details. An exact retry at the resulting
status only succeeds if the original event exists; later stale actions fail.
The existing schema and grants suffice; no schema or production change is
authorized.

Qualification: five local mock-based unit tests PASS; Python compilation PASS.
The expanded disposable PostgreSQL 17 lifecycle regression covers concurrent
retry, stale and out-of-scope refusal, pause blocking, rollback, event count,
immutable delivery snapshots, cycle prices and payments. Native execution,
full CI, and production release qualification are pending. No deployment.
