# Subscription delivery menus

The owner can configure an ordered menu for each delivery in a weekly or monthly plan. Each menu has one to twelve catalog lines with the existing package, preparation, and quantity fields. Shared contents and customer selection still apply to every delivery. A line may repeat across deliveries. The same line appears only once in any single delivery, including shared contents and customer choices.

The customer expands each delivery to see its contents before opening the existing WhatsApp inquiry. The schedule describes the order of deliveries. Dates are agreed through the inquiry. An unavailable required line hides the offer until the owner can fulfill the full schedule.

## Validation

- The subscription lifecycle exercises exact menu counts, duplicate and unavailable lines, legacy plans, ordered catalog results, and hiding a plan when a scheduled product is disabled.
- The Chromium catalog scenario exercises creating two menus in the mobile editor, saving and reading them back, expanding a delivery, and preserving the mixed plan's WhatsApp flow.
- The new branch is based on the flexible subscription feature so its review diff isolates delivery menus.
