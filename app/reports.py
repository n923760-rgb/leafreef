"""Admin reports: sales, inventory, waste and profitability.

Definitions (documented for the owner, kept exact):
- Periods are Asia/Riyadh calendar days, inclusive on both ends.
- A sale is an order created in the period whose payment is genuinely
  confirmed (``payment_status='paid'``) and which was not cancelled.
  ``test_paid``, unpaid, expired/cancelled and fully refunded orders
  never count; a partial refund reduces revenue by the refunded amount.
- Product revenue is the frozen line total (discounts/shipping are
  reported at order level, not allocated to products).
- Profitability uses the frozen per-line cost snapshot. An unknown cost
  is reported as unknown (None), never as zero; the overall margin is
  only stated when every sold line has a known cost.
- Waste value uses the cost snapshot when known, else the sale price,
  and says which basis was used per row.
All money is integer halalas.
"""
import csv
import io
import json
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from . import options as product_options

RIYADH = ZoneInfo('Asia/Riyadh')


def period_bounds(from_date=None, to_date=None, *, today=None):
    """Return (from, to, start_utc_iso, end_utc_iso) for Riyadh days."""
    today = today or datetime.now(RIYADH).date()
    end_day = to_date or today
    start_day = from_date or (end_day - timedelta(days=29))
    if start_day > end_day:
        raise ValueError('تاريخ البداية بعد تاريخ النهاية')
    if (end_day - start_day).days > 366:
        raise ValueError('الفترة أطول من سنة')
    start = datetime(start_day.year, start_day.month, start_day.day,
                     tzinfo=RIYADH)
    end = datetime(end_day.year, end_day.month, end_day.day,
                   tzinfo=RIYADH) + timedelta(days=1)
    return (start_day, end_day, start.astimezone(timezone.utc).isoformat(),
            end.astimezone(timezone.utc).isoformat())


def _items(row):
    try:
        items = json.loads(row['items_json'])
    except (TypeError, ValueError):
        return []
    return [x for x in items if isinstance(x, dict)]


def _paid_orders(conn, start, end):
    return conn.execute(
        "SELECT o.*, CASE WHEN z.district='' THEN o.district ELSE z.city END "
        "AS zone_city FROM orders o LEFT JOIN zones z ON z.id=o.zone_id "
        "WHERE o.created>=? AND o.created<? AND o.payment_status='paid' "
        "AND o.fulfilment_status!='canceled' ORDER BY o.created,o.id",
        (start, end)).fetchall()


def _discounts(conn, order_ids):
    result = {}
    if not order_ids:
        return result
    placeholders = ','.join('?' for _ in order_ids)
    for row in conn.execute(
            "SELECT order_id,note FROM order_events WHERE "
            f"event_type='coupon_applied' AND order_id IN ({placeholders}) "
            'ORDER BY id', tuple(order_ids)):
        if row['order_id'] in result:
            continue
        try:
            note = json.loads(row['note'])
        except (TypeError, ValueError):
            continue
        result[row['order_id']] = (
            int(note.get('discount_halalas') or 0)
            + int(note.get('shipping_discount_halalas') or 0))
    return result


def sales_report(conn, from_date=None, to_date=None):
    start_day, end_day, start, end = period_bounds(from_date, to_date)
    orders = _paid_orders(conn, start, end)
    discounts = _discounts(conn, [o['id'] for o in orders])
    gross = sum(int(o['total']) for o in orders)
    refunds = sum(int(o['refunded_halalas'] or 0) for o in orders)
    revenue = gross - refunds
    by_product, by_city, by_method = {}, {}, {}
    for order in orders:
        city = order['delivery_city'] or order['zone_city'] or order['district']
        net = int(order['total']) - int(order['refunded_halalas'] or 0)
        for bucket, key in ((by_city, city), (by_method, order['method'])):
            entry = bucket.setdefault(key, {'key': key, 'orders': 0,
                                            'revenue_halalas': 0})
            entry['orders'] += 1
            entry['revenue_halalas'] += net
        for item in _items(order):
            key = (item.get('id'), item.get('variant_id', 'default'))
            entry = by_product.setdefault(key, {
                'product_id': key[0], 'variant_id': key[1],
                'name': item.get('name'), 'quantity': 0,
                'revenue_halalas': 0})
            entry['quantity'] += int(item.get('quantity') or 0)
            entry['revenue_halalas'] += int(item.get('line_halalas') or 0)
    count = len(orders)
    return {
        'from': start_day.isoformat(), 'to': end_day.isoformat(),
        'orders': count,
        'gross_halalas': gross, 'refunded_halalas': refunds,
        'revenue_halalas': revenue,
        'average_order_halalas': (revenue // count) if count else None,
        'subtotal_halalas': sum(int(o['subtotal']) for o in orders),
        'shipping_halalas': sum(int(o['shipping']) for o in orders),
        'discount_halalas': sum(discounts.values()),
        'by_product': sorted(by_product.values(),
                             key=lambda x: -x['revenue_halalas']),
        'by_city': sorted(by_city.values(), key=lambda x: -x['revenue_halalas']),
        'by_method': sorted(by_method.values(),
                            key=lambda x: -x['revenue_halalas']),
    }


def profitability_report(conn, from_date=None, to_date=None):
    start_day, end_day, start, end = period_bounds(from_date, to_date)
    orders = _paid_orders(conn, start, end)
    rows = {}
    known_revenue = known_cost = 0
    unknown_lines = unknown_quantity = 0
    for order in orders:
        for item in _items(order):
            quantity = int(item.get('quantity') or 0)
            line_revenue = int(item.get('line_halalas') or 0)
            cost = item.get('cost_halalas')
            key = (item.get('id'), item.get('variant_id', 'default'))
            entry = rows.setdefault(key, {
                'product_id': key[0], 'variant_id': key[1],
                'name': item.get('name'), 'quantity': 0,
                'revenue_halalas': 0, 'cost_halalas': 0,
                'known_quantity': 0, 'unknown_quantity': 0})
            entry['quantity'] += quantity
            entry['revenue_halalas'] += line_revenue
            if isinstance(cost, int):
                entry['cost_halalas'] += cost * quantity
                entry['known_quantity'] += quantity
                known_revenue += line_revenue
                known_cost += cost * quantity
            else:
                entry['unknown_quantity'] += quantity
                unknown_lines += 1
                unknown_quantity += quantity
    products = []
    for entry in rows.values():
        complete = entry['unknown_quantity'] == 0
        products.append({
            **entry,
            'cost_halalas': entry['cost_halalas'] if complete else None,
            'known_cost_halalas': entry['cost_halalas'],
            'margin_halalas': (entry['revenue_halalas'] - entry['cost_halalas']
                               if complete else None),
            'margin_percent': (
                round(100 * (entry['revenue_halalas'] - entry['cost_halalas'])
                      / entry['revenue_halalas'], 2)
                if complete and entry['revenue_halalas'] else None),
        })
    complete = unknown_lines == 0 and bool(orders)
    return {
        'from': start_day.isoformat(), 'to': end_day.isoformat(),
        'orders': len(orders),
        'known_revenue_halalas': known_revenue,
        'known_cost_halalas': known_cost,
        'known_margin_halalas': known_revenue - known_cost,
        'unknown_lines': unknown_lines,
        'unknown_quantity': unknown_quantity,
        # Overall margin only when nothing is unknown.
        'margin_halalas': (known_revenue - known_cost) if complete else None,
        'by_product': sorted(products, key=lambda x: -x['revenue_halalas']),
    }


def inventory_report(conn, from_date=None, to_date=None):
    start_day, end_day, start, end = period_bounds(from_date, to_date)
    current = []
    for product in conn.execute(
            'SELECT * FROM products WHERE archived=0 ORDER BY sort,id'):
        cfg = product_options.read_options(product)
        for package in product_options.package_options(
                product, include_unavailable=True, cfg=cfg):
            stock = package.get('stock')
            current.append({
                'product_id': product['id'], 'name': product['name'],
                'variant_id': package['id'],
                'variant_name': package.get('name'),
                'enabled': bool(product['enabled']),
                'tracked': stock is not None, 'stock': stock,
                'low': stock is not None and stock <= 5,
            })
        if not product_options.package_options(
                product, include_unavailable=True, cfg=cfg):
            current.append({
                'product_id': product['id'], 'name': product['name'],
                'variant_id': None, 'variant_name': None,
                'enabled': bool(product['enabled']),
                'tracked': False, 'stock': None, 'low': False,
                'no_saleable_package': True})
    movements = []
    by_reason = {}
    for row in conn.execute(
            "SELECT created,target,after_json,actor FROM audit_log "
            "WHERE action='inventory_adjusted' AND created>=? AND created<? "
            'ORDER BY id', (start, end)):
        try:
            after = json.loads(row['after_json'] or '{}')
        except (TypeError, ValueError):
            after = {}
        reason = after.get('reason') or 'unknown'
        delta = after.get('delta')
        movements.append({
            'created': row['created'], 'product_id': row['target'],
            'variant_id': after.get('variant_id'), 'reason': reason,
            'source': after.get('source'), 'order_id': after.get('order_id'),
            'delta': delta, 'stock_after': after.get('stock'),
            'actor': row['actor'] if 'actor' in row.keys() else None,
            'note': after.get('note', '')})
        entry = by_reason.setdefault(reason, {'reason': reason, 'movements': 0,
                                              'delta': 0})
        entry['movements'] += 1
        if isinstance(delta, int):
            entry['delta'] += delta
    return {
        'from': start_day.isoformat(), 'to': end_day.isoformat(),
        'current': current,
        'untracked_enabled': sum(1 for x in current
                                 if x['enabled'] and not x['tracked']),
        'low_stock': sum(1 for x in current if x['low']),
        'movements': movements,
        'by_reason': sorted(by_reason.values(), key=lambda x: x['reason']),
    }


def waste_report(conn, from_date=None, to_date=None):
    start_day, end_day, start, end = period_bounds(from_date, to_date)
    rows = []
    # Order waste: one waste_recorded event per order (idempotent).
    for event in conn.execute(
            "SELECT order_id,created,note,actor FROM order_events "
            "WHERE event_type='waste_recorded' AND created>=? AND created<? "
            'ORDER BY id', (start, end)):
        try:
            note = json.loads(event['note'])
        except (TypeError, ValueError):
            note = {}
        for item in note.get('items') or []:
            quantity = int(item.get('quantity') or 0)
            cost = item.get('cost_halalas')
            unit = item.get('unit_halalas')
            if isinstance(cost, int):
                value, basis = cost * quantity, 'cost'
            elif isinstance(unit, int):
                value, basis = unit * quantity, 'price'
            else:
                value, basis = None, 'unknown'
            rows.append({
                'created': event['created'], 'order_id': event['order_id'],
                'product_id': item.get('id'), 'name': item.get('name'),
                'variant_id': item.get('variant_id', 'default'),
                'quantity': quantity, 'value_halalas': value,
                'value_basis': basis, 'source': note.get('source'),
                'actor': event['actor'] if 'actor' in event.keys() else None})
    # Manual waste adjustments (no order): audit rows not tied to an order
    # event above, so order waste is never double-counted.
    for row in conn.execute(
            "SELECT created,target,after_json,actor FROM audit_log "
            "WHERE action='inventory_adjusted' AND created>=? AND created<? "
            'ORDER BY id', (start, end)):
        try:
            after = json.loads(row['after_json'] or '{}')
        except (TypeError, ValueError):
            continue
        if after.get('reason') != 'waste' or after.get('order_id'):
            continue
        delta = after.get('delta')
        rows.append({
            'created': row['created'], 'order_id': None,
            'product_id': row['target'], 'name': after.get('variant_name'),
            'variant_id': after.get('variant_id'),
            'quantity': abs(delta) if isinstance(delta, int) else None,
            'value_halalas': None, 'value_basis': 'unknown',
            'source': 'manual',
            'actor': row['actor'] if 'actor' in row.keys() else None})
    by_product = {}
    for row in rows:
        entry = by_product.setdefault(row['product_id'], {
            'product_id': row['product_id'], 'name': row['name'],
            'quantity': 0, 'value_halalas': 0, 'unknown_value_rows': 0})
        entry['quantity'] += row['quantity'] or 0
        if row['value_halalas'] is None:
            entry['unknown_value_rows'] += 1
        else:
            entry['value_halalas'] += row['value_halalas']
    return {
        'from': start_day.isoformat(), 'to': end_day.isoformat(),
        'rows': rows,
        'by_product': sorted(by_product.values(), key=lambda x: -x['quantity']),
        'total_quantity': sum(r['quantity'] or 0 for r in rows),
        'known_value_halalas': sum(r['value_halalas'] or 0 for r in rows),
        'unknown_value_rows': sum(1 for r in rows if r['value_halalas'] is None),
    }


REPORTS = {
    'sales': sales_report,
    'profitability': profitability_report,
    'inventory': inventory_report,
    'waste': waste_report,
}

_CSV_COLUMNS = {
    'sales': (['section', 'key', 'orders', 'quantity', 'revenue_halalas'],
              lambda r: (
                  [['summary', 'revenue', r['orders'], '',
                    r['revenue_halalas']],
                   ['summary', 'gross', r['orders'], '', r['gross_halalas']],
                   ['summary', 'refunded', '', '', r['refunded_halalas']],
                   ['summary', 'discount', '', '', r['discount_halalas']],
                   ['summary', 'average_order', r['orders'], '',
                    r['average_order_halalas']]]
                  + [['product', f"{x['product_id']}/{x['variant_id']} "
                      f"{x['name'] or ''}", '', x['quantity'],
                      x['revenue_halalas']] for x in r['by_product']]
                  + [['city', x['key'], x['orders'], '',
                      x['revenue_halalas']] for x in r['by_city']]
                  + [['method', x['key'], x['orders'], '',
                      x['revenue_halalas']] for x in r['by_method']])),
    'profitability': (
        ['product_id', 'variant_id', 'name', 'quantity', 'revenue_halalas',
         'cost_halalas', 'margin_halalas', 'margin_percent',
         'unknown_quantity'],
        lambda r: [[x['product_id'], x['variant_id'], x['name'],
                    x['quantity'], x['revenue_halalas'],
                    x['cost_halalas'] if x['cost_halalas'] is not None
                    else 'unknown',
                    x['margin_halalas'] if x['margin_halalas'] is not None
                    else 'unknown',
                    x['margin_percent'] if x['margin_percent'] is not None
                    else 'unknown',
                    x['unknown_quantity']] for x in r['by_product']]),
    'inventory': (
        ['section', 'created', 'product_id', 'name', 'variant_id', 'reason',
         'delta', 'stock', 'tracked', 'actor'],
        lambda r: (
            [['current', '', x['product_id'], x['name'], x['variant_id'],
              '', '', x['stock'], x['tracked'], ''] for x in r['current']]
            + [['movement', x['created'], x['product_id'], '',
                x['variant_id'], x['reason'], x['delta'], x['stock_after'],
                '', x['actor']] for x in r['movements']])),
    'waste': (
        ['created', 'order_id', 'product_id', 'name', 'variant_id',
         'quantity', 'value_halalas', 'value_basis', 'source', 'actor'],
        lambda r: [[x['created'], x['order_id'], x['product_id'], x['name'],
                    x['variant_id'], x['quantity'],
                    x['value_halalas'] if x['value_halalas'] is not None
                    else 'unknown',
                    x['value_basis'], x['source'], x['actor']]
                   for x in r['rows']]),
}


def _csv_cell(value):
    if value is None:
        return ''
    if isinstance(value, bool):
        return '1' if value else '0'
    text = str(value)
    # Neutralize spreadsheet formula injection in text cells; plain
    # negative numbers stay numeric.
    if text[:1] in ('=', '+', '@', '\t', '\r') or (
            text[:1] == '-' and not text[1:].replace('.', '', 1).isdigit()):
        return "'" + text
    return text


def report_csv(name, report) -> bytes:
    columns, rows_of = _CSV_COLUMNS[name]
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(columns)
    for row in rows_of(report):
        writer.writerow([_csv_cell(value) for value in row])
    # UTF-8 BOM so Excel renders Arabic correctly.
    return b'\xef\xbb\xbf' + buffer.getvalue().encode('utf-8')
