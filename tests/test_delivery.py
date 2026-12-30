"""Delivery schedule model: pure cutoff/weekday/capacity/Riyadh-time rules.

Fixed calendar: 2026-12-30 is a Wednesday, so the default Sunday/Wednesday
schedule inside the 7-day horizon from that morning is Sunday 2027-01-03
(today's Wednesday slot already passed its Tuesday 20:00 cutoff).
"""
import copy
from datetime import datetime, timezone

import pytest

from app import delivery

WED_MORNING = datetime(2026, 12, 30, 7, 0, tzinfo=timezone.utc)  # 10:00 Riyadh


def options(now=WED_MORNING, day_booked=None, window_booked=None, settings=None):
    return delivery.build_options(
        'أبها', settings or copy.deepcopy(delivery.DEFAULT_SETTINGS), False,
        day_booked or {}, window_booked or {}, now)


def day(result, iso):
    return next(item for item in result['days'] if item['date'] == iso)


def test_defaults_are_two_days_two_windows_twenty_per_day():
    settings = delivery.DEFAULT_SETTINGS
    assert settings['weekdays'] == [6, 2]  # Sunday, Wednesday
    assert [w['capacity'] for w in settings['windows']] == [10, 10]
    assert settings['daily_capacity'] == 20
    assert settings['cutoff_time'] == '20:00'


def test_options_cover_seven_riyadh_days_with_statuses():
    result = options()
    assert [item['date'] for item in result['days']] == [
        '2026-12-30', '2026-12-31', '2027-01-01', '2027-01-02',
        '2027-01-03', '2027-01-04', '2027-01-05']
    assert result['timezone'] == 'Asia/Riyadh'
    assert result['using_defaults'] is True
    assert result['cutoff']['day_offset'] == -1
    # Today is a delivery day but its previous-evening cutoff already passed.
    assert day(result, '2026-12-30')['status'] == 'cutoff_passed'
    assert day(result, '2027-01-01')['status'] == 'unavailable_day'  # Friday
    sunday = day(result, '2027-01-03')
    assert sunday['status'] == 'available'
    assert sunday['weekday_name'] == 'الأحد'
    assert [w['status'] for w in sunday['windows']] == ['available', 'available']
    assert delivery.first_available_slot(
        delivery.DEFAULT_SETTINGS, WED_MORNING) == ('2027-01-03', '09:00', '12:00')


def test_cutoff_boundary_is_previous_evening_riyadh_time():
    # Saturday 19:59 Riyadh: Sunday still bookable. 20:00 sharp: closed.
    before = datetime(2027, 1, 2, 16, 59, tzinfo=timezone.utc)
    at = datetime(2027, 1, 2, 17, 0, tzinfo=timezone.utc)
    assert day(options(before), '2027-01-03')['status'] == 'available'
    assert day(options(at), '2027-01-03')['status'] == 'cutoff_passed'


def test_riyadh_midnight_rolls_the_horizon_not_utc():
    # 21:30 UTC is already Thursday 00:30 in Riyadh.
    now = datetime(2026, 12, 30, 21, 30, tzinfo=timezone.utc)
    result = options(now)
    assert result['days'][0]['date'] == '2026-12-31'
    assert result['days'][0]['weekday_name'] == 'الخميس'
    assert day(result, '2027-01-03')['status'] == 'available'


def test_window_and_daily_capacity_mark_full_and_remaining():
    window_full = options(window_booked={('2027-01-03', '09:00', '12:00'): 10})
    sunday = day(window_full, '2027-01-03')
    assert sunday['windows'][0]['status'] == 'full'
    assert sunday['windows'][0]['remaining'] == 0
    assert sunday['windows'][1]['status'] == 'available'
    assert sunday['status'] == 'available'

    day_full = options(day_booked={'2027-01-03': 20},
                       window_booked={('2027-01-03', '09:00', '12:00'): 5})
    sunday = day(day_full, '2027-01-03')
    assert [w['status'] for w in sunday['windows']] == ['full', 'full']
    assert sunday['status'] == 'full'
    assert sunday['remaining'] == 0

    nearly = options(day_booked={'2027-01-03': 18},
                     window_booked={('2027-01-03', '09:00', '12:00'): 3})
    # Remaining is the tighter of window and daily capacity.
    assert day(nearly, '2027-01-03')['windows'][0]['remaining'] == 2


def test_disabled_schedule_reports_disabled_everywhere():
    settings = copy.deepcopy(delivery.DEFAULT_SETTINGS)
    settings['enabled'] = False
    result = options(settings=settings)
    assert result['schedule_enabled'] is False
    assert {item['status'] for item in result['days']} == {'disabled'}
    assert delivery.first_available_slot(settings, WED_MORNING) is None


@pytest.mark.parametrize('mutate', [
    lambda s: s.update(weekdays=[]),
    lambda s: s.update(weekdays=[6, 6]),
    lambda s: s.update(weekdays=[7]),
    lambda s: s.update(windows=[]),
    lambda s: s['windows'][0].update(start='12:00', end='09:00'),
    lambda s: s['windows'][0].update(capacity=0),
    lambda s: s['windows'][1].update(start='11:00'),  # overlaps first window
    lambda s: s.update(daily_capacity=0),
    lambda s: s.update(cutoff_time='25:00'),
    lambda s: s.update(enabled='yes'),
])
def test_validate_settings_rejects_invalid_shapes(mutate):
    settings = copy.deepcopy(delivery.DEFAULT_SETTINGS)
    mutate(settings)
    with pytest.raises(ValueError):
        delivery.validate_settings(settings)


def test_validate_settings_normalizes_order():
    settings = copy.deepcopy(delivery.DEFAULT_SETTINGS)
    settings['windows'] = list(reversed(settings['windows']))
    normalized = delivery.validate_settings(settings)
    assert [w['start'] for w in normalized['windows']] == ['09:00', '16:00']
    assert normalized['weekdays'] == [2, 6]


def test_document_parsing_falls_back_to_defaults_never_unlimited():
    assert delivery.parse_document('not json') == {}
    assert delivery.parse_document('{"أبها": {"weekdays": [9]}}') == {}
    settings, configured = delivery.settings_for({}, 'أبها')
    assert configured is False
    assert settings == delivery.DEFAULT_SETTINGS
    document = delivery.parse_document(
        '{" أبها ": {"enabled": true, "weekdays": [0], '
        '"windows": [{"start": "08:00", "end": "10:00", "capacity": 3}], '
        '"daily_capacity": 3, "cutoff_time": "18:00"}}')
    settings, configured = delivery.settings_for(document, 'أبها')
    assert configured is True
    assert settings['weekdays'] == [0]
    assert settings['cutoff_time'] == '18:00'


def test_slot_label_and_legacy_order_delivery():
    from datetime import date
    assert delivery.slot_label(date(2027, 1, 3), '09:00', '12:00') == \
        'الأحد 3 يناير، 09:00–12:00'
    legacy = {'delivery_date': None, 'delivery_window_start': None,
              'delivery_window_end': None, 'delivery_city': None}
    assert delivery.order_delivery(legacy) is None
    assert delivery.order_delivery({}) is None
    saved = {'delivery_date': '2027-01-03', 'delivery_window_start': '09:00',
             'delivery_window_end': '12:00', 'delivery_city': 'أبها'}
    assert delivery.order_delivery(saved)['label'] == 'الأحد 3 يناير، 09:00–12:00'
