import pytest

from app import main
from test_checkout import client

PAGES = {
    '/offers': 'العروض والبوكسات | ليف ريف',
    '/about': 'من نحن | ليف ريف',
    '/how-we-prepare': 'كيف نجهّز طلبك | ليف ريف',
    '/delivery': 'التوصيل والمدن | ليف ريف',
    '/contact': 'التواصل والدعم | ليف ريف',
    '/policies': 'سياسات المتجر | ليف ريف',
}


@pytest.mark.parametrize('path,title', PAGES.items())
def test_store_pages_have_metadata_and_assets(client, monkeypatch, path, title):
    origin = 'https://leafreef.shop'
    monkeypatch.setattr(main, 'PUBLIC_URL', origin)
    monkeypatch.setattr(main, 'ALLOW_CHECKOUT', True)
    response = client.get(path, headers={'Host': 'untrusted.example'})
    assert response.status_code == 200
    assert f'<title>{title}</title>' in response.text
    assert f'<link rel="canonical" href="{origin}{path}">' in response.text
    if path == '/offers':
        assert '/static/storefront.css' in response.text
        assert '/static/offers.js' in response.text
    else:
        assert '/static/storefront.css' in response.text
        assert '/static/pages.js' in response.text
    assert 'noindex' not in response.text
    assert 'untrusted.example' not in response.text


def test_store_pages_are_noindex_in_preview(client, monkeypatch):
    monkeypatch.setattr(main, 'PUBLIC_URL', '')
    monkeypatch.setattr(main, 'ALLOW_CHECKOUT', False)
    response = client.get('/about')
    assert response.status_code == 200
    assert '<meta name="robots" content="noindex">' in response.text


def test_unknown_store_page_is_not_found(client):
    assert client.get('/pages/unknown').status_code == 404


def test_search_page_has_assets_and_is_noindex(client):
    response = client.get('/search')
    assert response.status_code == 200
    assert '<title>البحث | ليف ريف</title>' in response.text
    assert '/static/search.js' in response.text
    assert '/static/storefront.css' in response.text
    assert '<meta name="robots" content="noindex">' in response.text


def test_text_assets_are_gzipped_and_images_are_not(client):
    css = client.get('/static/storefront.css', headers={'Accept-Encoding': 'gzip'})
    assert css.status_code == 200
    assert css.headers.get('content-encoding') == 'gzip'
    assert css.headers['x-frame-options'] == 'DENY'
    assert css.headers['cache-control'] == 'public, max-age=604800'
    image = client.get('/static/assets/tomato.webp', headers={'Accept-Encoding': 'gzip'})
    assert image.status_code == 200
    assert image.headers.get('content-encoding') is None
    font = client.get('/static/fonts/Tajawal-Regular.woff2')
    assert font.status_code == 200
    assert font.content[:4] == b'wOF2'


def test_home_renders_enabled_announcement_server_side(client):
    from test_checkout import AUTH, enable
    enable(client)
    payload = {'shop_active': False, 'whatsapp_active': True, 'bank_active': False,
               'moyasar_active': False, 'minimum_halalas': 0,
               'announcement_text': 'كود خصم: LEAF10 — إعلان', 'announcement_enabled': True}
    assert client.put('/api/admin/config', auth=AUTH, json=payload).status_code == 200
    html = client.get('/').text
    assert 'class="storeAnnouncement" hidden' not in html
    assert '<bdi class="announcementCode" dir="ltr">LEAF10</bdi>' in html
    # Enforcing CSP: no inline style; shop.js sets the ticker duration
    # via CSSOM after the catalog loads.
    assert 'style=' not in html
    payload['announcement_text'] = '<script>alert(1)</script>'
    assert client.put('/api/admin/config', auth=AUTH, json=payload).status_code == 200
    html = client.get('/').text
    assert '<script>alert(1)</script>' not in html
    assert '&lt;script&gt;alert(1)&lt;/script&gt;' in html


def test_design_prototypes_are_not_public(client):
    assert client.get('/static/prototypes/reimagined/index.html').status_code == 404
    assert client.get('/static/prototypes').status_code == 404


def test_versioned_static_assets_are_immutable_and_fonts_cached(client):
    css = client.get('/static/storefront.css?v=redesign-8')
    assert css.headers['cache-control'] == 'public, max-age=31536000, immutable'
    font = client.get('/static/fonts/Tajawal-Regular.woff2')
    assert font.headers['cache-control'] == 'public, max-age=2592000'
    image = client.get('/static/assets/tomato.webp')
    assert image.headers['cache-control'] == 'public, max-age=604800'
