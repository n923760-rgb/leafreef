"""Public storefront SEO documents (robots, sitemap, llms.txt)."""
from html import escape
import json

from pydantic import ValidationError

from . import banners, subscriptions
from . import options as product_options

BASE_PATHS = ['', 'about', 'how-we-prepare', 'delivery', 'contact', 'policies', 'privacy', 'terms']


def robots_text(url, allow_checkout):
    text = 'User-agent: *\nAllow: /\n'
    if url and allow_checkout:
        text += f'Sitemap: {url}sitemap.xml\n'
    return text


def sitemap_paths(conn, *, archived, cfg):
    paths = list(BASE_PATHS)
    rows = conn.execute(
        'SELECT p.* FROM products p JOIN categories c ON c.id=p.cat '
        'WHERE p.enabled=1 AND p.archived=0 AND c.enabled=1 ORDER BY p.sort').fetchall()
    product_paths = []
    visible_products = set()
    visible_categories = []
    for row in rows:
        # Match /product/<id>: archived categories and products without
        # a saleable package are not published pages and must stay out
        # of the sitemap.
        if row['cat'] in archived or not product_options.package_options(row):
            continue
        product_paths.append(f"product/{row['id']}")
        visible_products.add(row['id'])
        if row['cat'] not in visible_categories:
            visible_categories.append(row['cat'])
    if visible_categories:
        places = ','.join('?' for _ in visible_categories)
        rows = conn.execute(
            f'SELECT id FROM categories WHERE enabled=1 AND id IN ({places}) '
            'ORDER BY sort, id', visible_categories).fetchall()
        for row in rows:
            if row['id'] not in archived:
                paths.append(f"category/{row['id']}")
    paths.extend(product_paths)
    plans = []
    try:
        offers_doc = subscriptions.read(conn)
        doc_offers = offers_doc.get('offers') or {}
        if doc_offers.get('enabled'):
            plans = [plan for plan in doc_offers.get('plans', []) if plan.get('enabled')]
    except (ValueError, ValidationError, TypeError):
        plans = []
    try:
        featured = json.loads(cfg.get('storefront_featured_ids', '[]') or '[]')
    except (TypeError, ValueError):
        featured = []
    has_banners = bool(banners.public(conn))
    has_promo = (cfg.get('storefront_promo_enabled') == '1'
                 and bool(cfg.get('storefront_promo_title', '').strip()))
    has_featured = any(pid in visible_products for pid in featured if isinstance(pid, str))
    if plans:
        paths.append('boxes')
        for plan in plans:
            paths.append(f"boxes/{plan['id']}")
    if plans or has_banners or has_promo or has_featured:
        paths.append('offers')
    return list(dict.fromkeys(paths))


def sitemap_xml(url, paths):
    entries = ''.join(f'<url><loc>{escape(url + path, quote=True)}</loc></url>' for path in paths)
    return ('<?xml version="1.0" encoding="UTF-8"?>'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            f'{entries}</urlset>')


def llms_text(url):
    base = url.rstrip('/') if url else ''
    def link(path, label):
        return f'- [{label}]({base}/{path})' if base else f'- {label}: /{path}'
    lines = [
        '# Leaf Reef (ليف ريف)',
        '',
        '> متجر خضار مقطّعة ومجهّزة للطبخ في أبها وخميس مشيط، السعودية. الطلب عبر واتساب أو التحويل البنكي وقت المراجعة.',
        '',
        '## صفحات مهمة',
        link('#catalogStart', 'المنتجات'),
        link('offers', 'العروض'),
        link('boxes', 'بوكسات ليف ريف'),
        link('delivery', 'التوصيل والمدن'),
        link('policies', 'السياسات'),
        link('privacy', 'سياسة الخصوصية'),
        link('terms', 'الشروط والأحكام'),
        link('contact', 'التواصل'),
        '',
        '## ملاحظات',
        '- الأسعار بالريال السعودي وتظهر تفاصيل العبوات في صفحة كل منتج.',
        '- الأسعار والتوفر قابلان للتغيير؛ الاعتماد على صفحة المنتج أو واجهة `/api/catalog` هو الأدق.',
        '- البحث متاح عبر `/search?q=...`، ولكل منتج رابط ثابت `/product/<id>`.',
    ]
    return '\n'.join(lines) + '\n'
