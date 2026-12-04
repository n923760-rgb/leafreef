# Subscription inquiry and delivery city

Customers choose a city from the storefront's enabled delivery cities for each offer. WhatsApp inquiry links include the displayed plan name and ID, city, period price, delivery count, and delivery terms. Flexible plans also include the customer's choices. When no city is configured for delivery, the storefront hides the subscription section.

The inquiry reuses the active storefront price and delivery settings. The owner and customer still agree the schedule through WhatsApp. No customer data is collected by this UI.

## Validation

The Chromium catalog scenario checks fixed and mixed offers, disabled inquiry until the city and required choices are set, the WhatsApp URL and message, 320/390/1280-pixel layouts, and the empty delivery-city state. The scenario uses synthetic data and does not open WhatsApp.
