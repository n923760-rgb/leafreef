# Leaf Reef Modern 4.0 — three interactive concepts

Date: 2026-12-13
Status: design review only; no production code or data changed.
Preview: https://minneapolis-ten-shanghai-michelle.trycloudflare.com/
Local fixtures: `ENGINEERING/PROTOTYPES/modern4/`
Preview implementation: a static, noindex-only copy served from a temporary
Cloudflare tunnel. It has no backend, no secrets, no customer data and cannot create
orders.

## Why these three directions

The previous benchmark found four recurring patterns: editorial food-story pages,
product-first minimal storefronts, dense quick-commerce grids, and control-room admin
consoles. Rather than copy any one, the three concepts take different positions on
the same Leaf Reef job: **make prepared produce understandable and fast to buy**, while
keeping owner control visible.

## Concept 01 — Editorial Commerce

Files: `concept-01-editorial.html`
Screenshots: `research/leafreef-benchmark/modern4/concept-01-editorial-{mobile,desktop}.png`
Admin: `concept-01-editorial-admin-{mobile,desktop}.png`

- Asymmetric magazine grid, warm paper, dark olive, oversized Arabic headline.
- Product image has an immediate price/choose-pack overlay; six editorial cards follow.
- Weekly box becomes a story block, not a generic discount card.
- Admin is an “editorial room”: overview, catalog, orders, homepage draft, settings.

Best for: premium brand perception, storytelling, large photography.
Risk: hero can dominate mobile if copy grows; owner must keep copy short.

## Concept 02 — Fresh Minimal

Files: `concept-02-minimal.html`
Screenshots: `research/leafreef-benchmark/modern4/concept-02-minimal-{mobile,desktop}.png`
Admin: `concept-02-minimal-admin-{mobile,desktop}.png`

- Near-white canvas, thin rules, one strong headline, a single product with visible
  name, weight, price and add action above the fold.
- Search is a first-class, underlined field; categories are compact pills.
- Admin starts with three attention tasks, then a live preview; no dashboard noise.

Best for: clarity, speed, first-time shoppers, mobile.
Risk: can feel too quiet for a weekly produce brand if imagery and copy are weak.

## Concept 03 — Market Studio

Files: `concept-03-market.html`
Screenshots: `research/leafreef-benchmark/modern4/concept-03-market-{mobile,desktop}.png`
Admin: `concept-03-market-admin-{mobile,desktop}.png`

- Dark forest header, bento blocks, lime accent, large product photography, basket
  always close.
- Product grid, weekly box and proof are composed as one modular market surface.
- Admin is a dark control room with task metrics, orders, catalog and page publishing.

Best for: distinctive modern identity, operational feel, desktop merchandising.
Risk: the bold composition needs disciplined content; it can become crowded if all
modules are shown at once.

## Interaction coverage (all three)

- Category filtering and live Arabic search.
- Product sheet with weight, preparation choice, quantity and calculated total.
- Cart drawer with quantity changes, removal, persisted cart and count.
- Two-step checkout preview with explicit “no real order” notice and success state.
- Store/admin switch via `?admin=1`, admin tabs and publish-state feedback.
- Keyboard Escape closes overlays; 44px primary controls; RTL and no horizontal
  overflow at 390 and 1440.
- Playwright check: all three concepts and the index passed at 390×844 and 1440×1000,
  with no page errors.

## Lighthouse (local static preview)

| Surface | Performance | Accessibility | Best practices |
|---|---:|---:|---:|
| Concept 01 Editorial | 88 | 94 | 96 |
| Concept 02 Minimal | 89 | 94 | 100 |
| Concept 03 Market Studio | 90 | 95 | 96 |
| Gallery index | 99 | 100 | 100 |

Remaining known audits: a few low-contrast secondary labels, redundant alt text on
decorative product images, and small display labels in editorial/market. These are
prototype-level issues to resolve in the chosen direction, not production scores.

## Recommendation

**Start with Concept 02 — Fresh Minimal**, and fold in Concept 01’s photographic
hero and Concept 03’s task-oriented admin language. Minimal best matches the success
criterion: a calm, modern, uncluttered experience where the product, weight,
preparation and price are immediately understandable. Editorial is the strongest
brand expression; Market Studio is the strongest control-room character. Keeping
Minimal as the primary surface avoids a heavy hero and preserves the existing
product/cart investment.

Owner decision requested: choose **01**, **02**, **03**, or **02 + editorial hero**.

## Security and limits

- The preview is read-only static HTML; no API, auth, order, payment or production
  data is connected.
- `noindex,nofollow` is set on every preview page.
- The temporary tunnel has no uptime guarantee and exposes only the prototype folder.
- No production data, payments, catalog data or Hermes V5 infrastructure was changed.
