"""Authentication failure budgets belong to individual test scenarios."""
import pytest


@pytest.fixture(autouse=True)
def isolated_admin_login_limiter(monkeypatch):
    # Import after test collection preserves the existing test environment setup.
    from app import main as m
    from app.admin_security import AdminLoginLimiter, CheckoutLimiter
    monkeypatch.setattr(m,'admin_login_limiter',AdminLoginLimiter())
    # Each scenario owns its budget, while requests inside a scenario still share
    # the actual production throttle. Fast embedded-PG runs must not poison later tests.
    monkeypatch.setattr(m,'checkout_limiter',CheckoutLimiter())
