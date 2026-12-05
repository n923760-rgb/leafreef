# Recover from availability changes at checkout

A stock or option conflict from the server refreshes the storefront catalog and returns the shopper to the basket for review. The basket shows requested and available quantities for packages with tracked stock. The shopper can reduce a chosen preparation line to the available quantity when that reduction resolves the shortage. Other preparation lines and their saved prices are preserved. Checkout retains the delivery city and the selected payment method when they remain available.

Quote and order creation expose the same availability conflict code. A failed reservation still rolls back and creates no order. The mobile journey reduces inventory after the customer enters checkout, verifies the rejected request and the recovery action, and then continues with the original customer details.
