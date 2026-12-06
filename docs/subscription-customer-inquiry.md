# LR-V2-02O — Customer subscription inquiry

The public catalog remains opt-in and inquiry-only. After selecting an eligible
city, the card shows the current per-delivery fee, the fee for the entire cycle,
and the estimated total (plan price plus fee multiplied by number of deliveries).
Included delivery always contributes zero. Missing or invalid amounts are never
guessed; the customer may still inquire and explicitly confirm the total.
The WhatsApp draft contains the same estimate, city and required choices.
No message is sent by the storefront, no private customer data is collected,
and no enrollment, payment, schema or production configuration is changed.
The owner confirms binding price, delivery dates and terms before enrollment.

## Acceptance
- Existing landing regression plus new cases for city changes, included and
  zero fees, invalid fees and choice deselection.
- Chromium mobile script: 320px and 390px, real markup and styles, isolated
  synthetic offers, no public network or actual WhatsApp navigation.
- Full JS regression and repository hygiene before merge.
