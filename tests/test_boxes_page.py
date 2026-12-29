from app import main
from test_checkout import client


def test_boxes_page_metadata_and_assets(client, monkeypatch):
    origin = 'https://leafreef.shop'
    monkeypatch.setattr(main, 'PUBLIC_URL', origin)
    monkeypatch.setattr(main, 'ALLOW_CHECKOUT', True)
    response = client.get('/boxes', headers={'Host': 'untrusted.example'})
    assert response.status_code == 200
    assert '<title>بوكسات ليف ريف | خضار مقطّعة وجاهزة للطبخ</title>' in response.text
    assert f'<link rel="canonical" href="{origin}/boxes">' in response.text
    assert 'noindex' not in response.text
    assert 'untrusted.example' not in response.text
    assert '/static/design-system.css' in response.text
    assert '/static/boxes.js' in response.text
    home = client.get('/', headers={'Host': 'untrusted.example'})
    assert 'href="/boxes"' in home.text
    assert '/static/design-system.css' in home.text


def test_boxes_page_noindex_when_preview(client, monkeypatch):
    monkeypatch.setattr(main, 'PUBLIC_URL', 'https://preview.example.invalid')
    monkeypatch.setattr(main, 'ALLOW_CHECKOUT', False)
    response = client.get('/boxes')
    assert response.status_code == 200
    assert '<meta name="robots" content="noindex">' in response.text


def test_legacy_subscriptions_path_redirects_to_boxes(client):
    response = client.get('/subscriptions', follow_redirects=False)
    assert response.status_code == 308
    assert response.headers['location'] == '/boxes'


def test_box_detail_page_renders_plan_metadata(client, monkeypatch):
    from app import main as m
    from app import subscriptions
    offers = subscriptions.Offers(enabled=True, plans=[{
        'id': 'week', 'name': 'بوكس الأسبوع', 'description': 'بوكس أسبوعي طازج',
        'cadence': 'weekly', 'deliveries': 1, 'price_halalas': 8900,
        'delivery_included': False, 'enabled': True,
    }])
    monkeypatch.setattr(m.subscriptions, 'read', lambda conn: {
        'revision': 'r1', 'offers': offers.model_dump()})
    monkeypatch.setattr(m, 'PUBLIC_URL', 'https://leafreef.shop')
    monkeypatch.setattr(m, 'ALLOW_CHECKOUT', True)
    response = client.get('/boxes/week', headers={'Host': 'untrusted.example'})
    assert response.status_code == 200
    assert '<title>بوكس الأسبوع | بوكسات ليف ريف</title>' in response.text
    assert 'href="https://leafreef.shop/boxes/week"' in response.text


def test_unknown_or_invalid_box_detail_redirects_to_boxes(client):
    for path in ('/boxes/missing', '/boxes/%2E%2E'):
        response = client.get(path, follow_redirects=False)
        assert response.status_code in (302, 404)
        if response.status_code == 302:
            assert response.headers['location'] == '/boxes'
