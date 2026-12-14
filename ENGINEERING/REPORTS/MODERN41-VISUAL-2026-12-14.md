# Leaf Reef Modern 4.1 — Visual and operational refinement

Date: 2026-12-14
Base: `12583425a95fcacdb6c5386a0721c7f6dad14ba6` plus the a11y follow-up.

## Delivered

- Editorial hero treatment on Fresh Minimal+: layered pale surface, soft accent
  shapes, stronger headline, contained (uncropped) hero product image, and a
  compact first viewport.
- Two-column mobile product cards remain; product images use `contain`, stronger
  framing and responsive 400px WebP sources for static catalog assets.
- Category chips and section/footer surfaces use palette-aware gradients while
  preserving the owner's `--pale`/`--green` values.
- Admin home now starts with an attention queue derived from new orders,
  electronic-payment review, pending collection and low stock; duplicate
  “today/open/paid” cards are hidden on mobile while their data remains available.
- Removed the external Google Fonts import; local Tajawal/Leafreef fonts are used,
  improving first paint and removing a third-party request.
- Added `visual-design-quality` skill and linked it from
  `product-engineering-standard` with the Research → Design → Visual Review →
  Functional Test → Independent Review → Merge cycle.

## Verification

- pytest: 657 passed, 112 skipped.
- Node: 275 passed.
- Chromium catalog journey: PASS at 320/390/768/1280.
- Lighthouse (local staging, 390px): performance 86, accessibility 100,
  best-practices 93, SEO 66; LCP 3.8s, CLS 0.057.
- Visual review: screenshots at 390/1440; hero/product images uncropped, CTA
  visible above the fixed navigation at 390px.

## Remaining gaps

- Performance 95+ and LCP ≤2.5s are not met. The remaining cost is the legacy
  CSS bundle and dynamic catalog render; this needs a dedicated critical-CSS
  and image-delivery package.
- SEO 66 is the staging `noindex` policy, not a storefront defect.
- Storefront Composer still exposes the existing appearance sections and
  category presentation; a full arbitrary section composer is not included.
- #232 remains the small accessibility follow-up; this branch includes the same
  fixes, so it supersedes that PR once merged.
