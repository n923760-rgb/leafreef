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
    product = conn.execute(
        'SELECT p.* FROM products p JOIN categories c ON c.id=p.cat '
        'WHERE p.id=? AND p.enabled=1 AND p.archived=0 AND c.enabled=1',
        (product_id,),
    ).fetchone()
    if (not product or product['cat'] in archived_categories
            or product['price_halalas'] is None or product['price_halalas'] <= 0
            or not product['price_approved']):
        raise HTTPException(409, 'هناك منتج غير متاح أو لم يحدد سعره')
    return product


def require_minimum(subtotal, cfg):
    if subtotal < int(cfg['minimum_halalas']):
        raise HTTPException(409, 'الطلب أقل من الحد الأدنى')
