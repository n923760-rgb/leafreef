"""Checkout budgets share bounded storage and synchronization with login budgets."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from app import main as m
from app.admin_security import CheckoutLimiter
from test_checkout import client, enable, order


def test_checkout_budget_keeps_default_limit_and_expires():
    now = [0.0]
    limiter = CheckoutLimiter(clock=lambda: now[0])
    for _ in range(120):
        assert limiter.check('source') == 0
    assert limiter.check('source') == 60
    assert limiter.check('other') == 0
    now[0] = 59.1
    assert limiter.check('source') == 1
    now[0] = 60
    assert limiter.check('source') == 0


def test_checkout_budget_bounds_memory_without_evicting_active_sources():
    now = [0.0]
    limiter = CheckoutLimiter(limit=2, capacity=2, clock=lambda: now[0])
    assert limiter.check('a') == 0
    assert limiter.check('b') == 0
    assert limiter.check('c') == 60
    assert limiter.check('a') == 0
    assert limiter.check('a') == 60
    assert len(limiter._failures) == 2
    assert all(isinstance(key, bytes) for key in limiter._failures)
    now[0] = 60
    assert limiter.check('c') == 0
    assert len(limiter._failures) == 1


def test_checkout_budget_is_atomic_across_threads():
    limiter = CheckoutLimiter(limit=4, clock=lambda: 0.0)
    barrier = Barrier(12)
    def attempt(_):
        barrier.wait(timeout=10)
        return limiter.check('same-source')
    with ThreadPoolExecutor(max_workers=12) as pool:
        results = list(pool.map(attempt, range(12)))
    assert results.count(0) == 4
    assert results.count(60) == 8


def test_quote_and_order_share_budget_without_trusting_forwarding_headers(client, monkeypatch):
    zone = enable(client, 'whatsapp')
    now = [0.0]
    monkeypatch.setattr(m, 'checkout_limiter', CheckoutLimiter(limit=2, clock=lambda: now[0]))
    body = order(zone, 'whatsapp')
    preview = {'zone_id': zone, 'items': body['items']}
    assert client.post('/api/checkout/quote', json=preview).status_code == 200
    assert client.post('/api/checkout/quote', json=preview).status_code == 200
    blocked = client.post('/api/checkout', json=body, headers={'X-Forwarded-For': '198.51.100.1'})
    assert blocked.status_code == 429
    assert blocked.headers['retry-after'] == '60'
    assert blocked.headers['cache-control'] == 'no-store'
    now[0] = 60
    assert client.post('/api/checkout', json=body).status_code == 200
