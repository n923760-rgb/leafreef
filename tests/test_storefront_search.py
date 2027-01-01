from xml.etree import ElementTree

from app import main
from test_checkout import client


def test_public_storefront_metadata_and_sitemap(client, monkeypatch):
    origin = 'https://leafreef.shop'
    monkeypatch.setattr(main, 'PUBLIC_URL', origin)
    monkeypatch.setattr(main, 'ALLOW_CHECKOUT', True)

    response = client.get('/', headers={'Host': 'untrusted.example'})
    assert response.status_code == 200
    assert '<title>ليف ريف | خضار مقطعة وجاهزة للطبخ في أبها وخميس مشيط</title>' in response.text
    assert f'<link rel="canonical" href="{origin}/">' in response.text
    assert f'property="og:image" content="{origin}/static/assets/storefront-share.jpg"' in response.text
    assert 'untrusted.example' not in response.text
    assert 'noindex' not in response.text

    share_image = client.get('/static/assets/storefront-share.jpg')
    assert share_image.status_code == 200
    assert share_image.headers['content-type'] == 'image/jpeg'
    assert share_image.content.startswith(b'\xff\xd8\xff')

    assert f'Sitemap: {origin}/sitemap.xml' in client.get('/robots.txt').text
    home_html = client.get('/').text
    assert 'SearchAction' in home_html and origin + '/search?q={search_term_string}' in home_html
    llms = client.get('/llms.txt')
    assert llms.status_code == 200 and origin + '/boxes' in llms.text
    favicon = client.get('/favicon.ico')
    assert favicon.status_code == 200 and favicon.content[:4] == b'\x00\x00\x01\x00'
    sitemap = client.get('/sitemap.xml')
    assert sitemap.headers['content-type'].startswith('application/xml')
    urls = ElementTree.fromstring(sitemap.content).findall('.//{*}loc')
    assert {url.text for url in urls} >= {f'{origin}/', f'{origin}/about', f'{origin}/how-we-prepare', f'{origin}/delivery', f'{origin}/contact', f'{origin}/policies'}
    sitemap_text = sitemap.text
    assert f'{origin}/offers<' not in sitemap_text
    assert f'{origin}/boxes<' not in sitemap_text
    for path in ('/admin', '/status?token=test-token', '/static/index.html'):
        assert client.get(path).headers['X-Robots-Tag'] == 'noindex'


def test_preview_is_not_advertised_to_search_engines(client, monkeypatch):
    monkeypatch.setattr(main, 'PUBLIC_URL', 'https://preview.example.invalid')
    monkeypatch.setattr(main, 'ALLOW_CHECKOUT', False)
    assert '<meta name="robots" content="noindex">' in client.get('/').text
    assert 'Sitemap:' not in client.get('/robots.txt').text
    assert client.get('/sitemap.xml').status_code == 404


def test_unset_origin_does_not_use_the_request_hostname(client, monkeypatch):
    monkeypatch.setattr(main, 'PUBLIC_URL', '')
    response = client.get('/', headers={'Host': 'untrusted.example'})
    assert '<meta name="robots" content="noindex">' in response.text
    assert 'rel="canonical"' not in response.text
    assert 'property="og:image"' not in response.text


def test_product_and_category_deep_routes(client, monkeypatch):
    from test_checkout import AUTH, enable
    origin = 'https://leafreef.shop'
    monkeypatch.setattr(main, 'PUBLIC_URL', origin)
    monkeypatch.setattr(main, 'ALLOW_CHECKOUT', True)
    enable(client, 'whatsapp')
    data = client.get('/api/admin/data', auth=AUTH).json()
    product = next(p for p in data['products'] if p['id'] == 'BAS-ONI-150')
    product_page = client.get('/product/BAS-ONI-150')
    assert product_page.status_code == 200
    assert f'<title>{product["name"]} | ليف ريف</title>' in product_page.text
    assert f'<link rel="canonical" href="{origin}/product/BAS-ONI-150">' in product_page.text
    assert f'property="og:url" content="{origin}/product/BAS-ONI-150"' in product_page.text
    category_page = client.get('/category/' + product['cat'])
    assert category_page.status_code == 200
    assert f'<link rel="canonical" href="{origin}/category/{product["cat"]}">' in category_page.text
    sitemap = client.get('/sitemap.xml').text
    assert f'{origin}/product/BAS-ONI-150' in sitemap
    assert f'{origin}/category/{product["cat"]}' in sitemap
    assert client.get('/product/MISSING').status_code == 404
    assert client.get('/category/missing').status_code == 404


def test_hidden_category_removes_its_pages_and_products_from_sitemap(client, monkeypatch):
    from test_checkout import AUTH, enable
    origin = 'https://leafreef.shop'
    monkeypatch.setattr(main, 'PUBLIC_URL', origin)
    monkeypatch.setattr(main, 'ALLOW_CHECKOUT', True)
    enable(client, 'whatsapp')
    data = client.get('/api/admin/data', auth=AUTH).json()
    product = next(p for p in data['products'] if p['id'] == 'BAS-ONI-150')
    category = product['cat']
    assert client.put(f'/api/admin/categories/{category}/visibility',
                      auth=AUTH, json={'enabled': False}).status_code == 200
    assert client.get(f'/category/{category}').status_code == 404
    assert client.get('/product/BAS-ONI-150').status_code == 404
    sitemap = client.get('/sitemap.xml').text
    assert f'{origin}/category/{category}<' not in sitemap
    assert f'{origin}/product/BAS-ONI-150<' not in sitemap
    assert client.put(f'/api/admin/categories/{category}/visibility',
                      auth=AUTH, json={'enabled': True}).status_code == 200
    assert client.get(f'/category/{category}').status_code == 200
    assert client.get('/product/BAS-ONI-150').status_code == 200
    sitemap = client.get('/sitemap.xml').text
    assert f'{origin}/category/{category}<' in sitemap
    assert f'{origin}/product/BAS-ONI-150<' in sitemap


def test_category_title_with_backslash_is_literal(client, monkeypatch):
    from test_checkout import AUTH, enable
    monkeypatch.setattr(main, 'PUBLIC_URL', 'https://leafreef.shop')
    monkeypatch.setattr(main, 'ALLOW_CHECKOUT', True)
    enable(client, 'whatsapp')
    name = r'قسم \1 تجريبي'
    created = client.post('/api/admin/categories', auth=AUTH, json={
        'name': name, 'sort': 99, 'enabled': True, 'description': 'وصف \\g<0> تجريبي'})
    assert created.status_code == 200, created.text
    page = client.get('/category/' + created.json()['id'])
    assert page.status_code == 200
    assert f'<title>{name} | ليف ريف</title>' in page.text
    assert 'content="وصف \\g&lt;0&gt; تجريبي"' in page.text


def test_raw_static_html_templates_are_noindex_and_not_cached(client):
    for path in ('/static/index.html', '/static/product.html', '/static/category.html',
                 '/static/boxes.html', '/static/offers.html', '/static/page.html',
                 '/static/search.html'):
        response = client.get(path)
        assert response.status_code == 200, path
        assert response.headers.get('x-robots-tag') == 'noindex', path
        assert response.headers.get('cache-control') == 'no-store', path


def test_search_page_no_js_fallback_lists_matches_and_escapes_query(client, monkeypatch):
    monkeypatch.setattr(main, 'ALLOW_CHECKOUT', True)
    from test_checkout import AUTH, enable
    enable(client)
    response = client.get('/search', params={'q': 'بصل'})
    assert response.status_code == 200
    assert '<noscript><article class="notice noscriptSearch"' in response.text
    assert 'BAS-ONI-150' in response.text
    assert 'ر.س' in response.text
    hostile = client.get('/search', params={'q': '<script>alert(1)</script>'})
    assert hostile.status_code == 200
    assert '<script>alert(1)</script>' not in hostile.text
    assert 'لا توجد نتائج' in hostile.text
    empty = client.get('/search')
    assert '<noscript><article' not in empty.text
