"""Cut a disposable loopback PostgreSQL TCP stream at real COMMIT boundaries."""
from contextlib import suppress
from functools import partial
import os
import socket
import struct
from threading import Event, Thread
from urllib.parse import urlsplit, urlunsplit

import pytest

from app import database as d, main as m
from native_postgres_harness import validate_test_url
from test_postgres_orders import pg_client, sqlite_client
from test_checkout import enable
import test_product_options as products


def exact(sock, size):
    parts = bytearray()
    while len(parts) < size:
        part = sock.recv(size - len(parts))
        if not part:
            raise EOFError
        parts.extend(part)
    return bytes(parts)


def frame(sock):
    header = exact(sock, 5)
    size = struct.unpack('!I', header[1:])[0]
    if not 4 <= size <= 8 * 1024 * 1024:
        raise ValueError('Invalid test protocol frame size')
    return header, exact(sock, size - 4)


class CommitDisconnect:
    """One connection, no TLS, no payload logs; never a production proxy."""
    def __init__(self, url, mode):
        validate_test_url(url)
        self.target = urlsplit(url)
        if self.target.query != 'sslmode=disable' or mode not in ('before_commit', 'after_commit'):
            raise ValueError('Use an explicit plaintext loopback test URL and known fault mode')
        self.mode = mode
        self.seen = Event()
        self.committed = Event()
        self.finished = Event()
        self.errors = []
        self.front = self.back = None

    def close_stream(self):
        for stream in (self.front, self.back):
            if stream:
                with suppress(OSError):
                    stream.shutdown(socket.SHUT_RDWR)
                stream.close()

    def frontend(self):
        try:
            header = exact(self.front, 4)
            size = struct.unpack('!I', header)[0]
            if not 8 <= size <= 65536:
                raise ValueError('Invalid startup size')
            startup = exact(self.front, size - 4)
            if startup[:4] != struct.pack('!I', 196608):
                raise ValueError('Only test protocol 3.0 without encryption negotiation is supported')
            self.back.sendall(header + startup)
            while True:
                header, payload = frame(self.front)
                # psycopg uses the simple-query command for transaction completion.
                if header[:1] == b'Q' and payload.rstrip(b'\x00').strip().upper() == b'COMMIT':
                    self.seen.set()
                    if self.mode == 'before_commit':
                        self.close_stream()
                        return
                self.back.sendall(header + payload)
        except (EOFError, OSError):
            pass
        except Exception as error:
            self.errors.append(type(error).__name__)
        finally:
            self.close_stream()

    def backend(self):
        try:
            while True:
                header, payload = frame(self.back)
                if self.seen.is_set() and self.mode == 'after_commit':
                    if header[:1] == b'C' and payload == b'COMMIT\x00':
                        self.committed.set()
                    if header[:1] == b'Z':
                        if payload != b'I' or not self.committed.is_set():
                            raise AssertionError('Expected a successfully committed idle transaction')
                        # Consume success from the real server, then close TCP before
                        # delivering either CommandComplete or ReadyForQuery to psycopg.
                        return
                else:
                    self.front.sendall(header + payload)
        except (EOFError, OSError):
            pass
        except Exception as error:
            self.errors.append(type(error).__name__)
        finally:
            self.close_stream()
            self.finished.set()

    def serve(self):
        try:
            self.front, _ = self.listener.accept()
            self.front.settimeout(15)
            self.back = socket.create_connection((self.target.hostname, self.target.port or 5432), timeout=15)
            self.worker = Thread(target=self.frontend, daemon=True)
            self.worker.start()
            self.backend()
            self.worker.join(timeout=5)
        except OSError:
            if not self.finished.is_set():
                self.errors.append('SocketSetupError')
        finally:
            self.close_stream()
            self.finished.set()

    def __enter__(self):
        self.listener = socket.socket()
        self.listener.bind(('127.0.0.1', 0))
        self.listener.listen(1)
        self.listener.settimeout(15)
        port = self.listener.getsockname()[1]
        userinfo = self.target.netloc.rsplit('@', 1)[0]
        self.url = urlunsplit(self.target._replace(netloc=userinfo + '@127.0.0.1:' + str(port)))
        self.thread = Thread(target=self.serve, daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *_):
        self.close_stream()
        self.listener.close()
        self.finished.set()
        self.thread.join(timeout=20)
        assert not self.thread.is_alive(), 'Test TCP proxy did not stop'


@pytest.mark.parametrize('url,mode', [
    ('postgresql://qa@remote.example/leafreef_test_ci?sslmode=disable', 'before_commit'),
    ('postgresql://qa@127.0.0.1/production?sslmode=disable', 'before_commit'),
    ('postgresql://qa@127.0.0.1/leafreef_test_ci?sslmode=require', 'before_commit'),
    ('postgresql://qa@127.0.0.1/leafreef_test_ci?sslmode=disable', 'unknown'),
])
def test_disconnect_proxy_rejects_unsafe_scope(url, mode):
    with pytest.raises(ValueError):
        CommitDisconnect(url, mode)


def test_disconnect_proxy_reads_fragmented_frames():
    left, right = socket.socketpair()
    try:
        packet = b'Q' + struct.pack('!I', 11) + b'COMMIT\x00'
        for part in (packet[:2], packet[2:5], packet[5:]):
            left.sendall(part)
        assert frame(right) == (packet[:5], b'COMMIT\x00')
    finally:
        left.close()
        right.close()


@pytest.mark.skipif(os.environ.get('LEAFREEF_PG_TEST_ENGINE') != 'native',
                    reason='Requires independent native PostgreSQL connections and loopback TCP fault injection')
@pytest.mark.parametrize('mode', ['before_commit', 'after_commit'])
def test_native_checkout_disconnect_retry_is_exactly_once(pg_client, monkeypatch, mode):
    zone = enable(pg_client)
    products.config(pg_client, stock=2)
    payload = {**products.purchase(zone, variant='default', mod='', price=550), 'request_key': 'd' * 32}
    original_db = m.db
    with CommitDisconnect(m.DATABASE_URL, mode) as proxy:
        # Checkout first sweeps due reservations for this phone; that
        # selection is read-only (ROLLBACK), so the first COMMIT the proxy
        # can cut is still the order-creation transaction itself.
        monkeypatch.setattr(m, 'db', partial(d.postgres_database, proxy.url, m.PG_SCHEMA))
        with pytest.raises(RuntimeError, match='PostgreSQL preview'):
            pg_client.post('/api/checkout', json=payload)
        assert proxy.finished.wait(5), 'TCP fault did not finish'
        assert proxy.seen.is_set(), 'The test did not reach COMMIT'
        assert proxy.committed.is_set() == (mode == 'after_commit')
        assert not proxy.errors, 'Test protocol proxy failed; details withheld'
    monkeypatch.setattr(m, 'db', original_db)
    expected = 1 if mode == 'after_commit' else 0
    with m.db() as conn:
        for table in ('orders', 'checkout_requests', 'stock_reservations', 'order_events'):
            assert conn.execute('SELECT count(*) FROM ' + table).fetchone()[0] == expected
        saved = conn.execute('SELECT id,token FROM orders').fetchone()
    assert products.options(pg_client)['stock'] == 2 - expected
    first = pg_client.post('/api/checkout', json=payload)
    second = pg_client.post('/api/checkout', json=payload)
    assert first.status_code == second.status_code == 200
    assert first.json()['id'] == second.json()['id']
    assert first.json()['token'] == second.json()['token']
    if saved:
        assert (first.json()['id'], first.json()['token']) == (saved['id'], saved['token'])
    assert products.options(pg_client)['stock'] == 1
    with m.db() as conn:
        for table in ('orders', 'checkout_requests', 'stock_reservations', 'order_events'):
            assert conn.execute('SELECT count(*) FROM ' + table).fetchone()[0] == 1
        assert conn.execute('SELECT sum(quantity) FROM stock_reservations').fetchone()[0] == 1
    assert pg_client.post('/api/checkout', json={**payload, 'notes': 'Different retry'}).status_code == 409
    assert products.options(pg_client)['stock'] == 1
