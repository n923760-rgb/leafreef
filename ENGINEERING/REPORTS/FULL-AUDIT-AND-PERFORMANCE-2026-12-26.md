# Leaf Reef — full audit and performance pass — 2026-12-26

## Scope

Comprehensive review of the storefront after the standalone pages work
(search, category, product, offers, boxes, admin pages), fixing defects found
in routing, metadata, accessibility, styling and asset delivery. No production
data, payment configuration or customer data was touched.

## Defects fixed

- **Sitemap vs published pages** (`e46ce1c`, `app/main.py`): the sitemap listed
  products in hidden/archived categories and products without a saleable
  package, while `/product/<id>` returns 404 for them. The sitemap now mirrors
  the published-product predicate (enabled category, not archived, saleable
  package) and derives category URLs only from those products.
- **Hidden category route** (`e46ce1c`, `app/main.py`): `/category/<id>` served
  200 for disabled categories; it now returns 404 like the product page.
- **Hidden elements shown by CSS** (`e46ce1c`, `app/static/crate.css`): the
  hidden WhatsApp button on `/boxes` was visible because `.btnGhost` set
  `display:flex` over the `hidden` attribute. Added `[hidden]{display:none!important}`
  and bumped `crate.css` cache key.
- **Regex replacement in page titles/descriptions** (`e46ce1c`, `app/main.py`):
  category/product names containing backslash sequences could break `re.sub`;
  replacements now use callables, with a regression test.
- **Share links kept stale fragments** (`e46ce1c`, `app/static/shared-ui.js`):
  `storefrontLink()` now clears query and hash for `/product/` and `/category/`.
- **Media path confinement under restricted root access** (`dc29020`,
  `app/media_paths.py`): the root anchor now uses `O_PATH` (search permission
  only) while every component is still walked with `O_NOFOLLOW`; uploads work
  under the confined profile without weakening path checks.

## Performance

- **GZip text responses** (`73b91a9`, `app/main.py`): `GZipMiddleware` compresses
  CSS/JS/HTML (images and WOFF2 excluded by middleware defaults) while keeping
  security headers. Measured: `crate.css` 56.6 KB → 9.2 KB, `kitchen.css`
  44.7 KB → 8.4 KB, `shop.js` 45.2 KB → 13.9 KB, home HTML 24.2 KB → 6.9 KB.
- **Tajawal WOFF2** (`73b91a9`): both weights converted (60 KB → 20.8 KB each),
  `@font-face`/preload updated, and the missing `Tajawal` `@font-face` added to
  `crate.css` so the preloaded brand font is actually used on all storefront
  pages (verified `document.fonts.check('16px Tajawal')`).
- **Home transfer at 390px** (browser resource timing, cache disabled):
  445 KB → 124 KB (~72% less); load event 491 ms → 320 ms. Lighthouse was not
  available in this environment, so no Lighthouse score is claimed.

## Verification evidence

- Python: `691 passed, 107 skipped, 0 failed` (81 subtests passed), including
  the media upload/banner/appearance suites that previously failed only under
  the confined root-access profile.
- Node: `281 passed, 0 failed`.
- Live browser at 390 and 1280 widths across `/`, `/search?q=ثوم`, `/offers`,
  `/boxes`, `/about`, `/product/<id>`, `/category/<id>`, `/boxes/<id>`:
  no horizontal overflow, no visible `[hidden]` elements, no unlabeled visible
  controls, all sitemap URLs (21) return 200 and are indexable.
- End-to-end cart check: adding a product from the standalone product page
  updates `localStorage` and renders in the main cart with the correct count
  and price.
- Internal link crawl from 12 entry pages: 45 assets/links, 0 broken.

## Repository hygiene

- `.gitignore` now covers `.worktrees/` and `ENGINEERING/PROTOTYPES/`; working
  tree is clean at `dc29020`.

## Lighthouse verification (13.9.1, local Chromium, simulated throttling)

Tool installed at `~/.hermes/tools/lighthouse` with wrapper `~/.local/bin/lighthouse`.

- Home (mobile): performance 99–100, accessibility 100, best-practices 100,
  SEO 100; LCP 1.8 s, CLS 0, TBT 20–100 ms.
- Home (desktop): performance 100, accessibility 100, best-practices 100,
  SEO 100; LCP 0.5 s, CLS 0, TBT 0 ms.
- Offers, category, product, boxes (mobile): all 100 / 100 / 100 / 100
  after reserving the loading viewport and reordering the boxes info strip.
- Search page: performance 88–99, accessibility 100, best-practices 100,
  SEO 66; SEO is intentionally capped because `/search` is `noindex`.

Lighthouse-driven fixes: long cache for non-HTML `/static/` assets (7 days),
`-96.webp` category/box thumbnails, image width/height attributes, card
headings changed from `h3` to `h2` under the page `h1`, `role="button"` on
disabled WhatsApp inquiry anchors, accessible name aligned for the cart
button, server-rendered announcement bar (removes the 44px desktop CLS), and
reserved loading height on category/product/offers pages.

## Outstanding

- `/search` keeps `noindex` by design, so its Lighthouse SEO score stays at 66.
- Desktop visual review of `/`, `/search`, `/category`, `/product`, `/offers`
  and `/boxes` at 1280px was completed: no overflow, clipping, overlap or
  missing-image defects. Offer card price rows were aligned to the card
  bottom with flex layout; boxes without an uploaded image use the letter
  placeholder.
