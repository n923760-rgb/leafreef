"""Owner-managed subscription offers; inquiry only, no orders or recurring charges."""
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from . import config_documents

KEY = 'subscription_offers_v1'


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
