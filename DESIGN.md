# Leaf reef design

Leaf reef is a mobile-first Arabic storefront for prepared vegetables and fruit. The interface uses RTL document flow. Keep product discovery in the first screen at narrow widths. Place evergreen preparation information below the catalog and use the existing settings controls for campaigns, subscriptions, and prices.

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

## Modern 4.1 direction

Approved direction: **Fresh Minimal+**. Compact mobile hero, two-column product
cards with uncropped packshots, one unified bottom navigation, owner-editable
tagline and category presentation, and an attention-first light admin. The hero
may use an editorial surface but must keep product/package imagery uncropped.
Anti-patterns: duplicate “all products” labels, duplicate cart/search entries,
hidden totals without an accessible alternative, and fixed bars covering actions.

## Kitchen Lifestyle+ (approved 2026-12-14)

Concept C is the approved visual direction: warm cream paper, olive/terracotta
accents, natural product photography, and a calm kitchen-lifestyle tone. The
storefront keeps traditional category/search shopping as the primary path and
adds “ماذا تطبخ اليوم؟” only as an optional discovery shortcut. Product images
stay uncropped inside 4:3 frames; primary mobile actions remain at least 44px.

Admin direction is **Leaf Ops**: task-first attention queue, compact operational
tabs, warm surfaces, and no removal of existing controls. The visual layer must
not become a second source of business content; prices, copy, sections, banners,
delivery and product options stay owner-managed.
