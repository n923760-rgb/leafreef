# Storefront 2.0 — engineering qualification checkpoint

Date: 2026-12-03 (Saudi Arabia).

## Verified baseline

Main at inspection: `a78e23fde4136ef1b20757c5901deaffbc0351a1`. PR #89 was merged. PR-head qualification runs 46995200131 and 46995199981 concluded success. The four qualification jobs (container-preview, browser-catalog, native-postgres, regression) concluded success. Regression log records 525 passed, 35 skipped, 3 warnings. Skips are not passes. Main-specific run 47025151212 was in progress and 47025151234 succeeded at inspection; do not treat PR evidence as production release authorization.

Changes #81–#89 cover CSS consolidation, authenticated admin transport, shared package model, repeated read reduction, security response headers, appearance integrity and published palette/reading browser acceptance. Browser qualification includes Chromium catalog layouts and WebKit iPhone checkout; full accessibility certification is not implied.

## Static inventory

All 20 JavaScript files in app/static were referenced by the three HTML entry points at inspected main. No file deleted on this evidence. This is not a complete dead-code analysis. Source hygiene scanner passed on the PR candidate. Existing dependency locks include 21 hashed runtime packages, test/dev and npm locks. GitHub vulnerability/secret/code scanning alert endpoints were unavailable to the inspecting connector; live vulnerability scan NOT RUN. Lock integrity is not a vulnerability audit.

## Candidate addition

Record bounded synthetic Chromium performance observations at 390 and 1280 CSS pixels in fresh contexts. The JSON is included in the existing synthetic browser evidence artifact. Collect LCP and layout-shift session-window maximum when supported, navigation timing and resource transfer totals. Unsupported values are null, INP is not measured. No live site access, no external services, no new dependencies. No performance claim until evidence exists; the measurements are not field data, do not prove LCP <= 2.5 s, CLS <= 0.1 or INP <= 200 ms at the 75th percentile.

## Release gates

- Exact main-head CI and evidence aggregation: required.
- External dependency vulnerability audit: outstanding.
- Full WCAG 2.2 AA audit and representative production performance: outstanding.
- Unused-code analysis beyond HTML entry points: outstanding.
- Current VPS image/schema, backup and independent restore, exact qualified image identity, rollback and owner authorization: outstanding. No deployment in this batch.

Do not modify existing product data, orders, payment or delivery configuration; do not bypass release governance. See release/README.md and deploy/QUALIFIED_IMAGE_TRANSPORT.md.
