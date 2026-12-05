# LR-V2-02D — Subscription administration read model

The first slice provides server-side, read-only queries for an eventual authenticated owner dashboard. It does not register HTTP routes or enable subscription functionality in production.

- Contract list: stable ID keyset pagination (1–100 rows), optional exact customer and status filters; saved plan name, cadence and agreed cycle price (legacy or versioned terms).
- Financial fields are integer halalas from persisted cycles and verified collection rows, not forecast revenue. No scheduled cycles means zero scheduled amount, not a paid agreement. Canceled contracts retain existing balances; no debt forgiveness is inferred.
- Payments are aggregated separately from deliveries, and overcollection in any cycle fails closed instead of netting against another cycle.
- Earliest open delivery intentionally includes overdue deliveries; it does not imply the contract can be fulfilled.
- Cycle pages show saved financial totals and counts; delivery reads are scoped to contract plus cycle and omit addresses. Owner-only contract summaries include name, not phone or raw document blobs. No public/customer endpoint.
- Callers must use a trusted connection, application schema and authenticated owner authorization. Before HTTP/UI integration, add readiness gates for the optional schema, prevent leakage via cache/logs, and test authorization. No automatic DDL, mutations, collections, activation or fulfillment in this slice.

Validation: five portable tests passed on SQLite using repository modules and a placeholder adapter; they cover read-only operations, legacy/versioned terms, payment aggregation, terminal balances, missing records, pagination, validation, cross-contract delivery scope, omission of phone/address, and malformed snapshots. Python compilation passed. Native isolated PostgreSQL 17 test is prepared but NOT_RUN in the local environment; full repository CI and native acceptance are required before merge.
