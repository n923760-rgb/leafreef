# Leaf reef design

Leaf reef is a mobile-first Arabic storefront for prepared vegetables and fruit. The interface uses RTL document flow. Keep product discovery in the first screen at narrow widths. Place evergreen preparation information below the catalog and use the existing settings controls for campaigns, subscriptions, and prices.

## Current direction: Calm Commerce, mobile-first (2026-12-30, supersedes Integrated Editorial Photography)

Owner asked for radical simplification: an easier, smoother shopping flow over
editorial composition. What changed and why:

- **Product in the first screen, measured.** The hero is now a compact greeting
  strip (title, one line, shop/boxes actions, small photo). No trust strip,
  category cards or idea chips before the catalog: search, category chips and
  the delivery-fee/minimum strip sit directly under the hero, then products.
  Verified at 390×844: first add-to-cart button ends at ~752px, above the
  bottom navigation; at 1280×800 it ends at ~778px.
- **One navigation everywhere.** Bottom tabs on mobile for every customer page:
  الرئيسية / الأقسام / البوكسات / السلة (boxes replace offers, matching the
  owner's boxes/subscriptions focus). One search box, one cart entry; the
  floating WhatsApp pill stays fixed above the bottom navigation on mobile
  (and shifts above the basket bar when visible) so it remains stable without
  hiding while scrolling.
- **Delivery facts early.** Fees per city and the order minimum render under
  the category chips, not only inside the cart (review M13).
- **Boxes get a calm card** after the product grid and a bottom-nav tab,
  without prices or pressure copy; the boxes page leads with the builder and
  moves the info tiles below it.
- **Checkout errors next to the field** in gentle Arabic with
  `aria-invalid`, instead of a browser bubble alone. Two steps stay:
  basket (city, coupon, totals) then contact + payment method.
- **Slim storefront CSS.** Customer pages load `app/static/storefront.css`
  (~49KB, 5 `!important`) instead of the legacy layered `design-system.css`,
  replaced by a separate `admin.css` after pruning storefront-only rules
  (review H10). Design prototypes were removed from the repository and
  archived outside it; `/static/prototypes/*` returns 404 (M14).
- Identity kept: green `#294936`, warm cream, Tajawal, RTL, ≥44px primary
  targets, visible focus, `prefers-reduced-motion`, olive palette and large
  reading size still honored via CSS variables.

## Previous direction: Integrated Editorial Photography (approved 2026-12-27)

The active visual direction for the storefront is **Integrated Editorial
Photography** with the main brand green `#294936` kept as the dominant color.
Photography leads the composition: hero and product imagery are presented as
editorial photo panels with real, uncluttered food photography rather than
decorative circles or catalog cutouts on plain tiles. Warm cream/paper
surfaces, a restrained warm accent used sparingly, Tajawal display hierarchy,
generous whitespace, and calm motion support the image.

Rules:
- At narrow widths (≤920px) the home hero is compact: title, primary CTA and
  product photo share the first screen, and the first row of products with
  prices is visible before the fixed bottom navigation.
- Show product discovery and prices in the first screen; never place evergreen
  steps or idea blocks between the hero and the catalog.
- Keep one search entry and one cart entry on mobile (the unified bottom
  navigation); hide duplicate header search/cart controls at ≤920px.
- Home footer uses the same forest-green footer language and copyright line as
  inner pages (`© ٢٠٢٦ ليف ريف · الأسعار بالريال السعودي`).
- Product option cards always show the package weight and price; unlabelled
  "no preparation" copy becomes «بدون تقطيع إضافي» for pre-cut products.
- On mobile product pages a sticky add-to-cart bar appears only after the main
  add-to-cart button scrolls out of view; it uses the primary green fill.
- When a product has no photo, render an art-directed fallback tile (soft
  green-to-cream gradient) instead of a raw white tile; prefer uploading a
  photo for every product.
- Empty commercial pages must stay honest: keep the boxes CTA as the entry to
  the boxes page, but give empty offers/boxes states a working WhatsApp
  follow-up link so the page never ends in a dead end.
- Cart/search/hero controls must remain functional; motion respects
  `prefers-reduced-motion`.

## Visual tokens

| Role | Value |
| --- | --- |
| Main brand green | `#294936` |
| Supporting green | `#82A477` |
| Pale green section | `#E8EFE3` |
| Warm page background | `#FAFAF7` |
| Surface | `#FFFFFF` |
| Primary text | `#252D27` |
| Supporting text | `#647067` |
| Default font | Tajawal |

The existing CSS is the implementation reference for palette variants. Check text and button contrast in each supported palette.

## Components

- **Product card.** Give the image, name, price and main action clear positions. Show package and preparation choices where the customer needs to select them.
- **Campaign banner.** Use a clear photo and a short headline. Give one campaign visual priority and schedule its visibility from the admin when needed.
- **Admin settings.** Put frequent tasks up front. Use named disclosure sections for scheduling, tracked quantities, and other secondary fields. Keep save feedback next to the editing surface.
- **Controls.** Keep touch targets at least 44 CSS pixels on primary mobile actions. Use clear Arabic labels and put dates, prices and identifiers in their appropriate text direction.

## Historical directions (superseded by Integrated Editorial Photography)

Approved direction: **Fresh Minimal+**. Compact mobile hero, two-column product
cards with uncropped packshots, one unified bottom navigation, owner-editable
tagline and category presentation, and an attention-first light admin. The hero
may use an editorial surface but must keep product/package imagery uncropped.
Anti-patterns: duplicate “all products” labels, duplicate cart/search entries,
hidden totals without an accessible alternative, and fixed bars covering actions.

## Historical: Kitchen Lifestyle+ (approved 2026-12-14)

Concept C is the approved visual direction: warm cream paper, olive/terracotta
accents, natural product photography, and a calm kitchen-lifestyle tone. The
storefront keeps traditional category/search shopping as the primary path and
adds “ماذا تطبخ اليوم؟” only as an optional discovery shortcut. Product images
stay uncropped inside 4:3 frames; primary mobile actions remain at least 44px.

Admin direction is **Leaf Ops**: task-first attention queue, compact operational
tabs, warm surfaces, and no removal of existing controls. The visual layer must
not become a second source of business content; prices, copy, sections, banners,
delivery and product options stay owner-managed.

## Final approved direction: White Clean v2, prototype-faithful (2027-01-02)

Supersedes the v1 final layer and Calm Commerce colors/chrome where they
conflict. Implemented on `design/final-storefront` for owner review; not
merged or deployed. The v1 CSS layer was replaced (not stacked) by the v2
layer at the end of `app/static/storefront.css`; tokens in `:root` remain the
single edit point for color/font/shadow.

- Fonts are bundled: El Messiri 600 (headings/prices, variable woff2) and
  IBM Plex Sans Arabic 300–700 (body 16/1.6, descriptions weight 300), Arabic
  + Latin subsets self-hosted in `app/static/fonts/` with OFL licenses
  (`OFL-ElMessiri.txt`, `OFL-IBMPlexSansArabic.txt`). No runtime CDN (CSP);
  Tajawal remains fallback only.
- Prototype tokens: white, soft `#F6F9F4`, ink `#12291B`, secondary
  `#43584A`, faint `#7E8F82`, line `#E7EEE3`, green `#2E6B45`, deep
  `#1D4A30`, orange `#F07D1A` (small accent), soft green `#E9F3E7`, lime
  `#C4E4BC`, amber `#B45309/#92400E`, sand `#FAF0DC/#EAD9B8`, red `#B42318`;
  primary gradient 140deg `#1D4A30 → #2E6B45 58% → #3E8560`; card shadow
  `0 2px 14px rgba(15,77,46,.05), 0 10px 30px rgba(15,77,46,.04)`.
  Container 1200px, section titles 25/31px.
- Floating glass header on every customer page (sticky top 10, radius 26,
  blur 18 saturate 1.5, 68/76px, shrinks after 28px scroll), official logo
  54/58px + «ليف ريف» El Messiri 22 + LEAF REEF 10.5px/.34em, desktop pill
  nav from 1024px, circular white cart button 48px with orange count badge
  (label kept for screen readers). Floating glass bottom nav on mobile
  (radius 28, active soft-green + 18×3 bar), gradient pill cart bar,
  WhatsApp circle 50px mobile / pill 54px desktop rising above the cart bar
  and hiding on fixed-add-bar pages, dark pill toast at top 98/112px.
- Home order: hero (radius 32, soft glow, two columns from 900px with the
  photo filling its column + glass chip) → sand delivery-slot card (truck
  icon, countdown pill, dashed capacity row showing the *booked* share with
  honest remaining text, pink full state) → search pill → category photo
  tiles (74/96px square, selected green outline, «جميع المنتجات» same tile)
  → «جاهز لموعد…» horizontal product cards (132×122 image, circular 46px
  add button; variant-choice products keep a small pill so the choice stays
  explicit) → boxes bento → trust grid 1/2/4 → delivery info → dark-green
  gradient footer with the logo on a white plate.
- Catalog/category/search: vertical grid 2/3/4 columns, image ratio 1/.94
  cover, price 19px. Product: radius-32 gallery 1/.92 (1/1.02 desktop),
  title 31/37, price 34, option chips, soft-green quantity pill, glass
  sticky add bar. Boxes: ready boxes first (grid 1/3, 4/3 image, summary
  pill «N أصناف · نحو X كغ»), then builder steps on glass cards with a
  sticky summary on desktop; one-time vs subscription paths stay separate.
  Offers/subscription/cart/checkout/orders/tracking/policies share the same
  tokens (radius 20–30 cards, 52px soft fields, dashed summary rows,
  tracking hero + timeline dots).
- Real data only: slot cutoff/capacity, prices, policies and trust copy come
  from store settings/catalog; prototype sample values (21:00 cutoff,
  capacity, trust texts) were NOT adopted. CSS budget raised to 112KB
  (~21KB gzipped) for the prototype layer; `!important` count stays ≤5.
- Editability: colors/fonts/shadow in storefront.css `:root`; content,
  prices, boxes, delivery, coupons and flags stay in existing data/settings.

### v3 polish round (2027-01-02, owner-approved, screenshot-driven)

- Hero: catalog rotation now leads with a colourful prepared product
  (tomato/pepper/carrot/chili from real catalog data) and packshots crop
  closer via `--hero-img-scale` (1.5 mobile / 1.34 desktop) so the produce
  fills the card instead of floating in white margins; owner-uploaded hero
  variants stay exact and unscaled. Hero copy padding/line-height tightened,
  visual height is `--hero-visual-h`.
- Slot card: kicker carries «موعد التوصيل القادم», the title is the slot
  label alone (full-state prefix kept), meta/countdown/capacity copy
  shortened using the same real cutoff/capacity data, and on mobile the
  countdown pill leaves a `--slot-wa-clear` lane so the floating WhatsApp
  circle never covers it.
- Boxes: intro is shorter (28/38px title, tighter padding), badges sit in
  one row (tidy 3-column grid on mobile) instead of wrapping, and the builder head
  is compact so «البوكسات الجاهزة» and the first box start inside the first
  390×844 screen; mobile plan photos crop to 16/10.
