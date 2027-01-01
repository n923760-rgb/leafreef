"""Server-side launch readiness and saved-configuration review.

Configuration status only: never expose credentials or claim operational approval.
"""
import os
import re

from . import database, delivery, subscriptions
from . import options as product_options
from . import transfer_accounts


def electronic_payment_status(backend, payment_key, public_url, allow_live_payments):
    if backend == 'postgres-manual':
        return 'manual_backend'
    if backend == 'postgres-preview':
        return 'preview_backend'
    if not payment_key or not public_url:
        return 'missing_configuration'
    if payment_key.startswith('sk_live_'):
        return 'live_configured' if allow_live_payments else 'live_blocked'
    if payment_key.startswith('sk_test_'):
        return 'test_configured'
    return 'unknown_configuration'


def launch_counts(conn, cfg, archived, zones, *, payment_status):
    visible = {r['id'] for r in conn.execute(
        'SELECT id FROM categories WHERE enabled=1') if r['id'] not in archived}
    counts = {'saleable': 0, 'hidden': 0, 'unpriced': 0, 'out_of_stock': 0,
              'missing_description': 0, 'missing_image': 0, 'untracked': 0}
    saleable_categories = set()
    subscription_products = []
    for product in conn.execute(
            'SELECT * FROM products WHERE archived=0 AND enabled=1'):
        if product['cat'] not in visible:
            counts['hidden'] += 1
            continue
        subscription_products.append(dict(product))
        product_options_doc = product_options.read_options(product)
        packages = product_options.package_options(
            product, include_unavailable=True, cfg=product_options_doc)
        if any(package.get('stock') is None for package in packages):
            counts['untracked'] += 1
        if not packages:
            counts['unpriced'] += 1
        elif not product_options.package_options(product, cfg=product_options_doc):
            counts['out_of_stock'] += 1
        else:
            counts['saleable'] += 1
            saleable_categories.add(product['cat'])
            if not (product['description'] or '').strip():
                counts['missing_description'] += 1
            if not product['image']:
                counts['missing_image'] += 1
    counts['empty_visible_categories'] = len(visible - saleable_categories)
    methods = []
    if cfg.get('whatsapp_active') == '1' and re.fullmatch(
            r'9665[0-9]{8}', cfg.get('whatsapp', '')):
        methods.append('whatsapp')
    if cfg.get('bank_active') == '1' and (
            transfer_accounts.available(conn, cfg) or cfg.get('bank_iban')):
        methods.append('bank')
    if cfg.get('moyasar_active') == '1' and payment_status == 'live_configured':
        methods.append('moyasar')
    counts['methods'] = methods
    counts['enabled_zones'] = sum(1 for z in zones if z['enabled'])
    counts['subscription_products'] = subscription_products
    return counts


def launch_blockers(conn, cfg, archived, zones, *, payment_status):
    counts = launch_counts(conn, cfg, archived, zones, payment_status=payment_status)
    checks = [
        ('no_saleable_products', 'لا يوجد منتج قابل للبيع', counts['saleable'] == 0, 0),
        ('unpriced_enabled_products', 'منتجات مفعّلة بلا سعر معتمد', counts['unpriced'] > 0, counts['unpriced']),
        ('hidden_enabled_products', 'منتجات مفعّلة في أقسام مخفية', counts['hidden'] > 0, counts['hidden']),
        ('no_delivery_zones', 'لا توجد مناطق توصيل مفعّلة', counts['enabled_zones'] == 0, 0),
        ('no_payment_method', 'لا توجد طريقة طلب أو دفع مهيأة', not counts['methods'], 0),
        ('missing_delivery_policy', 'سياسة التوصيل غير محفوظة', not cfg.get('storefront_delivery_policy', '').strip(), 0),
        ('missing_returns_policy', 'سياسة الاسترجاع غير محفوظة', not cfg.get('storefront_returns_policy', '').strip(), 0),
        ('missing_privacy_policy', 'سياسة الخصوصية غير محفوظة', not cfg.get('storefront_privacy_policy', '').strip(), 0),
        ('missing_terms', 'الشروط والأحكام غير محفوظة', not cfg.get('storefront_terms', '').strip(), 0),
        ('missing_description', 'منتجات قابلة للبيع بلا وصف', counts['missing_description'] > 0, counts['missing_description']),
        ('missing_image', 'منتجات قابلة للبيع بلا صورة', counts['missing_image'] > 0, counts['missing_image']),
    ]
    return [{'code': code, 'label': label, 'count': count}
            for code, label, blocked, count in checks if blocked]


def launch_review(conn, cfg, archived, zones, *, payment_status, allow_checkout, backend,
                  purchase_gate, complete_gate):
    counts = launch_counts(conn, cfg, archived, zones, payment_status=payment_status)
    methods = counts['methods']
    subscription_cities_active = [z for z in zones if z['enabled'] and not z['district']]
    offers = subscriptions.public(conn, counts['subscription_products'],
                                  subscription_cities_active)
    subscription_plans = offers['plans'] if offers else []
    subscription_read = (backend in database.POSTGRES_BACKENDS
                         and os.getenv('LEAFREEF_ALLOW_SUBSCRIPTION_ADMIN_READ', '0') == '1')
    subscription_write = subscription_read and os.getenv('LEAFREEF_ALLOW_SUBSCRIPTION_ADMIN_WRITE', '0') == '1'
    delivery_document = delivery.parse_document(cfg.get(delivery.KEY))
    enabled_cities = {delivery.normalize_city(z['city']) for z in zones if z['enabled']}
    cities_using_defaults = sum(1 for city in enabled_cities if city not in delivery_document)
    return {
        'delivery_schedule_saved': bool(enabled_cities) and not cities_using_defaults,
        'cities_using_default_delivery_schedule': cities_using_defaults,
        'subscription_review': {
            'weekly_offers': sum(p['cadence'] == 'weekly' for p in subscription_plans),
            'monthly_offers': sum(p['cadence'] == 'monthly' for p in subscription_plans),
            'active_cities': len(subscription_cities_active),
            'inquiry_visible': bool(subscription_plans and subscription_cities_active and allow_checkout
                                    and cfg['shop_active'] == '1' and 'whatsapp' in methods),
            'admin_read': subscription_read,
            'enrollment': subscription_write,
            'activation': subscription_write and os.getenv('LEAFREEF_ALLOW_SUBSCRIPTION_ACTIVATION', '0') == '1',
            'collection': subscription_write and os.getenv('LEAFREEF_ALLOW_SUBSCRIPTION_COLLECTION', '0') == '1',
            'renewal': subscription_write and os.getenv('LEAFREEF_ALLOW_SUBSCRIPTION_RENEWAL', '0') == '1',
            'delivery': subscription_write and os.getenv('LEAFREEF_ALLOW_SUBSCRIPTION_DELIVERY_OPERATIONS', '0') == '1',
            'purchase': purchase_gate(),
            'customer_link': purchase_gate() or complete_gate(),
        },
        'saleable_products': counts['saleable'],
        'hidden_enabled_products': counts['hidden'],
        'unpriced_enabled_products': counts['unpriced'],
        'out_of_stock_enabled_products': counts['out_of_stock'],
        'missing_description_products': counts['missing_description'],
        'missing_image_products': counts['missing_image'],
        'empty_visible_categories': counts['empty_visible_categories'],
        'untracked_enabled_products': counts['untracked'],
        'launch_blockers': launch_blockers(conn, cfg, archived, zones, payment_status=payment_status),
        'enabled_delivery_zones': counts['enabled_zones'],
        'configured_methods': methods,
        'delivery_policy_saved': bool(cfg.get('storefront_delivery_policy', '').strip()),
        'returns_policy_saved': bool(cfg.get('storefront_returns_policy', '').strip()),
        'privacy_policy_saved': bool(cfg.get('storefront_privacy_policy', '').strip()),
        'terms_saved': bool(cfg.get('storefront_terms', '').strip()),
        'checkout_gate_open': allow_checkout,
        'shop_active_saved': cfg['shop_active'] == '1',
    }
