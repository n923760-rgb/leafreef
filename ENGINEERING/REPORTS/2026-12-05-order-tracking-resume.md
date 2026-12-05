# Refresh order tracking when returning to the page

Order tracking fetches fresh status when the page becomes visible again or is restored from the back-forward cache, provided at least 30 seconds have elapsed since the last request. It reuses the existing tracking lookup and in-flight guard. The refresh button remains available for an immediate check.

- PASS — 200 JavaScript tests, including hidden pages, cached restores, recent requests, and manual retry after a failed automatic refresh.
- PASS — Chromium storefront and admin journey, including a simulated visibility event that advances order tracking on the 320-pixel viewport.
- PASS — 26 checkout tests and repository hygiene.
- NOT RUN — Physical-device and production verification.
