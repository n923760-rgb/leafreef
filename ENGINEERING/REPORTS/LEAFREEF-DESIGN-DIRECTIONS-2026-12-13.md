# Leaf Reef — three original design directions

Date: 2026-12-13
Status: visual prototypes for owner review; not production routes.
All three keep Arabic RTL, the green/cream/paper palette, the existing logo and
server-authoritative pricing. Fixtures are labeled design content, not claims.

## Direction A — Leaf Market

Files: `ENGINEERING/PROTOTYPES/lr3-10-direction-a-market.html`
Screenshots: `research/leafreef-benchmark/prototypes/lr3-10-direction-a-market.png`

Idea: a compact daily market where categories are organized by **how the customer
will use the produce** (daily cooking, salads, leaves, boxes), followed by
best-selling prepared products and a factual trust strip.

Strengths:
- Fastest path from landing to a product and the most familiar grocery pattern.
- Fits the existing catalog, category cards, product options, cart and delivery.
- Lowest implementation risk; can be shipped as an incremental homepage update.

Weaknesses:
- Less differentiated from Saudi competitors if the photography and proof remain
  generic.
- “Best sellers” requires real order evidence; until then it must be labeled
  “مختارات المتجر”, not an invented popularity claim.

## Direction B — Kitchen Concierge

Files: `ENGINEERING/PROTOTYPES/lr3-10-direction-b-concierge.html`
Screenshots: `research/leafreef-benchmark/prototypes/lr3-10-direction-b-concierge.png`

Idea: start with “what are you cooking today?”, then let the customer choose the
preparation, weight and package in one compact composer. The product is presented
as a meal ingredient, not a SKU.

Strengths:
- Makes Leaf Reef’s strongest differentiator — preparation choice — the center of
  the experience.
- Higher perceived value and stronger reason to choose Leaf Reef over a raw
  vegetable market.
- Natural entry to bundles and weekly meal planning.

Weaknesses:
- Needs recipe/meal content and real photography; without it the page becomes
  another product list.
- More discovery/merchandising work than Direction A.
- Risk of overcomplicating a simple weekly grocery shop.

## Direction C — Weekly Harvest

Files: `ENGINEERING/PROTOTYPES/lr3-10-direction-c-harvest.html`
Screenshots: `research/leafreef-benchmark/prototypes/lr3-10-direction-c-harvest.png`

Idea: a subscription/box-first home. The customer sees the box contents, cadence,
delivery day and price, then edits the box. It suits weekly household routines.

Strengths:
- Strong recurring-revenue story and a natural fit for the existing subscription
  offers and box products.
- Clear “what is inside / when / how much” model, avoiding vague discount boxes.
- Good mobile hierarchy and strong retention potential.

Weaknesses:
- Subscription-first can scare first-time customers who want a one-off order.
- Requires settled commercial terms, box composition and delivery cadence before
  it can be honest.
- Not appropriate as the only homepage; it should be a secondary path until the
  owner approves subscription economics.

## Recommendation

Ship **A as the primary storefront**, add **B’s preparation composer as the
product-detail interaction**, and expose **C as an optional “بوكس الأسبوع” path**
once subscription terms and box composition are owner-approved.

This hybrid preserves the current catalog and checkout investment, makes the
preparation differentiator tangible, and avoids an unproven subscription-first
homepage. Direction A is the lowest-risk first implementation; B is the strongest
brand differentiator; C is the retention layer, not the front door.

## Guardrails for implementation

- All hero proof must be factual and owner-approved; no invented freshness,
  delivery times, ratings, scarcity or discounts.
- Keep 44px touch targets, no horizontal overflow at 360/390, and keyboard focus.
- Product, category, price, weight, preparation, box and homepage content remain
  admin-managed; no fixture becomes production content.
- The visual prototypes are references, not copied layouts or assets.
