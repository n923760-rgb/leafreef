"""Optional sale variants and one preparation choice per order line.

Stock counts ready packages per variant, shared by all preparation choices.
Raw ingredients, batches and production capacity belong to the next inventory phase.
"""
import json
from fastapi import HTTPException
from pydantic import BaseModel, Field, field_validator
from typing import Literal


class Variant(BaseModel):
    id: str = Field(pattern=r'^[A-Za-z0-9_-]{1,40}$')
    name: str = Field(min_length=2, max_length=60)
    weight: int = Field(ge=1, le=50000)
    price_halalas: int = Field(ge=1, le=10000000)
    enabled: bool = False
    stock: int | None = Field(default=None, ge=0, le=1000000)
    # Optional unit cost for profitability; None means unknown, never zero.
    cost_halalas: int | None = Field(default=None, ge=0, le=10000000)

    @field_validator('name')
    @classmethod
    def clean_name(cls, v):
        if len(v.strip()) < 2:
            raise ValueError('اسم الخيار غير صالح')
        return v.strip()


class Modifier(BaseModel):
    id: str = Field(pattern=r'^[A-Za-z0-9_-]{1,40}$')
    name: str = Field(min_length=2, max_length=60)
    extra_halalas: int = Field(ge=0, le=1000000)
    enabled: bool = False
    variant_ids: list[str] = Field(default_factory=list, max_length=9)

    @field_validator('name')
    @classmethod
    def clean_name(cls, v):
        return Variant.clean_name(v)


class Options(BaseModel):
    revision: int = Field(ge=0)
    package_mode: Literal['legacy', 'explicit'] = 'legacy'
    stock: int | None = Field(default=None, ge=0, le=1000000)
    # Cost of the legacy base package; explicit packages carry their own.
    cost_halalas: int | None = Field(default=None, ge=0, le=10000000)
    variants: list[Variant] = Field(default_factory=list, max_length=8)
    modifiers: list[Modifier] = Field(default_factory=list, max_length=8)


def init_schema(conn):
    cols = {r['name'] for r in conn.execute('PRAGMA table_info(products)')}
    if 'options_json' not in cols:
        conn.execute("ALTER TABLE products ADD COLUMN options_json TEXT NOT NULL DEFAULT '{}'")
    conn.execute('''CREATE TABLE IF NOT EXISTS stock_reservations (
        order_id TEXT NOT NULL REFERENCES orders(id), product_id TEXT NOT NULL REFERENCES products(id),
        variant_id TEXT NOT NULL, quantity INTEGER NOT NULL CHECK(quantity>0),
        state TEXT NOT NULL DEFAULT 'held' CHECK(state IN ('held','released','consumed')),
        PRIMARY KEY(order_id,product_id,variant_id))''')


def read_options(p):
    raw = p.get('options_json', '{}') if isinstance(p, dict) else p['options_json']
    value = {'revision': 0, 'stock': None, 'cost_halalas': None, 'variants': [], 'modifiers': [], **json.loads(raw or '{}')}
    if 'package_mode' in value and value['package_mode'] not in ('legacy', 'explicit'):
        # Fail closed: an unknown mode must never expose a synthetic default.
        value['package_mode'] = 'explicit'
    return value


def _value(product, key):
    if isinstance(product, dict):
        return product.get(key)
    return product[key]


def legacy_default_available(product, cfg=None):
    """The synthetic legacy default is valid only with an approved, positive price."""
    cfg = read_options(product) if cfg is None else cfg
    if cfg.get('package_mode') == 'explicit':
        return False
    price = _value(product, 'price_halalas')
    return bool(_value(product, 'price_approved')) and bool(price) and price > 0


def package_options(product, include_unavailable=False, *, cfg=None):
    """Return saleable packages; callers may reuse an already parsed options document."""
    cfg = read_options(product) if cfg is None else cfg
    variants = [v for v in cfg['variants'] if v.get('enabled') and v.get('price_halalas', 0) > 0]
    if not include_unavailable:
        variants = [v for v in variants if v.get('stock') != 0]
    if cfg.get('package_mode') == 'explicit':
        return variants
    price = _value(product, 'price_halalas')
    legacy = {'id': 'default', 'name': 'العبوة الأساسية', 'weight': _value(product, 'weight'),
              'price_halalas': price, 'stock': cfg.get('stock'),
              'cost_halalas': cfg.get('cost_halalas')}
    if (_value(product, 'enabled') and legacy_default_available(product, cfg)
            and (include_unavailable or legacy['stock'] != 0)):
        return [legacy, *variants]
    return variants


def has_sale_option(product, options=None):
    candidate = dict(product)
    if options is not None:
        candidate['options_json'] = json.dumps(options, ensure_ascii=False)
    return bool(package_options(candidate))


def write_options(conn, pid, cfg):
    cfg['revision'] += 1
    conn.execute('UPDATE products SET options_json=? WHERE id=?', (json.dumps(cfg, ensure_ascii=False), pid))


def configure(conn, pid, current, value):
    old = read_options(current)
    if value.revision != old['revision']:
        raise HTTPException(409, 'تغيرت الخيارات أو كمياتها؛ افتح المنتج من جديد قبل الحفظ')
    cfg = value.model_dump()
    ids = [v['id'] for v in cfg['variants']]
    id_set = set(ids)
    mids = [m['id'] for m in cfg['modifiers']]
    if 'default' in ids or len(set(ids)) != len(ids) or len(set(mids)) != len(mids):
        raise HTTPException(400, 'رموز الخيارات مكررة أو محجوزة')
    for group in ('variants', 'modifiers'):
        if not {v['id'] for v in old[group]} <= {v['id'] for v in cfg[group]}:
            raise HTTPException(409, 'عطّل الخيار بدل حذفه لحفظ سجلات المخزون والطلبات')
    allowed_targets = id_set | ({'default'} if cfg.get('package_mode') == 'legacy' else set())
    for m in cfg['modifiers']:
        if not set(m['variant_ids']) <= allowed_targets:
            raise HTTPException(400, 'خيار تجهيز مرتبط بعبوة غير موجودة')
    stock_ids = id_set | (set() if cfg.get('package_mode') == 'explicit' else {'default'})
    for vid in stock_ids:
        stock = cfg['stock'] if vid == 'default' else next(v['stock'] for v in cfg['variants'] if v['id'] == vid)
        if stock is None and conn.execute("SELECT 1 FROM stock_reservations WHERE product_id=? AND variant_id=? AND state='held'", (pid, vid)).fetchone():
            raise HTTPException(409, 'لا يمكن إلغاء تتبع كمية عبوة لها حجوزات معلقة')
    write_options(conn, pid, cfg)


def availability_changed(message):
    return HTTPException(409, {'code': 'availability_changed', 'message': message})


def resolve(p, variant_id='default', modifier_ids=()):
    cfg = read_options(p)
    if variant_id == 'default':
        if cfg.get('package_mode') == 'explicit':
            raise HTTPException(409, 'اختر عبوة مكوّنة لهذا المنتج')
        if not legacy_default_available(p, cfg):
            # An unapproved, zero or missing base price must never resolve as a
            # synthetic default for display, quote or checkout.
            raise HTTPException(409, 'العبوة الأساسية غير معتمدة')
        variant = dict(id='default', name='العبوة الأساسية', weight=p['weight'], price_halalas=p['price_halalas'], stock=cfg['stock'], cost_halalas=cfg.get('cost_halalas'))
    else:
        variant = next((v for v in cfg['variants'] if v['id'] == variant_id and v['enabled'] and v['price_halalas'] > 0), None)
        if not variant:
            raise HTTPException(409, 'العبوة المختارة غير متاحة')
    mods = []
    for mid in modifier_ids:
        m = next((m for m in cfg['modifiers'] if m['id'] == mid and m['enabled']), None)
        if not m or (m['variant_ids'] and variant_id not in m['variant_ids']):
            raise HTTPException(409, 'طريقة التجهيز غير متاحة لهذه العبوة')
        mods.append(m)
    return cfg, variant, mods


def resolve_priced_line(p, line):
    """Resolve and validate the server price without changing inventory."""
    try:
        cfg, variant, mods = resolve(p, line.variant_id, line.modifier_ids)
    except HTTPException as error:
        if error.status_code != 409:
            raise
        raise availability_changed(error.detail) from None
    unit_price = variant['price_halalas'] + sum(m['extra_halalas'] for m in mods)
    if line.expected_unit_halalas is not None and line.expected_unit_halalas != unit_price:
        raise HTTPException(409, {'code': 'price_changed', 'message': 'تغير السعر؛ راجع السلة واعتمد السعر الجديد قبل الطلب'})
    return cfg, variant, mods, unit_price


def reserve(conn, p, line):
    # Never trust a possibly stale caller-held row: re-read inside the
    # caller's transaction so two lines for one variant (e.g. different
    # preparation choices) always see each other's reservation.
    fresh = conn.execute('SELECT * FROM products WHERE id=?', (p['id'],)).fetchone()
    if fresh is not None:
        p = fresh
    cfg, variant, mods, unit_price = resolve_priced_line(p, line)
    tracked = variant['stock'] is not None
    if tracked:
        if variant['stock'] < line.quantity:
            raise availability_changed('الكمية المطلوبة غير متوفرة للعبوة المختارة')
        if line.variant_id == 'default':
            cfg['stock'] -= line.quantity
        else:
            variant['stock'] -= line.quantity
        write_options(conn, p['id'], cfg)
    return {'id': p['id'], 'name': p['name'], 'weight': variant['weight'], 'unit': p['unit'],
            'variant_id': variant['id'], 'variant_name': variant['name'],
            'base_halalas': variant['price_halalas'],
            'modifiers': [{'id': m['id'], 'name': m['name'], 'extra_halalas': m['extra_halalas']} for m in mods],
            'quantity': line.quantity, 'unit_halalas': unit_price, 'line_halalas': unit_price * line.quantity,
            # Frozen cost snapshot (None = unknown) for profitability.
            'cost_halalas': variant.get('cost_halalas'),
            'stock_tracked': tracked}


def save_reservations(conn, oid, lines):
    for line in lines:
        if line['stock_tracked']:
            conn.execute('''INSERT INTO stock_reservations(order_id,product_id,variant_id,quantity)
                VALUES (?,?,?,?) ON CONFLICT(order_id,product_id,variant_id)
                DO UPDATE SET quantity=stock_reservations.quantity+excluded.quantity''',
                (oid, line['id'], line['variant_id'], line['quantity']))


def finish_reservations(conn, oid, restore=False):
    holds = conn.execute("SELECT * FROM stock_reservations WHERE order_id=? AND state='held'", (oid,)).fetchall()
    for hold in holds:
        if restore:
            p = conn.execute('SELECT * FROM products WHERE id=?', (hold['product_id'],)).fetchone()
            cfg = read_options(p)
            if hold['variant_id'] == 'default':
                cfg['stock'] += hold['quantity']
            else:
                v = next(v for v in cfg['variants'] if v['id'] == hold['variant_id'])
                v['stock'] += hold['quantity']
            write_options(conn, p['id'], cfg)
        conn.execute('UPDATE stock_reservations SET state=? WHERE order_id=? AND product_id=? AND variant_id=?',
                     ('released' if restore else 'consumed', oid, hold['product_id'], hold['variant_id']))
