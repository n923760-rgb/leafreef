# Subscription contribution calculator

Implements the calculator proposed in the [4 December Leaf reef weekly report](https://chatgpt.com/c/6ae6b42e-3900-83eb-8cf3-48cd3c10407f). Each subscription plan in the admin editor can estimate the contribution for one billing period before the owner saves the price or delivery count.

The calculator multiplies the current plan price by the expected subscriber count. It multiplies the combined product, preparation, packaging, and delivery cost by the number of deliveries and subscribers. The contribution is the difference, with amounts calculated in integer halalas. The margin percentage divides that difference by revenue. The estimate excludes fixed costs, taxes, payment fees, unentered waste, and any separate shipping revenue. Cost inputs and subscriber counts stay in the open editor and are discarded when it reloads.

The report's example uses 30 subscribers, SAR 299 per subscriber, and four deliveries that each cost SAR 48. This yields SAR 8,970 in revenue, SAR 5,760 in variable cost, and SAR 3,210 in contribution (35.8%). These numbers are illustrative.

## Validation

- PASS: 190 JavaScript tests, repository hygiene, and diff whitespace checks.
- PASS: local subscription API test using SQLite. The optional PostgreSQL case was skipped locally because its runtime was not configured.
- PASS: Chromium subscription flow covers incomplete costs, exact amounts and rounding, negative contribution, saving with an invalid estimate, and reset of estimate inputs after saving.
