# Leaf reef design

Leaf reef is a mobile-first Arabic storefront for prepared vegetables and fruit. The interface uses RTL document flow. Keep product discovery in the first screen at narrow widths. Place evergreen preparation information below the catalog and use the existing settings controls for campaigns, subscriptions, and prices.

## Current direction: Integrated Editorial Photography (approved 2026-12-27)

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
