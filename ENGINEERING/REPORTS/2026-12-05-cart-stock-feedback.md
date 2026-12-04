# Stock feedback in the storefront cart

The storefront disables quantity increases when the cart reaches the remaining stock for a package or the per-choice quantity cap. The cart counts all preparation choices of the same package against its shared stock. Customers can still decrease quantities, including when a previously selected package is unavailable. When an increase reaches the limit, keyboard focus moves to the decrease control if it remains available.

The quantity controls and cart mutations use the same stock check. Server validation remains the final check. Coverage includes shared stock across preparations, re-enabling increases after a decrease, and the quantity controls and focus on mobile.
