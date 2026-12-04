# Seasonal banner visibility status

The admin list displays the banner’s current state when loaded, refreshed, or saved. The API derives it in Riyadh time using the same rules as the public catalog. Hidden and incomplete banners are hidden, starts are inclusive, and ends are exclusive. The computed state is absent from public responses and persisted documents, so time-based transitions do not invalidate editing revisions.

## Validation

- 189 JavaScript tests and repository hygiene passed.
- The banner API suite checks state and catalog agreement at both schedule boundaries and unchanged revisions when only time advances.
- The Chromium banner journey checks visible, scheduled, ended and hidden labels.
