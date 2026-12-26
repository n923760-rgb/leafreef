import pytest
from pydantic import ValidationError

from app import subscriptions


def _plan(**overrides):
    plan = {
        'id': 'daily-box', 'name': 'بوكس اليوم', 'description': 'بوكس يومي جاهز',
        'cadence': 'daily', 'deliveries': 1, 'price_halalas': 5000,
        'delivery_included': False, 'enabled': True,
    }
    plan.update(overrides)
    return plan


def test_daily_box_accepts_single_delivery_and_box_metadata():
    offers = subscriptions.Offers(enabled=True, plans=[_plan(
        purchase_type='recurring', badge='جديد', image='/static/assets/box.webp')])
    plan = offers.plans[0]
    assert plan.cadence == 'daily'
    assert plan.deliveries == 1
    assert plan.purchase_type == 'recurring'
    assert plan.badge == 'جديد'
    assert plan.image == '/static/assets/box.webp'


def test_daily_box_rejects_multiple_deliveries():
    with pytest.raises(ValidationError):
        subscriptions.Offers(plans=[_plan(deliveries=2)])


def test_box_image_rejects_external_or_unsafe_paths():
    for image in ['https://evil.example/x.png', '/static/../secret.png', '/static/assets/x.svg', 'javascript:alert(1)']:
        with pytest.raises(ValidationError):
            subscriptions.Offers(plans=[_plan(image=image)])


def test_legacy_weekly_box_gets_safe_metadata_defaults():
    offers = subscriptions.Offers(plans=[_plan(id='week', cadence='weekly', deliveries=2)])
    plan = offers.plans[0]
    assert plan.purchase_type == 'one_time'
    assert plan.badge == ''
    assert plan.image == ''
