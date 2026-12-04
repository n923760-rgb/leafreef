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
