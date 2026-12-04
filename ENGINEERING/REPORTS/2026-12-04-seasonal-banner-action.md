# Optional seasonal banner action

The banner editor accepts an optional Arabic button label up to 40 characters and previews it alongside the image and text. Published buttons lead to the existing catalog anchor. Empty labels hide the button. Clients that omit the field preserve the saved label. Existing banner schedules and visibility rules also apply to the button.

## Validation

- 189 JavaScript tests and repository hygiene checks passed.
- 11 banner API tests passed with SQLite and embedded PostgreSQL coverage.
- The Chromium banner suite checks the editor preview, keyboard navigation to the catalog, removing the button, and layout at 320, 390, 768 and 1280 CSS pixels.
