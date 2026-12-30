"""Shared checkout eligibility rules for quote and order creation.

All database access uses the caller's transaction. No stock mutations here.
"""
from fastapi import HTTPException


def delivery_zone(conn, zone_id):
    zone = conn.execute('SELECT * FROM zones WHERE id=? AND enabled=1', (zone_id,)).fetchone()
    if not zone:
        raise HTTPException(400, 'اختر منطقة توصيل متاحة')
    return zone


def purchasable_product(conn, product_id, archived_categories):
    from . import options as product_options
    product = conn.execute(
        'SELECT p.* FROM products p JOIN categories c ON c.id=p.cat '
        'WHERE p.id=? AND p.enabled=1 AND p.archived=0 AND c.enabled=1',
        (product_id,),
    ).fetchone()
    if (not product or product['cat'] in archived_categories
            or not product_options.has_sale_option(dict(product))):
        raise product_options.availability_changed('هناك منتج غير متاح أو لم يحدد سعره')
    return product


def require_minimum(subtotal, cfg):
    if subtotal < int(cfg['minimum_halalas']):
        raise HTTPException(409, 'الطلب أقل من الحد الأدنى')


def priced_amounts(conn, coupon_code, subtotal, zone, cfg, shipping_halalas=None,
                   phone_normalized=None):
    """Shared server-side minimum, delivery fee and coupon calculation.

    Quote has no phone, so the per-phone coupon limit is enforced only at
    order creation, inside the same transaction that records the use.
    """
    from . import coupons
    require_minimum(subtotal, cfg)
    fee = zone['fee_halalas'] if shipping_halalas is None else shipping_halalas
    return coupons.quote(conn, coupon_code, subtotal, fee,
                         phone_normalized=phone_normalized)
