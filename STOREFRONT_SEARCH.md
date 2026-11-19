# Storefront search and link preview

The public home page publishes Arabic search metadata and an Open Graph preview with an absolute image URL. The canonical URL and sitemap use the configured HTTPS `PUBLIC_URL`. An unconfigured origin or a deployment with the checkout launch gate closed gets a noindex directive and no sitemap. Admin and order tracking pages carry a noindex header. The sitemap lists the public home page.

After deployment to the real storefront:

1. Add the `leafreef.shop` domain property in [Google Search Console](https://search.google.com/search-console/) and verify the TXT record at the domain's DNS provider.
2. Submit `https://leafreef.shop/sitemap.xml`.
3. Run URL Inspection for `https://leafreef.shop/`, test the live URL, and request indexing.
4. Send yourself the site URL in WhatsApp to inspect the title, description, and image. This is a separate manual acceptance check.

Product-specific URLs can be added when the catalogue has dedicated public product pages.
