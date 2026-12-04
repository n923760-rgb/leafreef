# Seasonal banners and quick inventory

Banner schedules are optional and use Riyadh local time. The start is inclusive and the end is exclusive. The catalog calculates visibility when requested, and the browser displays the result when the catalog loads or refreshes. Published banners without dates retain their existing behavior. Clearing scheduled fields restores that behavior. The existing banner document, revision checks, ordering, and upload flow remain in use.

The product list exposes current quantities for tracked packages. The quick save sends the existing options revision, so a concurrent stock reservation or edit invalidates a stale quantity. Updating stock alone omits price and availability from the request. Package configuration and inventory tracking remain in the full editor.

The repository root `DESIGN.md` records the project’s existing visual language and patterns for extending the storefront and admin UI.

## Validation

- PASS: 189 JavaScript tests and repository hygiene checks.
- PASS: 20 focused API tests, including the banner lifecycle on the embedded PostgreSQL test engine, timing boundaries, and compatibility with date-free updates.
- Browser coverage exercises scheduling and clearing a campaign, and editing inventory from the admin product list before reopening the full editor.
