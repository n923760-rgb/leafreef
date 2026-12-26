# Hero fallback when no approved product photo

Date: 2026-12-26
Base: `67c3f60` (`origin/main`).

## Change

- `app/static/landing.js`: when the storefront has no owner hero image and no
  product with an approved image, render the existing
  `/static/assets/pepper-400.webp` as a decorative hero image instead of an
  empty hero media slot. The image is `alt=""` and `aria-hidden="true"` because
  it carries no product claim.
- `app/static/index.html`: bump `landing.js` cache-busting version.
- `tests/landing_ui.test.cjs`: cover the fallback for empty stores and stores
  with products that have no image. Explicit `hero_photo_mode: 'none'` still
  hides the hero image.

## Verification

- Node: 276 passed, 0 failed (`node --test tests/*.test.cjs`).
- Python: 599 passed, 112 skipped; 58 media-upload tests fail locally with
  `OSError` saving WebP on this host. The same failure reproduces on clean
  `origin/main` (`67c3f60`) without this change, so it is a local host media
  limitation, not a regression from this diff.
- Mobile visual check at 390 px: pepper image renders inside the hero circle;
  RTL layout and the step cards remain intact.
