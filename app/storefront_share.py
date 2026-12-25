"""Server-rendered share previews for published storefront products."""
from html import escape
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
    return {key: row[key] for key in ('id', 'name', 'description', 'image')}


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
