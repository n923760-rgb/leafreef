"""Pure subscription calendar rules; no payment or persistence side effects."""
from calendar import monthrange
from datetime import date, timedelta


def cycle_boundary(anchor: date, cadence: str, index: int) -> date:
    """Return a boundary anchored to the original start, avoiding month-end drift."""
    if type(anchor) is not date or type(index) is not int or index < 0:
        raise ValueError("Invalid cycle anchor or index")
    if cadence == "weekly":
        return anchor + timedelta(days=7 * index)
    if cadence != "monthly":
        raise ValueError("Invalid cadence")
    year, month = divmod(anchor.year * 12 + anchor.month - 1 + index, 12)
    month += 1
    return date(year, month, min(anchor.day, monthrange(year, month)[1]))


def validate_deliveries(anchor: date, cadence: str, index: int,
                        expected_count: int, dates: list[date]) -> tuple[date, ...]:
    """Require distinct delivery dates within the half-open billing period."""
    start = cycle_boundary(anchor, cadence, index)
    end = cycle_boundary(anchor, cadence, index + 1)
    if type(expected_count) is not int or not 1 <= expected_count <= (end - start).days:
        raise ValueError("Invalid delivery count for period")
    if len(dates) != expected_count or any(type(day) is not date for day in dates):
        raise ValueError("Invalid delivery dates")
    if len(set(dates)) != expected_count or any(not start <= day < end for day in dates):
        raise ValueError("Duplicate or out-of-period delivery")
    return tuple(sorted(dates))
