"""No-JS fallbacks for storefront content pages."""
from test_checkout import client, AUTH, enable


def test_content_pages_render_no_js_fallback_with_owner_copy(client):
    enable(client)
    for slug, needle in (
        ('about', 'عن ليف ريف'),
        ('how-we-prepare', 'كيف نجهّز طلبك'),
        ('delivery', 'المدن ورسوم التوصيل'),
        ('contact', 'قنوات التواصل'),
        ('policies', 'سياسة التجهيز والتوصيل'),
        ('privacy', 'سياسة الخصوصية'),
        ('terms', 'الشروط والأحكام'),
    ):
        response = client.get('/' + slug)
        assert response.status_code == 200, slug
        assert '<noscript><article class="pageArticle">' in response.text, slug
        assert needle in response.text, slug
        assert 'id="pageState" role="status" hidden' in response.text, slug
    contact = client.get('/contact').text
    assert 'https://wa.me/966500000000' in contact
    assert 'href=""' not in contact
    policies = client.get('/policies').text
    assert 'التوصيل في الموعد المختار' in policies
    assert 'الاسترجاع خلال يوم من الاستلام' in policies
    delivery = client.get('/delivery').text
    assert 'أبها' in delivery
    assert '١٠.٠٠ ر.س' in delivery


def test_pages_fallback_survives_missing_tables(client, monkeypatch):
    # A database outage must keep the shell usable and never leak exception text.
    from app import main as m
    import sqlite3
    class Broken:
        def __enter__(self):
            raise sqlite3.OperationalError('no tables')
        def __exit__(self, *args):
            return False
    monkeypatch.setattr(m, 'db', lambda: Broken())
    response = client.get('/about')
    assert response.status_code == 200
    assert '<noscript><article' not in response.text
    assert 'no tables' not in response.text
