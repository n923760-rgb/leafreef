# LR3-06 — repeat-order revalidation

Date: 2026-12-13
Base: `4c2a67f9da01d8cfefb14f2ef938d3042ce245fc`
Scope: explicit repeat-order path from the existing order-tracking page. No checkout,
pricing, payment, order-state, inventory, subscription or production mutation.

## Product rule

A previous order is a convenience reference, not a price or availability promise.
The repeat flow always fetches the current catalog, recomputes the selected package
price, checks current stock and asks for explicit confirmation before replacing or
filling the basket. The old order remains an immutable record.

## Change

- Order tracking shows "إعادة الطلب" only when the order has items and is not
  canceled; the button carries the existing order reference and token.
- The storefront opens a confirmation dialog and shows the current package, quantity,
  and current server-catalog price for each reusable line.
- Missing, disabled, sold-out, or reduced-stock lines are called out; unavailable
  lines are not silently added. Stock is allocated cumulatively across all
  preparation choices of the same package, so two lines cannot each claim the full
  balance. If an old quantity exceeds current stock, only the currently available
  quantity is offered.
- Confirming replaces the current basket only after the dialog; canceling leaves the
  basket and the URL untouched. No automatic charge, renewal, or checkout occurs.
- The query parameters are removed after confirmation/cancellation.

## Evidence

```text
pytest -q
654 passed, 112 skipped, 3 warnings, 81 subtests passed

node --test tests/*.test.cjs
275 passed, 0 failed

scripts/check_catalog_browser.py
all PASS, including a real browser repeat-order dialog, current catalog mapping,
explicit confirmation, basket count, and the existing 320/390/768/1280 journeys.
```

## Limits / next slices

- Repeat is intentionally a basket reconstruction, not a new order. Delivery fee,
  minimum order and availability are re-evaluated in the normal checkout flow.
- The tracking test uses a synthetic order response; real checkout/order creation is
  covered by the existing Python and browser suites.
- No production deployment, payment activation, catalog change or gate change.

## Rollback

Revert the status-page action, storefront repeat dialog and browser assertion. No
schema or stored order data is changed.
