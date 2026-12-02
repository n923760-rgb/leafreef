# Storefront 2.0 — Preparation journey

Baseline: `e235bb8d7754f147a4353538e192ad77be85e1fe`.

Scope: add an optional, owner-controlled preparation journey above the catalog. The section starts hidden; no operational or food-safety claim is prefilled. The owner can edit the title and up to four steps, and hide the section without losing its content. Existing config storage is reused; no schema migration, seed changes, checkout changes, or production actions.

Acceptance: authenticated writes, bounded input, legacy settings preserve values, hidden when disabled or empty, escaped owner text, responsive RTL layout. Regression and browser qualification required before merge. Local execution not performed in this API-only change; CI is the validation gate. No deployment authorized by this branch.
