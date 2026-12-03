# Subscription fixed contents phase 2A

Owner-configured product, package, preparation, quantity per delivery. Reuses existing resolver; hidden on invalid components; stock is not reserved and temporary sellout does not promise future availability. Legacy text-only offers compatible. Plan period price remains explicit. No schema, order, payment or production changes. Existing SQLite/native and browser scenarios extended. Full CI pending; flexible selections and rotating menus deferred.

## Qualification follow-up

The first PR head, `9b0a7b5`, failed during application import because duplicated text interrupted the subscription field patterns. The fix restores one set of models and shares the public category-filtered product list between the catalog and the offers. The lifecycle now covers an explicitly configured package, a compatible preparation choice, a temporarily sold-out package, and hiding the offer when its preparation choice is disabled.

- PASS on the corrected source for repository hygiene and 190 JavaScript tests.
- PASS in SQLite and embedded PostgreSQL for the subscription lifecycle, including unchanged stock and zero reservations.
- PASS in Chromium for the subscription editor and storefront at 320, 390, and 1280 pixels, including the WhatsApp inquiry link and the disabled state.
- GitHub Actions will qualify standalone PostgreSQL, the Compose preview, and the browser flows on the corrected PR head.
