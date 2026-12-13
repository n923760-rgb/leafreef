# Leaf Reef benchmark — 11 live storefronts

Date: 2026-12-13
Method: direct browser visits with synthetic/no account access, desktop screenshots and
390px mobile screenshots where the site rendered. Screenshots and page text are kept
outside the application repository at
`/home/hermes/engineering/research/leafreef-benchmark/`; no customer data, login,
checkout or production interaction was performed.

## Coverage

| Store | Market | URL | Evidence |
|---|---|---|---|
| Misfits Market | US organic/produce box | https://www.misfitsmarket.com/ | `misfits-desktop.png`, `misfits-390.png` |
| Ocado | UK online grocery | https://www.ocado.com/ | `ocado-desktop.png`, `ocado-390.png` |
| Tmatem | Saudi fresh produce | https://tmatem.sa/ar | `tmatem-desktop.png`, `tmatem-390.png` |
| Hasseal | Saudi fruit/vegetables | https://hasseal.com/ | `hasseal-desktop.png`, `hasseal-390.png` |
| Akhdarna (Salla) | Saudi fresh produce | https://salla.sa/akhdrna-akhdarna | `salla_akhdrna-desktop.png`, `salla_akhdrna-390.png` |
| Nghaimshi (Salla) | Saudi grocery | https://salla.sa/alngyemshye-llkhdar-walfwakh | `salla_nghaimshi-desktop.png`, `salla_nghaimshi-390.png` |
| Ethq Al-Jazirah | Saudi Riyadh produce | https://ethqaljazirah.com/ | `ethqaljazirah-desktop.png` |
| Grove | Saudi farm-direct app | https://grove.sa/en/ | `grove-desktop.png`, `grove-390.png` |
| Ninja | Saudi quick commerce | https://ananinja.com/sa/en | `ananinja-desktop.png`, `ananinja-390.png` |
| Thrive Market | US membership grocery | https://thrivemarket.com/ | `thrivemarket-desktop.png` |
| Good Eggs | US local/seasonal grocery | https://www.goodeggs.com/ | `goodeggs-desktop.png` |

Attempted but blocked by bot protection, service error or capture timeout:
FreshDirect, Farm Fresh To You, Riverford, HelloFresh, Carrefour KSA, Freshvery,
Imperfect Foods, Salla Fisheraton. These are recorded as blocked, not as findings.

## What the strong stores do

### Homepage
- **Misfits** leads with a differentiated promise (“sourced for flavor, not
  appearances”), press proof and a single start action, then explains the box.
- **Good Eggs** frames the season and occasion, with a personalization prompt and
  meal solutions rather than a generic product grid.
- **Grove** makes the farm-direct, no-storage, 24-hour promise concrete, but its
  first screen is an app-download page with no browseable assortment.
- **Tmatem** starts with a seasonal carousel and savings boxes; the brand is
  present but the first screen lacks a clear delivery/trust strip.
- **Thrive** uses a savings proof and membership value proposition; it sells the
  economic reason to join before showing products.
- **Ocado** is utility-first: search, delivery location, slots, promotions and
  department navigation are visible immediately.

### Categories and product cards
- **Nghaimshi** has the clearest category grid: image tile, label, offers entry,
  then products. The home page is category-first and works on mobile.
- **Tmatem** uses horizontal product carousels with image, name and price, but
  weight/package is missing from the card and clipped cards make position unclear.
- **Hasseal** shows discount badges and price-per-kilo, but the card is visually
  busy and ratings are empty (“0 out of 5”), weakening proof.
- **Ocado** shows price, unit price, pack size, availability and promotions tightly;
  it is dense but efficient for repeat grocery shopping.
- **Ninja** is quick-commerce oriented: location first, search/category grid, cart,
  offers; speed and availability outrank editorial storytelling.

### Weight, preparation and options
- Tmatem shows a unit clue (“حبة”) but not a complete weight/package selector on
  the card.
- Hasseal sells by kilo and shows old/new price; this is useful but the unit is
  repeated in the name and metadata.
- Grove sells curated boxes and packages, but assortment/preparation is behind the
  app.
- None of the observed Saudi stores gives Leaf Reef’s combination of package
  weight, explicit preparation choice and a clear per-choice price on one card.
  This is a real differentiation opportunity, not a reason to copy a carousel.

### Offers, boxes and subscriptions
- Tmatem and Nghaimshi foreground “boxes/baskets” and offers as a discovery entry.
- Misfits/Farm Fresh/Riverford-style box subscriptions explain contents and cadence;
  Grove explains farm sourcing and delivery timing.
- Thrive sells membership savings; Good Eggs sells local/seasonal trust.
- The best pattern for Leaf Reef is a **box builder with visible contents and
  cadence**, not a generic discount grid.

### Search, filters, cart and repeat order
- Ocado and Ninja put search/location/cart in the first interaction layer.
- Tmatem uses bottom navigation on mobile; Nghaimshi uses a category grid; Grove
  and Thrive use a single strong conversion path.
- No observed store makes repeat order safer than Leaf Reef’s new explicit
  revalidation dialog. Reusing a previous order without current stock/price checks
  is a common hidden failure mode.

### Delivery, freshness and mobile
- Grove is strongest at freshness storytelling (daily harvest, no storage, 24h),
  but weakest at browse-first commerce.
- Ethq Al-Jazirah uses farm-to-table narrative and branch information; it builds
  trust for a local Riyadh business.
- Ocado is strongest at delivery-slot/minimum information; Tmatem is strongest at
  localized seasonal merchandising.
- Mobile patterns that consistently work: sticky bottom navigation, large primary
  add actions, visible location, compact product rows, and a persistent cart.
- Common mobile defects: clipped hero cards, tiny metadata, duplicate cart entry
  points, QR/contact overlays blocking content, and app-download walls.

## Leaf Reef comparison

Current Leaf Reef is cleaner and more coherent than most observed Saudi stores,
and it already has explicit package/preparation options, auditable inventory and
a revalidated repeat order. Its remaining gaps are:

1. Discovery is still category/product-first, without a strong “what do I cook
   this week?” or “build a box” entry.
2. The homepage cannot be composed from admin-managed sections with ordering,
   publishing and rollback.
3. Preparation choices have no independent trackable stock or capacity.
4. Delivery scheduling/cut-off and payment/notification controls are incomplete
   as owner-facing settings.
5. The visual system is calm but can feel sparse; it needs a stronger factual
   freshness/local proof layer and more deliberate product photography.

## What not to copy

- App-download walls (Grove).
- Empty ratings or invented urgency.
- QR/contact stickers over shopping content.
- Dense promotion tabs without a clear primary journey (Ocado is efficient for
  groceries, but Leaf Reef serves a smaller curated catalog).
- Generic discount grids that hide what is actually inside a box.
