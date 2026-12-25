from app import main
from test_checkout import client


def test_subscriptions_page_metadata_and_assets(client, monkeypatch):
    origin = 'https://leafreef.shop'
    monkeypatch.setattr(main, 'PUBLIC_URL', origin)
    monkeypatch.setattr(main, 'ALLOW_CHECKOUT', True)
    response = client.get('/subscriptions', headers={'Host': 'untrusted.example'})
    assert response.status_code == 200
    assert '<title>قفّة الأسبوع | اشتراكات ليف ريف الأسبوعية</title>' in response.text
    assert f'<link rel="canonical" href="{origin}/subscriptions">' in response.text
    assert 'noindex' not in response.text
    assert 'untrusted.example' not in response.text
    assert '/static/crate.css' in response.text
    assert '/static/subscriptions.js' in response.text
    home = client.get('/', headers={'Host': 'untrusted.example'})
    assert 'href="/subscriptions"' in home.text
    assert '/static/crate.css' in home.text


def test_subscriptions_page_noindex_when_preview(client, monkeypatch):
    monkeypatch.setattr(main, 'PUBLIC_URL', 'https://preview.example.invalid')
    monkeypatch.setattr(main, 'ALLOW_CHECKOUT', False)
    response = client.get('/subscriptions')
    assert response.status_code == 200
    assert '<meta name="robots" content="noindex">' in response.text
