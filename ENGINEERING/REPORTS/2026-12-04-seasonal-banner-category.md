# Seasonal banner category destination

The admin can point a banner’s shopping button to all products or an existing category. The storefront uses the selected category if its public catalog has products in it. When that category loses all visible products or becomes hidden, the button opens the general catalog. A saved destination also survives requests from earlier editors that omit the destination field.

## Verification

- PASS: 189 JavaScript tests and repository hygiene.
- PASS: 12 banner API tests, including embedded PostgreSQL coverage.
- The Chromium banner journey covers selecting a destination, empty-category fallback, keyboard navigation and focus, and stale category links.
