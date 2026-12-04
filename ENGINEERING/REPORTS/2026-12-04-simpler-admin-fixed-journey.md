# Simpler settings and a fixed preparation section

Settings start with order and delivery controls, followed by subscriptions and campaigns, then storefront content and appearance. Infrequent controls use the existing disclosure pattern. Campaign banners, announcement text, subscriptions and individual product customization remain editable.

The customer storefront uses a compact, image-free preparation section defined directly in its HTML. It appears below the catalog by default so it does not delay mobile search. An owner can hide it under Appearance by publishing a design revision. Older section-order values still control the relative order of banners and promotions. The section replaces the separate journey text and upload editors. Existing journey values, media and API fields stay available for compatibility. Saves from the new editor omit the legacy fields so those values are preserved.

The design uses existing Leaf reef colors and typography. [Stitch Skills](https://github.com/google-labs-code/stitch-skills) describes extracting design rules from the source before prototyping. [GOV.UK](https://design-system.service.gov.uk/components/details/) describes using disclosures for secondary information. [Baymard](https://baymard.com/research-articles/homepage-carousel) documents the tradeoffs of rotating homepage promotions and the static alternative. These informed a stationary section with no new runtime dependencies.

## Validation

- PASS: 188 JavaScript checks, including omission of legacy journey fields on admin saves.
- PASS: 17 focused API/appearance checks, including persisted legacy values. The optional embedded PostgreSQL case was skipped in the local environment.
- Chromium coverage verifies the fixed section on 320, 390, 768 and 1280 px, published hiding and restoration, grouped settings, and access to the remaining section visibility control.
