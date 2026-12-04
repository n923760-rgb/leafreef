# Subscription share links

Each visible subscription card can copy a storefront URL containing its plan ID. Opening it scrolls to the plan and focuses its heading. The customer starts with a fresh city and package selection. The URL contains only the plan ID.

A missing or unavailable plan leaves the storefront usable and displays a message. Fixed, flexible, and rotating plans retain their existing delivery coverage and inquiry flow.

## Validation

The Chromium catalog scenario copies a link from a plan with both a city and a flexible item selected. It checks the copied URL, opens the link, verifies keyboard focus and visibility, and checks that prior choices are absent. The same scenario reopens the link after hiding the plan and verifies the unavailable state.
