"""Server-rendered share previews for published storefront products."""
from html import escape
import json
import re
from urllib.parse import urlencode

from . import options

DEFAULT_TITLE = 'ليف ريف | خضار جاهزة للطبخ'
DEFAULT_DESCRIPTION = 'تسوّق الخضار المقطعة والمجهزة من ليف ريف. اختر المنتج والعبوة، وتعرّف على خيارات التوصيل في أبها وخميس مشيط.'
DEFAULT_IMAGE = '/static/assets/storefront-share.jpg'
DEFAULT_IMAGE_ALT = 'ليف ريف، مكسات خضار جاهزة للطبخ'
LOCAL_IMAGE = re.compile(r'/media/[a-f0-9]{32}\.webp|/static/assets/[a-zA-Z0-9_-]+\.(?:webp|jpg|jpeg|png)')


def published_product(conn, product_id, archived_categories):
    row = conn.execute(
        'SELECT p.* FROM products p JOIN categories c ON c.id=p.cat '
        'WHERE p.id=? AND p.archived=0 AND p.enabled=1 AND c.enabled=1',
        (product_id,),
    ).fetchone()
    if row is None or row['cat'] in archived_categories or not options.package_options(row):
        return None
    available = set(row.keys())
    keys = ('id', 'name', 'description', 'image', 'price_halalas', 'price_approved', 'weight', 'enabled', 'options_json')
    return {key: row[key] for key in keys if key in available}


def preload_image(conn, archived_categories):
    """Return the first visible saleable product image for the home LCP preload."""
    rows = conn.execute(
        'SELECT p.* FROM products p JOIN categories c ON c.id=p.cat '
        'WHERE p.enabled=1 AND p.archived=0 AND c.enabled=1 ORDER BY p.sort, p.id'
    ).fetchall()
    for row in rows:
        if row['cat'] in archived_categories or not options.package_options(row):
            continue
        image = row['image'] or ''
        if re.fullmatch(r'/static/assets/[A-Za-z0-9_-]+\.webp', image):
            return image[:-5] + '-400.webp'
        if re.fullmatch(r'/media/[a-f0-9]{32}\.webp', image):
            return image
    return ''


def metadata(url, *, indexable, product=None, canonical_url=None):
    """Use the homepage canonical and a stable product URL for its share preview."""
    title, description = DEFAULT_TITLE, DEFAULT_DESCRIPTION
    image, image_alt, share_url = DEFAULT_IMAGE, DEFAULT_IMAGE_ALT, url
    canonical = canonical_url or url
    if url and indexable and product:
        name = ' '.join(product['name'].split())
        title = name + ' | ليف ريف'
        description = ' '.join((product['description'] or '').split()) or DEFAULT_DESCRIPTION
        share_url = canonical_url or (url + '?' + urlencode({'product': product['id']}))
        candidate = product['image']
        if isinstance(candidate, str) and LOCAL_IMAGE.fullmatch(candidate):
            image, image_alt = candidate, name

    tags = [
        f'<meta property="og:title" content="{escape(title, quote=True)}">',
        f'<meta property="og:description" content="{escape(description, quote=True)}">',
    ]
    if url:
        tags.extend([
            f'<link rel="canonical" href="{escape(canonical, quote=True)}">',
            f'<meta property="og:url" content="{escape(share_url, quote=True)}">',
            f'<meta property="og:image" content="{escape(url + image.lstrip("/"), quote=True)}">',
            f'<meta property="og:image:alt" content="{escape(image_alt, quote=True)}">',
            '<meta name="twitter:card" content="summary_large_image">',
        ])
    if not url or not indexable:
        tags.append('<meta name="robots" content="noindex">')
    return '\n'.join(tags)


def _jsonld(data):
    payload = json.dumps(data, ensure_ascii=False, separators=(',', ':')).replace('</', '<\\/')
    return f'<script type="application/ld+json">{payload}</script>'


def site_jsonld(url):
    if not url:
        return ''
    return _jsonld({
        '@context': 'https://schema.org',
        '@graph': [
            {'@type': 'Organization', '@id': url + '#organization', 'name': 'ليف ريف', 'url': url,
             'logo': url + 'static/assets/leafreef-logo.jpg'},
            {'@type': 'WebSite', '@id': url + '#website', 'name': 'ليف ريف', 'url': url,
             'inLanguage': 'ar-SA', 'publisher': {'@id': url + '#organization'},
             'potentialAction': {
                 '@type': 'SearchAction',
                 'target': {'@type': 'EntryPoint', 'urlTemplate': url + 'search?q={search_term_string}'},
                 'query-input': 'required name=search_term_string'}},
        ],
    })


def product_jsonld(url, product):
    if not url or not product:
        return ''
    name = ' '.join(str(product.get('name') or '').split())
    if not name:
        return ''
    candidate = dict(product)
    candidate.setdefault('enabled', 1)
    try:
        packages = options.package_options(candidate)
    except (KeyError, TypeError, ValueError):
        packages = []
    prices = sorted({int(pack['price_halalas']) for pack in packages
                     if isinstance(pack.get('price_halalas'), (int, float)) and pack['price_halalas'] > 0})
    if not prices:
        return ''
    low, high = prices[0] / 100, prices[-1] / 100
    canonical = url + 'product/' + str(product.get('id', ''))
    offer = {'priceCurrency': 'SAR', 'availability': 'https://schema.org/InStock', 'url': canonical}
    if low == high:
        offer.update({'@type': 'Offer', 'price': f'{low:.2f}'})
    else:
        offer.update({'@type': 'AggregateOffer', 'lowPrice': f'{low:.2f}', 'highPrice': f'{high:.2f}', 'offerCount': len(prices)})
    data = {
        '@context': 'https://schema.org', '@type': 'Product', 'name': name, 'sku': str(product.get('id', '')),
        'brand': {'@type': 'Brand', 'name': 'ليف ريف'}, 'offers': offer,
    }
    description = ' '.join(str(product.get('description') or '').split())
    if description:
        data['description'] = description
    image = product.get('image')
    if isinstance(image, str) and LOCAL_IMAGE.fullmatch(image):
        data['image'] = url + image.lstrip('/')
    return _jsonld(data)


def breadcrumbs_jsonld(url, crumbs):
    if not url or not crumbs:
        return ''
    items = [{'@type': 'ListItem', 'position': index, 'name': name,
              'item': url + path.lstrip('/')}
             for index, (name, path) in enumerate(crumbs, 1)]
    return _jsonld({'@context': 'https://schema.org', '@type': 'BreadcrumbList', 'itemListElement': items})


def product_noscript(product, *, contact_url=None):
    """Render crawlable/no-JS product facts and package prices without inventing copy."""
    name = ' '.join(str(product.get('name') or '').split())
    if not name:
        return ''
    try:
        packages = options.package_options(dict(product, enabled=product.get('enabled', 1)))
    except (KeyError, TypeError, ValueError):
        packages = []
    if not packages:
        return ''
    description = ' '.join(str(product.get('description') or '').split())
    unit = str(product.get('unit') or 'جم')
    image = product.get('image')
    rows = []
    for pack in sorted(packages, key=lambda item: int(item.get('price_halalas') or 0)):
        price = int(pack.get('price_halalas') or 0)
        if price <= 0:
            continue
        variant = ' '.join(str(pack.get('name') or '').split())
        weight = pack.get('weight')
        details = ' · '.join(part for part in (variant, f'{weight} {unit}' if weight else '') if part)
        rows.append(f'<li><span>{escape(details)}</span> <b>{price / 100:.2f} ر.س</b></li>')
    if not rows:
        return ''
    parts = [
        '<article class="notice noscriptProduct" aria-label="تفاصيل المنتج">',
        f'<h1>{escape(name)}</h1>',
    ]
    if isinstance(image, str) and LOCAL_IMAGE.fullmatch(image):
        parts.append(f'<img src="{escape(image, quote=True)}" alt="{escape(name, quote=True)}" width="400" height="267" loading="lazy" decoding="async">')
    if description:
        parts.append(f'<p>{escape(description)}</p>')
    parts.append('<p>العبوات المتاحة والأسعار:</p>')
    parts.append('<ul>' + ''.join(rows) + '</ul>')
    if isinstance(contact_url, str) and re.fullmatch(r'https://wa\.me/9665[0-9]{8}', contact_url):
        cta = f'<a class="btnPrimary" href="{escape(contact_url, quote=True)}" target="_blank" rel="noopener noreferrer">اطلب عبر واتساب</a>'
    else:
        cta = '<a class="btnPrimary" href="/contact">صفحة التواصل</a>'
    parts.append('<div class="pageActions">' + cta + '<a class="btnGhost" href="/">تصفّح المنتجات</a></div>')
    parts.append('<p>عرض المنتج الكامل وإضافته إلى السلة يتطلبان تفعيل JavaScript.</p>')
    parts.append('</article>')
    return '\n'.join(parts)
