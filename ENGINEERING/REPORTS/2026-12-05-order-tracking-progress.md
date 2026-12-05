# Order tracking progress

The tracking page shows the five fulfilment stages from receipt to delivery. It marks the current stage using `aria-current="step"` and distinguishes completed stages visually. It derives progress from the existing order fulfilment state, independently of payment state. Cancellation and failed lookups hide the progress list and continue to display the applicable status or error.

Verification covers the progression through all five stages, cancellation, failed refreshes, and the 320-pixel mobile layout.
