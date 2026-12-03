# Subscription flexible contents phase 2B

An owner can add a customer selection list to a weekly or monthly plan and define the required number of choices. Each choice uses a catalog product, package, optional preparation, and a fixed quantity. Choices can accompany fixed items. The same selected items apply to each delivery and the owner sets the total plan price.

The storefront filters out disabled choices and hides a plan if it can no longer offer enough choices or a required fixed item. Customers can open the WhatsApp inquiry after selecting the required number. A plan continues to use the existing inquiry flow and the same availability rules as fixed packages. Existing offers without a selection still load.

## Validation

- The subscription lifecycle runs on SQLite and PostgreSQL. It covers legacy and fixed offers, invalid and repeated choices, public filtering, persisted owner settings, and absence of order or reservation writes.
- The Chromium catalog scenario covers admin editing, the mixed plan on mobile and desktop, exact selection count, and the contents of the WhatsApp link.
- The GitHub workflows also cover standalone PostgreSQL, the isolated Compose preview, WebKit checkout, and WhatsApp notifications.
