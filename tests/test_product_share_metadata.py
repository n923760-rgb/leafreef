"""HTTP acceptance checks for product share metadata using a disposable catalog."""
from contextlib import contextmanager
from html.parser import HTMLParser
import sqlite3
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import main


class Metadata(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.tags = {}
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'meta' and (name := attrs.get('property') or attrs.get('name')):
            self.tags.setdefault(name, []).append(attrs.get('content'))
        if tag == 'link' and attrs.get('rel') == 'canonical':
            self.tags.setdefault('canonical', []).append(attrs.get('href'))


class ProductShareMetadataTests(unittest.TestCase):
    def setUp(self):
        conn = sqlite3.connect(':memory:', check_same_thread=False)
        conn.row_factory = sqlite3.Row
        self.addCleanup(conn.close)
        conn.executescript("""
            CREATE TABLE categories (id TEXT PRIMARY KEY, enabled INT);
            CREATE TABLE products (
                id TEXT PRIMARY KEY, cat TEXT, name TEXT, description TEXT, image TEXT,
                enabled INT, archived INT, price_approved INT, price_halalas INT,
                weight INT, options_json TEXT, sort INT DEFAULT 0
            );
            INSERT INTO categories VALUES ('public', 1), ('disabled', 0), ('archive', 1);
        """)
        default = ('بصل "مجهّز"', 'خضار طازجة <وصف>', '/static/assets/onion.webp')
        rows = [
            ('ONION', 'public', *default, 1, 0, 1, 500, 150, '{}'),
            ('EXTERNAL', 'public', 'فواكه', '', 'https://outside.example/image.jpg', 1, 0, 1, 500, 150, '{}'),
            ('PIX', 'public', 'صور', '', '/media/'+'b'*32+'.webp', 1, 0, 1, 500, 150, '{}'),
            ('DRAFT', 'public', *default, 0, 0, 1, 500, 150, '{}'),
            ('UNPRICED', 'public', *default, 1, 0, 0, 500, 150, '{}'),
            ('SOLD', 'public', *default, 1, 0, 1, 500, 150, '{"stock":0}'),
            ('ARCHIVED', 'public', *default, 1, 1, 1, 500, 150, '{}'),
            ('HIDDEN-CAT', 'disabled', *default, 1, 0, 1, 500, 150, '{}'),
            ('ARCHIVED-CAT', 'archive', *default, 1, 0, 1, 500, 150, '{}'),
        ]
        conn.executemany('INSERT INTO products (id, cat, name, description, image, enabled, archived, price_approved, price_halalas, weight, options_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)', rows)
        self.db_calls = 0

        @contextmanager
        def db():
            self.db_calls += 1
            yield conn

        for name, value in {
            'db': db, 'archived_category_ids': lambda _: {'archive'},
            'ALLOW_CHECKOUT': True, 'PUBLIC_URL': 'https://leafreef.example'
        }.items():
            patcher = patch.object(main, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.client = TestClient(main.app)
        self.addCleanup(self.client.close)

    def tags(self, path):
        response = self.client.get(path, headers={'host': 'unexpected.example'})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('unexpected.example', response.text)
        return Metadata(response.text).tags, response.text

    def test_published_product_has_one_preview_and_a_clean_share_url(self):
        tags, html = self.tags('/?product=ONION&campaign=ignored')
        self.assertEqual(tags['og:title'], ['بصل "مجهّز" | ليف ريف'])
        self.assertEqual(tags['og:description'], ['خضار طازجة <وصف>'])
        self.assertIn('&lt;وصف&gt;', html)
        self.assertEqual(tags['og:image'], ['https://leafreef.example/static/assets/onion.webp'])
        self.assertEqual(tags['og:url'], ['https://leafreef.example/?product=ONION'])
        self.assertEqual(tags['canonical'], ['https://leafreef.example/'])
        self.assertEqual(self.db_calls, 1)

    def test_unknown_and_unlisted_products_use_the_homepage_preview(self):
        for product in ('INVALID', 'DRAFT', 'UNPRICED', 'SOLD', 'ARCHIVED', 'HIDDEN-CAT', 'ARCHIVED-CAT'):
            with self.subTest(product=product):
                tags, _ = self.tags('/?product='+product)
                self.assertEqual(tags['og:url'], ['https://leafreef.example/'])
                self.assertEqual(tags['og:title'], ['ليف ريف | خضار جاهزة للطبخ'])

    def test_only_supported_local_product_images_are_used(self):
        external, _ = self.tags('/?product=EXTERNAL')
        self.assertEqual(external['og:image'], ['https://leafreef.example/static/assets/storefront-share.jpg'])
        uploaded, _ = self.tags('/?product=PIX')
        self.assertEqual(uploaded['og:image'], ['https://leafreef.example/media/'+'b'*32+'.webp'])

    def test_product_share_falls_back_during_database_outage(self):
        with patch.object(main, 'db', side_effect=sqlite3.OperationalError):
            tags, html = self.tags('/?product=ONION')
        self.assertEqual(tags['og:url'], ['https://leafreef.example/'])
        self.assertIn('id="retryCatalog"', html)

    def test_open_home_preloads_first_saleable_product_image(self):
        _, html = self.tags('/')
        self.assertIn('<link rel="preload" as="image" href="/static/assets/onion-400.webp" fetchpriority="high">', html)
        self.assertNotIn('tomato-400.webp', html)

    def test_closed_preview_drops_home_product_preload(self):
        with patch.object(main, 'ALLOW_CHECKOUT', False):
            _, html = self.tags('/')
        self.assertNotIn('rel="preload" as="image"', html)

    def test_plain_homepage_and_closed_preview_avoid_product_reads(self):
        with patch.object(main.storefront_share, 'published_product') as published:
            self.tags('/')
            with patch.object(main, 'ALLOW_CHECKOUT', False):
                tags, _ = self.tags('/?product=ONION')
            published.assert_not_called()
        self.assertEqual(tags['robots'], ['noindex'])
        self.assertEqual(tags['og:url'], ['https://leafreef.example/'])
        # One config read renders the announcement bar server-side; no product read.
        self.assertEqual(self.db_calls, 2)


    def test_no_js_product_page_renders_facts_prices_and_contact_fallback(self):
        response = self.client.get('/product/ONION', headers={'host': 'unexpected.example'})
        self.assertEqual(response.status_code, 200)
        page = response.text
        self.assertNotIn('unexpected.example', page)
        self.assertIn('<noscript><article class="notice noscriptProduct"', page)
        self.assertIn('بصل &quot;مجهّز&quot;', page)
        self.assertIn('5.00 ر.س', page)
        self.assertIn('href="/contact"', page)
        self.assertIn('id="productState" role="status" hidden', page)
