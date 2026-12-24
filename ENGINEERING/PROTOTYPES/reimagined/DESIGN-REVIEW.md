# Leaf Reef Reimagined — design review

Date: 2026-12-14
Status: **awaiting owner direction selection**. No production storefront was replaced.

## Prototypes

- Gallery: `index.html`
- A — Fresh Editorial: `concept-a-editorial.html`
- B — Modern Market: `concept-b-market.html`
- C — Kitchen Lifestyle: `concept-c-kitchen.html`
- Admin — Leaf Ops: `admin-concept.html`
- Shared experience states: `flows.html` — checkout, tracking, account/reorder, empty/loading/error

All are independent HTML/CSS/JS. They do not load the current storefront CSS and
do not call production APIs. The cart and product dialogs are demonstrative only;
checkout is intentionally disabled.

## Concept A — Fresh Editorial

Idea: a small-run harvest magazine that happens to sell produce. Cream paper,
Naskh display type, issue numbers, asymmetric hero, numbered harvest rows and a
dark field-to-kitchen story panel.

Strengths:
- Most distinctive identity of the three; the brand is legible before the price.
- Strong editorial pacing and a clear “harvest, not inventory” story.
- Product photography has room to breathe; 4:3 frames preserve packshots.

Weaknesses / fixes made:
- Initial hero was too tall and pushed the first product below 1,200px; the
  mobile stats block was removed and the media frame was compacted.
- Add actions were increased to 44px; box image now follows the box copy so the
  offer is not detached; the hero image now carries a direct price/add action.
- Remaining risk: the page is still the longest of the three; the hero is a
  deliberate brand moment, not a fast-search screen.

## Concept B — Modern Market

Idea: a fast, contemporary grocery market. White surface, green/yellow accents,
Kufi type, visible search, horizontal category tiles, dense product grid and
quick-add.

Strengths:
- Fastest to shop; search is in the header and category discovery is visible.
- Product cards are complete: image, name, weight, price, add control.
- Best fit for repeat mobile ordering and everyday utility.

Weaknesses / fixes made:
- Initial category grid consumed two rows; changed to a horizontal rail.
- Header cart was duplicated with the bottom cart; hidden on mobile.
- Add controls and filter chips were below touch-target guidance; enlarged.
- Remaining risk: less editorial differentiation than A; could read as a
  polished marketplace rather than a brand.

## Concept C — Kitchen Lifestyle

Idea: a warm kitchen companion. Sand/olive/terracotta, Sans Arabic, bento
storytelling, meal-time filters, an eight-product prep grid, a box builder and a
weekly subscription.

Strengths:
- Strongest emotional fit for “prepared vegetables for daily cooking”.
- Bento modules and box builder make the subscription/box model tangible.
- The eight-card grid gives enough product choice without a marketplace feel.

Weaknesses / fixes made:
- Initial product grid had only four cards while the heading claimed eight;
  added the four missing cards; the hero now carries a direct add action.
- Added an explicit search row and a search entry in the header.
- Removed the duplicate mobile header cart; enlarged add controls.
- Remaining risk: the box builder total is static in the prototype; a real
  implementation must calculate selected items and validate 4/4.

## Admin — Leaf Ops

Idea: a task-first operations surface rather than a metrics dashboard. Attention
card first, then today’s orders, stock exceptions, quick actions and focused
management panels.

Strengths:
- Owner sees what needs action before vanity counters.
- Mobile layout keeps the same task order; bottom navigation uses icons + labels.
- Orders, stock, boxes, subscriptions, delivery and design are separate panels.

Weaknesses / fixes made:
- Attention count and copy now agree (“3 orders today”).
- Removed the duplicate stock “manage” action; clarified payment/fulfilment
  status labels; added icons and an active background to mobile navigation.
- Remaining risk: prototype order rows do not yet expose per-row payment
  confirmation or a real order drawer; those are implementation requirements.

## Shared experience flows

The shared `flows.html` demonstrates the non-home surfaces: checkout summary and delivery window, order tracking, account/reorder, and empty/loading/error states. It uses the Modern Market skin because these are functional screens; the chosen direction will reskin them, not re-architect them.

## Measured checks

- Chromium at 320, 390, 768 and 1440: no horizontal overflow on any prototype.
- Product dialog, add-to-cart, cart drawer, search and admin panel switching were
  exercised with Playwright; all passed. Header carts were hidden on mobile and
  the bottom cart retained to remove duplication.
- No external JS/CSS/font dependency; fonts and product images are local.
- All product images in these prototypes are Leaf Reef assets. The “mix” image is
  a locally composed illustration from Leaf Reef product photos and is marked as
  a prototype asset, not a new commercial photograph.
- Current vision review was run on the actual full-page screenshots; the model
  was unreliable on Arabic brand text, so findings were checked against DOM
  measurements and visible screenshot structure. Do not treat its OCR as a
  source of copy truth.

## Recommendation

**Recommend A — Fresh Editorial** as the primary direction if the goal is a
distinctive premium brand that does not look like another grocery app. It has the
strongest art direction and the clearest reason to exist beyond price.

Use B as the fallback if launch speed and repeat-purchase efficiency outweigh
brand differentiation. C is the best direction only if boxes/subscriptions become
the commercial center rather than a secondary service.

Before implementation of A, the agreed changes are:
1. Keep the hero editorial but cap the mobile first screen so a product or
   category entry is visible earlier.
2. Use B’s complete card information discipline inside A’s index.
3. Make the add control and package/preparation choice one coherent flow.
4. Keep one cart entry on mobile and one clear primary action per section.
5. Replace the prototype’s static box total with server-backed pricing.

No direction should be merged into production before owner selection.
