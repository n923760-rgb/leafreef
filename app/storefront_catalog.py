"""Public storefront catalog response builder."""
import json
import re

from . import banners, database, storefront_appearance, subscriptions, transfer_accounts
from . import options as product_options


def build_catalog(conn, *, config, archived_category_ids, subscription_purchase_catalog,
                  valid_social_url, social_platforms,
                  allow_checkout, allow_live_payments, backend, payment_key, public_url):
    cfg = config(conn)
    archived = archived_category_ids(conn)
    cfg = config(conn)
    archived=archived_category_ids(conn)
    categories = [dict(r) for r in conn.execute('SELECT * FROM categories WHERE enabled=1 ORDER BY sort,id') if r['id'] not in archived]
    products = [dict(r) for r in conn.execute('SELECT * FROM products WHERE archived=0 AND enabled=1 ORDER BY sort')]
    zones = [dict(r) for r in conn.execute('SELECT * FROM zones WHERE enabled=1 ORDER BY city,district')]
    accounts=transfer_accounts.available(conn,cfg)
    banner_items=banners.public(conn)
    appearance=storefront_appearance.public_snapshot(conn)
    visible_ids = {c['id'] for c in categories}
    products = [p for p in products if p['cat'] in visible_ids]
    cities = [z for z in zones if not z['district']]
    offers=subscriptions.public(conn, products, cities)
    purchase_info=subscription_purchase_catalog(conn, cfg, accounts)
    for p in products:
        cfg_options = product_options.read_options(p)
        packages = product_options.package_options(p, cfg=cfg_options)
        # Tell the storefront whether the synthetic legacy default is valid, so
        # an unapproved/zero base price is never rendered as a selectable package.
        p['legacy_default'] = product_options.legacy_default_available(p, cfg_options)
        if not packages:
            p['_not_saleable'] = True
            continue
        # Unit cost is owner-only profitability data, never storefront data.
        cfg_options.pop('cost_halalas', None)
        cfg_options['variants'] = [{k: v for k, v in variant.items()
                                    if k != 'cost_halalas'}
                                   for variant in cfg_options['variants']
                                   if variant['enabled']]
        cfg_options['modifiers'] = [m for m in cfg_options['modifiers'] if m['enabled']]
        p['options'] = cfg_options
        if cfg_options.get('package_mode') == 'explicit':
            p['weight'] = packages[0]['weight']
            p['price_halalas'] = min(v['price_halalas'] for v in packages)
            p['price_approved'] = 1
        p.pop('options_json', None)
    products = [p for p in products if not p.pop('_not_saleable', False)]
    visible_product_ids = {p['id'] for p in products}
    active = cfg['shop_active']=='1' and allow_checkout
    # Public storefront copy is owner-editable; defaults retain the prior display.
    storefront = {
        'headline':cfg.get('storefront_headline', '').strip() or 'خضار مقطّعة، جاهزة للطبخ.',
        'subtitle':cfg.get('storefront_subtitle', '').strip() or 'نجهّز خضارك حسب اختيارك لتكون جاهزة لمطبخك.',
        'footnote':cfg.get('storefront_footnote', '').strip() or 'الصور توضيحية · تعليمات الحفظ على العبوة',
        'promo_title':cfg.get('storefront_promo_title', '').strip(),
        'promo_text':cfg.get('storefront_promo_text', '').strip(),
        'promo_enabled':cfg.get('storefront_promo_enabled')=='1' and bool(cfg.get('storefront_promo_title', '').strip()),
        'about':cfg.get('storefront_about','').strip(),
        'about_title':cfg.get('storefront_about_title','').strip(),
        'order_title':cfg.get('storefront_order_title','').strip(),
        'order_steps':cfg.get('storefront_order_steps','').splitlines(),
        'hero_photo_mode': 'none' if cfg.get('storefront_hero_photo_mode') == 'none' else 'legacy',
        'journey_title':cfg.get('storefront_journey_title','').strip(),
        'journey_steps':cfg.get('storefront_journey_steps','').splitlines(),
        'journey_enabled':cfg.get('storefront_journey_enabled')=='1',
        'social':{
            platform: url for platform in social_platforms
            if (url := cfg.get(f'storefront_{platform}_url','')) and valid_social_url(platform, url)
        },
        'delivery_policy':cfg.get('storefront_delivery_policy','').strip(),
        'returns_policy':cfg.get('storefront_returns_policy','').strip(),
        'privacy_policy':cfg.get('storefront_privacy_policy','').strip(),
        'terms':cfg.get('storefront_terms','').strip(),
        'featured_ids':[pid for pid in json.loads(cfg.get('storefront_featured_ids','[]')) if pid in visible_product_ids],
    }
    storefront.update(appearance)
    # Visibility is independent of the shop checkout gate; drafts are admin-only.
    return {**({'subscription_offers':offers} if offers and active and ((cfg['whatsapp_active']=='1' and re.fullmatch(r'9665[0-9]{8}',cfg['whatsapp'])) or purchase_info['enabled']) else {}),
            **({'subscription_purchase':purchase_info} if offers and active else {}), 'banners':banner_items, 'storefront':storefront, 'announcement':cfg.get('announcement_text','').strip() if cfg.get('announcement_enabled')=='1' else '', 'shop_active':active, 'categories':categories, 'products':products,
            'zones':zones, 'cities':cities, 'minimum_halalas':int(cfg['minimum_halalas']),
            'whatsapp_active':cfg['whatsapp_active']=='1' and bool(cfg['whatsapp']),
            'bank_active':cfg['bank_active']=='1' and bool(accounts),
            'transfer_accounts':accounts if active and cfg['bank_active']=='1' else [],
            'moyasar_active':backend not in database.NO_ELECTRONIC_PAYMENT_BACKENDS and cfg['moyasar_active']=='1' and bool(payment_key) and bool(public_url) and (not payment_key.startswith('sk_live_') or allow_live_payments),
            'moyasar_test_mode':payment_key.startswith('sk_test_'),
            'bank_details':{'name':accounts[0]['name'],'iban':accounts[0]['reference'],'owner':accounts[0]['owner']} if active and cfg['bank_active']=='1' and accounts and accounts[0]['kind']=='bank' else None,
            'shipping_note':'رسوم التوصيل حسب المدينة' if cfg['shipping_note']=='رسوم التوصيل حسب الحي' else cfg['shipping_note'],
            'contact_url':'https://wa.me/'+cfg['whatsapp'] if cfg['whatsapp_active']=='1' and re.fullmatch(r'9665[0-9]{8}',cfg['whatsapp']) else None}
