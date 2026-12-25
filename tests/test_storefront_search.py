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
    sitemap = client.get('/sitemap.xml')
    assert sitemap.headers['content-type'].startswith('application/xml')
    urls = ElementTree.fromstring(sitemap.content).findall('.//{*}loc')
    assert {url.text for url in urls} >= {f'{origin}/', f'{origin}/offers', f'{origin}/boxes', f'{origin}/about', f'{origin}/how-we-prepare', f'{origin}/delivery', f'{origin}/contact', f'{origin}/policies'}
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
