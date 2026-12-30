"""Owner-managed subscription offers; inquiry only, no orders or recurring charges."""
from typing import Annotated, Literal
import re

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from . import config_documents, options
from .subscription_agreements import recurring_delivery_limit

KEY = 'subscription_offers_v1'


class ContentLine(BaseModel):
    model_config = ConfigDict(extra='forbid')
    product_id: str = Field(min_length=3, max_length=40)
    variant_id: str = Field(pattern=r'^[A-Za-z0-9_-]{1,40}$')
    modifier_id: str = Field(default='', pattern=r'^[A-Za-z0-9_-]{0,40}$')
    quantity: int = Field(strict=True, ge=1, le=30)

    def key(self):
        return self.product_id, self.variant_id, self.modifier_id


class Selection(BaseModel):
    model_config = ConfigDict(extra='forbid')
    pick_count: int = Field(strict=True, ge=1, le=6)
    choices: list[ContentLine] = Field(min_length=1, max_length=24)


CityId = Annotated[str, Field(min_length=1, max_length=80)]
DeliveryMenu = Annotated[list[ContentLine], Field(min_length=1, max_length=12)]


class Plan(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    id: str = Field(pattern=r'^[a-zA-Z0-9_-]{1,40}$')
    name: str = Field(min_length=2, max_length=80)
    description: str = Field(min_length=2, max_length=400)
    cadence: Literal['daily', 'weekly', 'monthly']
    deliveries: int = Field(strict=True, ge=1, le=31)
    price_halalas: int = Field(strict=True, gt=0, le=1000000)
    delivery_included: bool = Field(strict=True)
    enabled: bool = Field(strict=True, default=False)
    purchase_type: Literal['one_time', 'recurring'] = 'one_time'
    badge: str = Field(default='', max_length=30)
    image: str = Field(default='', max_length=500)

    contents: list[ContentLine] = Field(default_factory=list, max_length=30)
    selection: Selection | None = None
    city_ids: list[CityId] = Field(default_factory=list, max_length=100)
    delivery_menus: list[DeliveryMenu] = Field(default_factory=list, max_length=31)

    @model_validator(mode='after')
    def validate_contents(self):
        if self.cadence == 'daily' and self.deliveries != 1:
            raise ValueError('بوكس اليوم يقبل توصيلة واحدة فقط')
        if self.cadence == 'weekly' and self.deliveries > recurring_delivery_limit(self.cadence):
            raise ValueError('Weekly plans allow at most seven deliveries')
        if self.image and not re.fullmatch(r'/(?:static/assets|media)/[A-Za-z0-9_.-]+\.(?:webp|jpg|jpeg|png)', self.image):
            raise ValueError('مسار صورة البوكس غير صالح')
        if len(self.city_ids) != len(set(self.city_ids)):
            raise ValueError('اختر كل مدينة مرة واحدة')
        lines = self.contents
        if self.selection:
            if self.selection.pick_count > len(self.selection.choices):
                raise ValueError('أضف خيارات بعدد الاختيارات المطلوبة على الأقل')
            lines = [*lines, *self.selection.choices]
        keys = {line.key() for line in lines}
        if len(lines) != len(keys):
            raise ValueError('لا تكرر نفس المنتج والعبوة والتجهيز في الباقة')
        if self.delivery_menus and len(self.delivery_menus) != self.deliveries:
            raise ValueError('أضف محتويات لكل توصيل في الفترة')
        for menu in self.delivery_menus:
            if len(keys | {line.key() for line in menu}) != len(keys) + len(menu):
                raise ValueError('لا تكرر المنتج والعبوة والتجهيز داخل التوصيل أو مع محتويات الباقة المشتركة')
        return self


class Offers(BaseModel):
    banner_enabled: bool = Field(strict=True, default=False)
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    enabled: bool = Field(strict=True, default=False)
    headline: str = Field(default='اشتراكات ليف ريف', min_length=2, max_length=80)
    description: str = Field(default='اختر باقة أسبوعية أو شهرية تناسب مطبخك.', min_length=2, max_length=300)
    plans: list[Plan] = Field(default_factory=list, max_length=20)

    @model_validator(mode='after')
    def validate_plans(self):
        if len({p.id for p in self.plans}) != len(self.plans):
            raise ValueError('Duplicate plan ID')
        if self.enabled and not any(p.enabled for p in self.plans):
            raise ValueError('Enable at least one plan before displaying offers')
        return self


def read(conn):
    doc = config_documents.read(conn, KEY)
    items = doc['items']
    if not isinstance(items, list) or len(items) > 1:
        raise ValueError('Invalid subscription offers document')
    offers = Offers.model_validate(items[0]) if items else Offers()
    return {'revision': doc['revision'], 'offers': offers.model_dump()}


def box_line_plan_id(line_id):
    """Return the plan id encoded in a cart line id (box-<plan_id>), or None."""
    if isinstance(line_id, str) and line_id.startswith('box-') and '|' not in line_id:
        return line_id[4:]
    return None


def cart_box(conn, plan_id):
    """Return a daily box plan that is explicitly eligible for normal cart checkout."""
    try:
        document = read(conn)
        offers = document['offers']
    except (ValueError, ValidationError, TypeError):
        return None
    if not offers['enabled']:
        return None
    plan = next((item for item in offers['plans'] if item['id'] == plan_id), None)
    if not plan or not plan['enabled'] or plan['cadence'] != 'daily' or plan['deliveries'] != 1:
        return None
    if plan.get('purchase_type', 'one_time') != 'one_time':
        return None
    if not plan.get('contents') and not plan.get('selection'):
        # Without defined contents or customer choices there is nothing to
        # verify or reserve against stock, so the box stays inquiry-only.
        return None
    return plan


def choices(products):
    result = []
    for product in products:
        cfg = options.read_options(product)
        for variant in options.package_options(product, include_unavailable=True, cfg=cfg):
            for mod in [None, *[m for m in cfg['modifiers'] if m['enabled'] and
                                (not m['variant_ids'] or variant['id'] in m['variant_ids'])]]:
                result.append({'product_id': product['id'], 'variant_id': variant['id'],
                               'modifier_id': mod['id'] if mod else '',
                               'label': product['name'] + ' · ' + variant['name'] + ' · ' +
                               str(variant['weight']) + ' ' + product['unit'] +
                               (' · ' + mod['name'] if mod else '')})
    return result


def resolve_line(line, products):
    product = products.get(line['product_id'])
    if not product:
        raise HTTPException(409, 'أحد منتجات الباقة غير متاح')
    modifier_ids = [line['modifier_id']] if line['modifier_id'] else []
    _, variant, mods = options.resolve(product, line['variant_id'], modifier_ids)
    return {'product_id': line['product_id'], 'variant_id': line['variant_id'],
            'modifier_id': line['modifier_id'],
            'name': product['name'], 'variant_name': variant['name'],
            'weight': variant['weight'], 'unit': product['unit'], 'quantity': line['quantity'],
            'modifiers': [m['name'] for m in mods]}


def resolve_selection(selection, products):
    choices = []
    for line in selection['choices']:
        try:
            choices.append(resolve_line(line, products))
        except HTTPException:
            continue
    if len(choices) < selection['pick_count']:
        raise HTTPException(409, 'الخيارات المتاحة أقل من العدد المطلوب للباقة')
    return {'pick_count': selection['pick_count'], 'choices': choices}


def update(conn, revision, offers, products, city_ids):
    before = read(conn)
    if before['revision'] != revision:
        raise HTTPException(409, 'تغيرت الباقات، حدّثها قبل الحفظ')
    value = offers.model_dump()
    previous_plans = {plan['id']: plan for plan in before['offers']['plans']}
    eligible = {p['id']: p for p in products}
    for plan in value['plans']:
        # Keep legacy inquiry-only plans readable and permit unrelated saves or
        # disabling them. New or modified plans must fit every recurring cycle.
        limit = 1 if plan['cadence'] == 'daily' else recurring_delivery_limit(plan['cadence'])
        if plan['deliveries'] > limit:
            previous = previous_plans.get(plan['id'])
            if previous is None or (plan != previous and plan != {**previous, 'enabled': False}):
                message = 'بوكس اليوم يقبل توصيلة واحدة فقط.' if plan['cadence'] == 'daily' else 'الباقة الشهرية تسمح بـ 28 توصيلة كحد أقصى لضمان جدولتها في جميع الشهور.'
                raise HTTPException(422, message)
        if set(plan['city_ids']) - city_ids:
            raise HTTPException(409, 'إحدى مدن الباقة غير موجودة في إعدادات التوصيل')
        if not plan['enabled']:
            continue
        selection = plan['selection']
        common = [*plan['contents'], *(selection['choices'] if selection else [])]
        for menu in [common, *plan['delivery_menus']]:
            for line in menu:
                resolve_line(line, eligible)
    if not config_documents.replace_items(conn, KEY, [value], before['revision']):
        raise HTTPException(409, 'تغيرت الباقات، حدّثها قبل الحفظ')
    return before, read(conn)


def public(conn, products, cities):
    # Invalid legacy/manual settings never break the normal product catalog.
    try:
        document = read(conn)
        offers = document['offers']
    except (ValueError, ValidationError, TypeError):
        return None
    if not offers['enabled']:
        return None
    plans = []
    eligible = {p['id']: p for p in products}
    active_city_ids = {city['id'] for city in cities}
    for plan in offers['plans']:
        covered_cities = active_city_ids.intersection(plan['city_ids'])
        if not plan['enabled'] or (plan['city_ids'] and not covered_cities):
            continue
        try:
            contents = [resolve_line(line, eligible) for line in plan['contents']]
            selection = resolve_selection(plan['selection'], eligible) if plan['selection'] else None
            delivery_menus = [[resolve_line(line, eligible) for line in menu]
                              for menu in plan['delivery_menus']]
        except (HTTPException, ValueError, KeyError, TypeError):
            continue
        visible = {k: v for k, v in plan.items() if k not in ('contents', 'selection', 'delivery_menus', 'city_ids')}
        if visible.get('purchase_type') == 'one_time':
            visible.pop('purchase_type', None)
        if not visible.get('badge'):
            visible.pop('badge', None)
        if not visible.get('image'):
            visible.pop('image', None)
        if (plan['cadence'] == 'daily' and plan['deliveries'] == 1
                and plan.get('purchase_type', 'one_time') == 'one_time'
                and (plan.get('contents') or plan.get('selection'))):
            visible['cart_enabled'] = True
        if contents:
            visible['contents'] = contents
        if selection:
            visible['selection'] = selection
        if delivery_menus:
            visible['delivery_menus'] = delivery_menus
        if covered_cities:
            visible['city_ids'] = sorted(covered_cities)
        plans.append(visible)
    if not plans:
        return None
    return {
        'revision': document['revision'],
        'headline': offers['headline'],
        'description': offers['description'],
        'mode': 'inquiry',
        'banner_enabled': offers['banner_enabled'],
        'plans': plans,
    }

