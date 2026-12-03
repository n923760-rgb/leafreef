"""Owner-managed subscription offers; inquiry only, no orders or recurring charges."""
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from . import config_documents, options

KEY = 'subscription_offers_v1'


class ContentLine(BaseModel):
    model_config = ConfigDict(extra='forbid')
    product_id: str = Field(min_length=3, max_length=40)
    variant_id: str = Field(pattern=r'^[A-Za-z0-9_-]{1,40}
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    id: str = Field(pattern=r'^[a-zA-Z0-9_-]{1,40}$')
    name: str = Field(min_length=2, max_length=80)
    description: str = Field(min_length=2, max_length=400)
    cadence: Literal['weekly', 'monthly']
    deliveries: int = Field(strict=True, ge=1, le=31)
    price_halalas: int = Field(strict=True, gt=0, le=1000000)
    delivery_included: bool = Field(strict=True)
    enabled: bool = Field(strict=True, default=False)

    contents: list[ContentLine] = Field(default_factory=list, max_length=30)

    @model_validator(mode='after')
    def weekly_limit(self):
        if self.cadence == 'weekly' and self.deliveries > 7:
            raise ValueError('Weekly plans allow at most seven deliveries')
        keys = [(x.product_id, x.variant_id, x.modifier_id) for x in self.contents]
        if len(keys) != len(set(keys)):
            raise ValueError('Duplicate content line')
        return self


class Offers(BaseModel):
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


def resolve_contents(plan, products):
    rows = []
    for line in plan['contents']:
        product = products.get(line['product_id'])
        if not product:
            raise HTTPException(409, 'أحد منتجات الباقة غير متاح')
        _, variant, mods = options.resolve(product, line['variant_id'],
                                           [line['modifier_id']] if line['modifier_id'] else [])
        rows.append({'name': product['name'], 'variant_name': variant['name'],
                     'weight': variant['weight'], 'unit': product['unit'], 'quantity': line['quantity'],
                     'modifiers': [m['name'] for m in mods]})
    return rows


def update(conn, revision, offers, products):
    before = read(conn)
    if before['revision'] != revision:
        raise HTTPException(409, 'تغيرت الباقات، حدّثها قبل الحفظ')
    value = offers.model_dump()
    eligible = {p['id']: p for p in products}
    for plan in value['plans']:
        if plan['enabled']:
            resolve_contents(plan, eligible)
    config_documents.write_items(conn, KEY, [value])
    return before, read(conn)


def public(conn, products):
    # Invalid legacy/manual settings never break the normal product catalog.
    try:
        offers = read(conn)['offers']
    except (ValueError, ValidationError, TypeError):
        return None
    if not offers['enabled']:
        return None
    plans = []
    eligible = {p['id']: p for p in products}
    for plan in offers['plans']:
        if not plan['enabled']:
            continue
        try:
            contents = resolve_contents(plan, eligible)
        except (HTTPException, ValueError, KeyError, TypeError):
            continue
        visible = {k: v for k, v in plan.items() if k != 'contents'}
        if contents:
            visible['contents'] = contents
        plans.append(visible)
    if not plans:
        return None
    return {
        'headline': offers['headline'],
        'description': offers['description'],
        'mode': 'inquiry',
        'plans': plans,
    }
)
    modifier_id: str = Field(default='', pattern=r'^[A-Za-z0-9_-]{0,40}
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    id: str = Field(pattern=r'^[a-zA-Z0-9_-]{1,40}$')
    name: str = Field(min_length=2, max_length=80)
    description: str = Field(min_length=2, max_length=400)
    cadence: Literal['weekly', 'monthly']
    deliveries: int = Field(strict=True, ge=1, le=31)
    price_halalas: int = Field(strict=True, gt=0, le=1000000)
    delivery_included: bool = Field(strict=True)
    enabled: bool = Field(strict=True, default=False)

    @model_validator(mode='after')
    def weekly_limit(self):
        if self.cadence == 'weekly' and self.deliveries > 7:
            raise ValueError('Weekly plans allow at most seven deliveries')
        return self


class Offers(BaseModel):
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


def update(conn, revision, offers):
    before = read(conn)
    if before['revision'] != revision:
        raise HTTPException(409, 'تغيرت الباقات، حدّثها قبل الحفظ')
    config_documents.write_items(conn, KEY, [offers.model_dump()])
    return before, read(conn)


def public(conn):
    # Invalid legacy/manual settings never break the normal product catalog.
    try:
        offers = read(conn)['offers']
    except (ValueError, ValidationError, TypeError):
        return None
    if not offers['enabled']:
        return None
    return {
        'headline': offers['headline'],
        'description': offers['description'],
        'mode': 'inquiry',
        'plans': [p for p in offers['plans'] if p['enabled']],
    }
)
    quantity: int = Field(strict=True, ge=1, le=30)


class Plan(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    id: str = Field(pattern=r'^[a-zA-Z0-9_-]{1,40}$')
    name: str = Field(min_length=2, max_length=80)
    description: str = Field(min_length=2, max_length=400)
    cadence: Literal['weekly', 'monthly']
    deliveries: int = Field(strict=True, ge=1, le=31)
    price_halalas: int = Field(strict=True, gt=0, le=1000000)
    delivery_included: bool = Field(strict=True)
    enabled: bool = Field(strict=True, default=False)

    @model_validator(mode='after')
    def weekly_limit(self):
        if self.cadence == 'weekly' and self.deliveries > 7:
            raise ValueError('Weekly plans allow at most seven deliveries')
        return self


class Offers(BaseModel):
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


def update(conn, revision, offers):
    before = read(conn)
    if before['revision'] != revision:
        raise HTTPException(409, 'تغيرت الباقات، حدّثها قبل الحفظ')
    config_documents.write_items(conn, KEY, [offers.model_dump()])
    return before, read(conn)


def public(conn):
    # Invalid legacy/manual settings never break the normal product catalog.
    try:
        offers = read(conn)['offers']
    except (ValueError, ValidationError, TypeError):
        return None
    if not offers['enabled']:
        return None
    return {
        'headline': offers['headline'],
        'description': offers['description'],
        'mode': 'inquiry',
        'plans': [p for p in offers['plans'] if p['enabled']],
    }
