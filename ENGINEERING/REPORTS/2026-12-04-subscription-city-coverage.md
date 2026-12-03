# Subscription delivery coverage by plan

The owner can use all enabled delivery cities or choose specific cities for a subscription plan. Existing plans default to all enabled cities. The same delivery settings supply the city list, including disabled cities the owner may configure ahead of time.

The catalog only exposes the active subset of a restricted plan's cities. If the subset is empty, the plan is omitted until an assigned city is enabled again. The owner configuration retains the assignment. Checkout and delivery fees use the existing catalog and checkout rules.

## Validation

The subscription lifecycle exercises authenticated city lookup, invalid and duplicate IDs, unrestricted and restricted offers, disabling and restoring coverage, and retained settings. The browser scenario uses two enabled cities to verify that only an assigned city appears on a restricted card, and that both appear on a card using all cities.
